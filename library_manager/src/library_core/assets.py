"""Footprint and 3D model normalization and linking utilities."""

import logging
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sexpdata import Symbol, dumps, loads

from .project import *  # noqa: F401,F403
from .project import logger

from .symbols import *  # noqa: F401,F403

def _downgrade_footprint_for_v8(node):
    """
    Strip KiCad 9+ only constructs so KiCad 8 accepts it.
    Removes e.g. uuid, tstamp, text_styles, embedded_fonts, keepout, etc.
    """
    banned = {
        "uuid",
        "tstamp",
        "locked",
        "text_styles",
        "embedded_fonts",
        "font",
        "model_uuid",
        "layerselection",
        "constraint",
        "outline_anchor",
        "keepout",
        "zone_connect",
        "solder_paste_ratio",
        "thermal_bridge_angle",
        "solder_mask_ratio",
    }

    if isinstance(node, list):
        head = str(node[0])
        if head in banned:
            return None
        cleaned = []
        for sub in node:
            sub_clean = _downgrade_footprint_for_v8(sub)
            if sub_clean is not None:
                cleaned.append(sub_clean)
        return cleaned
    return node


def _add_uuid_if_missing(node):
    """Add a (uuid ...) to a 'module' block when upgrading to KiCad 9."""
    if not isinstance(node, list):
        return node
    newnode = [_add_uuid_if_missing(x) for x in node]
    if (
        node
        and str(node[0]) == "module"
        and not any(isinstance(i, list) and i and i[0] == Symbol("uuid") for i in node)
    ):
        newnode.insert(2, [Symbol("uuid"), str(uuid4())])
    return newnode


def force_footprint_version(mod_text: str, dst_schema: int) -> str:
    """
    Convert a footprint string between KiCad 8 and KiCad 9:
    - Keep the root as (module "<name>") for both.
    - For KiCad 8 (dst < KICAD9_SCHEMA): strip 9-only nodes and set version 20221018.
    - For KiCad 9 (dst >= KICAD9_SCHEMA): add uuid if missing and set version 20241229.
    """
    try:
        sexp = loads(mod_text)
        # Some inputs come nested like [[module ...]]; flatten if so.
        if isinstance(sexp, list) and len(sexp) == 1 and isinstance(sexp[0], list):
            sexp = sexp[0]
    except Exception as e:
        logger.warning(f"Could not parse footprint: {e}")
        return mod_text

    # --- Force root: module "<name>" (never kicad_mod) ---
    if not sexp or str(sexp[0]) not in {"module", Symbol("module")}:
        sexp[0] = Symbol("module")
    # Ensure name string is present at index 1
    if len(sexp) < 2 or not isinstance(sexp[1], str):
        sexp.insert(1, "Unnamed_Footprint")

    if dst_schema < KICAD9_SCHEMA:
        # Downgrade to KiCad 8
        sexp = _downgrade_footprint_for_v8(sexp)
        has_version = False
        for sub in sexp:
            if isinstance(sub, list) and str(sub[0]) == "version":
                sub[1] = KICAD8_SCHEMA
                has_version = True
        if not has_version:
            sexp.insert(2, [Symbol("version"), KICAD8_SCHEMA])
        logger.info(f"Downgraded footprint '{sexp[1]}' → KiCad 8 (20221018)")
    else:
        # Upgrade to “KiCad 9 era” (still 'module' root)
        sexp = _add_uuid_if_missing(sexp)
        has_version = False
        for sub in sexp:
            if isinstance(sub, list) and str(sub[0]) == "version":
                sub[1] = KICAD9_FOOTPRINT_SCHEMA
                has_version = True
        if not has_version:
            sexp.insert(2, [Symbol("version"), KICAD9_FOOTPRINT_SCHEMA])
        logger.info(
            f"Upgraded footprint '{sexp[1]}' → KiCad 9 schema {KICAD9_FOOTPRINT_SCHEMA}"
        )

    # --- Serialize cleanly ---
    text = dumps(sexp, pretty_print=True, wrap=None)

    # Collapse redundant outer parentheses that sexpdata adds
    text = re.sub(r"\(\s+fp_", "(fp_", text)
    text = re.sub(r"\(\s+pad\s+", "(pad ", text)
    text = re.sub(r"\(\s+model\s+", "(model ", text)
    text = re.sub(r"\(\s+layer\s+", "(layer ", text)
    text = re.sub(r"\(\s+at\s+", "(at ", text)
    text = re.sub(r"\(\s+xyz\s+", "(xyz ", text)
    text = re.sub(r"\(\s+effects\s+", "(effects ", text)
    text = re.sub(r"\(\s+font\s+", "(font ", text)

    # Merge all fp_arc/fp_line/fp_text etc. blocks into single-line expressions
    def collapse_block(match):
        block = match.group(0)
        block = re.sub(r"\s*\n\s*", " ", block)  # collapse newlines
        block = re.sub(r"\s{2,}", " ", block)  # collapse double spaces
        return block.strip()

    text = re.sub(
        r"\(fp_(?:arc|line|text|poly|circle|rect)[^\)]*\)", collapse_block, text
    )
    text = re.sub(r"\(pad [^\)]*\)", collapse_block, text)
    text = re.sub(r"\(model [^\)]*\)", collapse_block, text)

    # Normalize spacing and close brackets
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\)\s+\)", "))", text)

    return text


def localize_3d_model_path(
    mod_file: Path, footprint_map: dict, mod_text: str | None = None
) -> str:
    """
    Rewrites (model "...") paths in `mod_text` (or on-disk file) to:
        ${KIPRJMOD}/<relative path from project to 3D model dir>/<SymbolName>.<ext>
    Example with KLM_DATA_DIR=../data:
        ${KIPRJMOD}/../data/3dmodels/<SymbolName>.<ext>
    Uses footprint_map[footprint_name] to figure out SymbolName.
    Returns new text.
    """
    footprint_name = mod_file.stem
    symbol_name = footprint_map.get(footprint_name, footprint_name)

    try:
        if mod_text is None:
            with open(mod_file, "r", encoding="utf-8") as f:
                mod_text = f.read()
        mod_sexp = loads(mod_text)
    except Exception as e:
        logger.warning(f"Could not parse {mod_file.name} for 3D localization: {e}")
        return mod_text

    modified = False
    rel_3d_dir = Path(os.path.relpath(PROJECT_3D_DIR, PROJECT_DIR)).as_posix()
    for idx, elem in enumerate(mod_sexp):
        if isinstance(elem, list) and elem and str(elem[0]) == "model":
            if len(elem) > 1:
                model_suffix = Path(str(elem[1])).suffix.lower()
                if model_suffix not in {".stp", ".step", ".wrl"}:
                    model_suffix = ".stp"
                new_path = f"${{KIPRJMOD}}/{rel_3d_dir}/{symbol_name}{model_suffix}"
                mod_sexp[idx][1] = new_path
                modified = True

    return dumps(mod_sexp, pretty_print=True, wrap=None) if modified else mod_text


def rename_extracted_assets(
    tempdir: Path, footprint_map: dict, use_symbol_name: bool = False
) -> int:
    """
    Rename extracted footprints and 3D models according to the given mapping.
    If use_symbol_name=True, rename using the symbol base name instead.
    Returns the number of renamed files.
    """
    logger.info("rename_extracted_assets() called")
    logger.debug(f"use_symbol_name={use_symbol_name}, tempdir={tempdir}")
    if not footprint_map:
        logger.warning("footprint_map is empty")
    else:
        logger.debug(f"footprint_map has {len(footprint_map)} entries:")
    for k, v in footprint_map.items():
        logger.info(f"    {k} → {v}")

    rename_count = 0

    logger.debug("rename_extracted_assets() called")
    logger.debug(f"use_symbol_name={use_symbol_name}, tempdir={tempdir}")
    logger.debug(f"footprint_map has {len(footprint_map)} entries:")
    for k, v in footprint_map.items():
        logger.info(f"    {k} → {v}")

    # --- Footprints ---
    for mod_file in tempdir.rglob("*.kicad_mod"):
        stem = mod_file.stem
        new_name = mod_file.name
        symname = None

        if use_symbol_name:
            # find symbol name for this footprint name
            if stem in footprint_map:
                symname = footprint_map[stem]
        elif stem in footprint_map:
            # legacy rename mode
            symname = footprint_map[stem]

        if symname:
            new_name = f"{symname}.kicad_mod"
        else:
            logger.debug(f"No match for footprint {stem} in footprint_map")

        new_path = mod_file.with_name(new_name)
        if new_path != mod_file:
            try:
                mod_file.rename(new_path)
                rename_count += 1
                logger.info(f"Renamed footprint: {mod_file.name} → {new_path.name}")
            except Exception as e:
                logger.error(f"Error renaming footprint {mod_file.name}: {e}")

    # --- 3D Models ---
    model_files = (
        path
        for path in tempdir.rglob("*")
        if path.is_file() and path.suffix.lower() in {".stp", ".step", ".wrl"}
    )
    for model_file in model_files:
        stem = model_file.stem
        new_name = model_file.name
        symname = None

        if use_symbol_name:
            if stem in footprint_map:
                symname = footprint_map[stem]
        elif stem in footprint_map:
            symname = footprint_map[stem]

        if symname:
            new_name = f"{symname}{model_file.suffix}"
        else:
            logger.debug(f"No match for 3D model {stem} in footprint_map")

        new_path = model_file.with_name(new_name)
        if new_path != model_file:
            try:
                model_file.rename(new_path)
                rename_count += 1
                logger.info(f"Renamed 3D model: {model_file.name} → {new_path.name}")
            except Exception as e:
                logger.error(f"[FAIL] Error renaming 3D model {model_file.name}: {e}")

    if rename_count == 0:
        logger.warning(
            "No files were renamed — check footprint_map keys vs extracted file names:"
        )
    for mod in tempdir.rglob("*.kicad_mod"):
        logger.info(f"    found footprint file: {mod.name}")
    for model in tempdir.rglob("*"):
        if model.is_file() and model.suffix.lower() in {".stp", ".step", ".wrl"}:
            logger.info(f"    found 3D model file: {model.name}")
    else:
        logger.info(f"Renamed {rename_count} files total.")

    return rename_count


def fix_all_fp_arcs(text: str) -> str:
    """
    Normalize every (fp_arc ...) to KiCad 9 form:
      (fp_arc (start x y) (mid xm ym) (end x y) (layer <L>) (width <W>))
    Converts legacy (angle …) using proper sagitta geometry so 180° arcs don't collapse.
    """
    import re, math

    # --- helpers --------------------------------------------------------------
    def floats(s: str):
        return [float(x) for x in re.findall(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', s)]

    def rebuild_arc(block: str) -> str:
        # Extract pieces
        s_m = re.search(r'\(start\s+[^)]*\)', block)
        e_m = re.search(r'\(end\s+[^)]*\)', block)
        m_m = re.search(r'\(mid\s+[^)]*\)', block)
        a_m = re.search(r'\(angle\s+([^\)]+)\)', block)
        L_m = re.search(r'\(layer\s+([^) ]+)\)', block)
        W_m = re.search(r'\(width\s+([^) ]+)\)', block)

        if not (s_m and e_m):
            return block  # can't fix

        sx, sy = floats(s_m.group(0))[:2]
        ex, ey = floats(e_m.group(0))[:2]

        # If mid is missing but angle exists → compute with sagitta
        if (m_m is None) and a_m:
            ang_deg = float(a_m.group(1))
            # chord
            dx, dy = (ex - sx), (ey - sy)
            c = math.hypot(dx, dy)
            if c < 1e-12 or abs(ang_deg) < 1e-9:
                # degenerate: fall back to simple midpoint
                mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
            else:
                phi = math.radians(abs(ang_deg))  # central angle magnitude
                # radius & sagitta
                sin_half = math.sin(phi / 2.0)
                if abs(sin_half) < 1e-12:
                    mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
                else:
                    R = c / (2.0 * sin_half)
                    s = R * (1.0 - math.cos(phi / 2.0))  # <-- correct sagitta
                    # chord midpoint
                    cx, cy = (sx + ex) / 2.0, (sy + ey) / 2.0
                    # unit normal (rotate chord by +90°)
                    nx, ny = (-dy / c, dx / c)
                    # angle sign picks which side of the chord
                    sign = -1.0 if ang_deg < 0 else 1.0
                    mx, my = cx + sign * s * nx, cy + sign * s * ny
            mid_str = f"(mid {mx:g} {my:g})"
            # remove (angle …) and insert (mid …)
            block = re.sub(r'\(angle\s+[^\)]+\)', '', block)
            # Insert mid next to start for stability; we'll reorder later
            block = block.replace(s_m.group(0), s_m.group(0) + " " + mid_str)

        # Ensure we have mid now; if still no mid, create simple midpoint
        if re.search(r'\(mid\s+[^)]*\)', block) is None:
            mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
            block = block.replace(s_m.group(0), s_m.group(0) + f" (mid {mx:g} {my:g})")

        # Remove any leftover (angle …)
        block = re.sub(r'\(angle\s+[^\)]+\)', '', block)

        # Re-extract final tokens for ordering
        s_m = re.search(r'\(start\s+[^)]*\)', block)
        m_m = re.search(r'\(mid\s+[^)]*\)', block)
        e_m = re.search(r'\(end\s+[^)]*\)', block)
        L = L_m.group(1) if L_m else 'F.SilkS'
        W = W_m.group(1) if W_m else '0.15'

        if not (s_m and m_m and e_m):
            return block  # something odd; leave unchanged

        return f"(fp_arc {s_m.group(0)} {m_m.group(0)} {e_m.group(0)} (layer {L}) (width {W}))"

    # --- find balanced (fp_arc …) blocks -------------------------------------
    def match_paren(s: str, pos: int) -> int:
        depth = 0
        i = pos
        while i < len(s):
            c = s[i]
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    spans = []
    i = 0
    n = len(text)
    while i < n:
        j = text.find('(fp_arc', i)
        if j == -1:
            break
        k = match_paren(text, j)
        if k == -1:
            break
        spans.append((j, k + 1))
        i = k + 1

    # rebuild from the end to keep indices stable
    out = []
    last = 0
    for a, b in spans:
        out.append(text[last:a])
        out.append(rebuild_arc(text[a:b]))
        last = b
    out.append(text[last:])
    new_text = ''.join(out)

    # tiny cleanups
    new_text = re.sub(r'\(\s+fp_arc', '(fp_arc', new_text)
    new_text = re.sub(r'\s+\)', ')', new_text)
    return new_text



# ---------------------------------------------------------------------------------
# ZIP import / purge / export
# ---------------------------------------------------------------------------------

__all__ = [name for name in globals() if not name.startswith("__")]
