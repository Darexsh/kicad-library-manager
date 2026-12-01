"""KiCad symbol parsing, schema conversion, and library insertion."""

import logging
import re
from pathlib import Path
from uuid import uuid4

from sexpdata import Symbol, dumps, loads

from .project import *  # noqa: F401,F403
from .project import logger

def _find_symbol_uuid_block(sym_node) -> int:
    """Return index of (uuid "...") in this symbol node, or -1."""
    for idx, child in enumerate(sym_node):
        if isinstance(child, list) and child and str(child[0]) == "uuid":
            return idx
    return -1


def _strip_children_by_head(sym_node, banned_heads: set[str]):
    """Return a copy of sym_node with any child whose head is in banned_heads removed."""
    cleaned = []
    for child in sym_node:
        if isinstance(child, list) and child:
            if str(child[0]) in banned_heads:
                continue
        cleaned.append(child)
    return cleaned


def convert_symbol_expr(sym_node, src_schema: int, dst_schema: int):
    """
    Convert one (symbol "NAME" ...) between KiCad 8/9 formats without touching geometry.

    8 → 9:
        - remove pin_names / pin_numbers
        - insert uuid if missing
    9 → 8:
        - remove uuid
    """
    if not (
        isinstance(sym_node, list)
        and len(sym_node) >= 2
        and str(sym_node[0]) == "symbol"
    ):
        return sym_node

    out = [c for c in sym_node]

    if src_schema == dst_schema:
        return out

    # 8 -> 9
    if src_schema < KICAD9_SCHEMA and dst_schema >= KICAD9_SCHEMA:
        out = _strip_children_by_head(out, {"pin_names", "pin_numbers"})
        if _find_symbol_uuid_block(out) == -1:
            if len(out) >= 2:
                out.insert(2, [Symbol("uuid"), str(uuid4())])
            else:
                out.append([Symbol("uuid"), str(uuid4())])
        return out

    # 9 -> 8
    if src_schema >= KICAD9_SCHEMA and dst_schema < KICAD9_SCHEMA:
        out = _strip_children_by_head(out, {"uuid"})
        return out

    return out


def _convert_symbol_recursive(sym_node, src_schema, dst_schema):
    """Recursively convert nested (symbol ...) blocks."""
    converted_top = convert_symbol_expr(sym_node, src_schema, dst_schema)
    out_children = []
    for child in converted_top:
        if isinstance(child, list) and child and str(child[0]) == "symbol":
            out_children.append(
                _convert_symbol_recursive(child, src_schema, dst_schema)
            )
        else:
            out_children.append(child)
    return out_children


# ---------------------------------------------------------------------------------
# Symbol normalization for project (KiCad 8 hide rules, property placement, etc.)
# ---------------------------------------------------------------------------------


def normalize_expr_for_project(expr, project_version: int):
    """
    Project-facing cleanup:
    - KiCad 8: strip unsupported stuff, make sure pin headers exist,
        hide/move non-Reference/Value properties to the right of the symbol.
    - KiCad 9: ensure (uuid ...) in symbols.
    Also ensures (version ...) matches 8/9 schema.
    """
    HIDDEN_OFFSET_MARGIN_X = 20  # mm to right of rightmost pin
    HIDDEN_OFFSET_STEP_Y = -2  # vertical spacing between properties
    HIDDEN_ROT = 0

    def deep_strip(e):
        """Remove KiCad9-only nodes that KiCad8 doesn't understand."""
        banned = {
            Symbol("uuid"),
            Symbol("extends"),
            Symbol("template"),
            Symbol("lib_id"),
            Symbol("style"),
            Symbol("parent"),
            Symbol("embedded_fonts"),
            Symbol("text_styles"),
        }
        if not isinstance(e, list):
            return e
        if e and e[0] in banned:
            return None
        cleaned = []
        for sub in e:
            sub_clean = deep_strip(sub)
            if sub_clean is not None:
                cleaned.append(sub_clean)
        return cleaned

    def strip_hide_flags(e):
        """Drop standalone (hide yes) before we rebuild effects/hide ourselves."""
        if not isinstance(e, list):
            return e
        cleaned = []
        for sub in e:
            if isinstance(sub, list):
                if len(sub) == 2 and str(sub[0]) == "hide" and str(sub[1]) == "yes":
                    continue
                sub = strip_hide_flags(sub)
                if sub is not None:
                    cleaned.append(sub)
            else:
                cleaned.append(sub)
        return cleaned

    def add_uuids(e):
        """Ensure each (symbol ...) block in KiCad 9 has (uuid ...)."""
        if isinstance(e, list):
            newnode = [add_uuids(x) for x in e]
            if (
                e
                and e[0] == Symbol("symbol")
                and not any(
                    isinstance(i, list) and i and i[0] == Symbol("uuid") for i in e
                )
            ):
                newnode.insert(2, [Symbol("uuid"), str(uuid4())])
            return newnode
        return e

    def ensure_pin_headers(sym):
        """KiCad 8: make sure each symbol has (pin_numbers ...) and (pin_names ...)."""
        if not (isinstance(sym, list) and sym and sym[0] == Symbol("symbol")):
            return sym

        has_pin_names = any(
            isinstance(i, list) and i and i[0] == Symbol("pin_names") for i in sym
        )
        has_pin_numbers = any(
            isinstance(i, list) and i and i[0] == Symbol("pin_numbers") for i in sym
        )

        insert_pos = 2 if len(sym) > 2 else len(sym)
        if not has_pin_numbers:
            sym.insert(insert_pos, [Symbol("pin_numbers"), Symbol("hide")])
            insert_pos += 1
        if not has_pin_names:
            sym.insert(
                insert_pos, [Symbol("pin_names"), [Symbol("offset"), 0], Symbol("hide")]
            )

        for i, sub in enumerate(sym):
            if isinstance(sub, list) and sub and sub[0] == Symbol("symbol"):
                sym[i] = ensure_pin_headers(sub)
        return sym

    def get_rightmost_pin_x(symbol_node):
        """Max pin X (for property placement offset)."""
        max_x = 0
        for child in symbol_node:
            if isinstance(child, list) and child and child[0] == Symbol("pin"):
                for elem in child:
                    if isinstance(elem, list) and elem and elem[0] == Symbol("at"):
                        try:
                            x = float(elem[1])
                            if x > max_x:
                                max_x = x
                        except Exception:
                            pass
        return max_x

    def fix_property_layout_recursive(
        node, rightmost_x=0, prop_index=[0], for_kicad8=False
    ):
        """
        For all properties except Reference/Value:
        - place them at x=right_of_symbol, y staggered by 2mm
        - hide them (KiCad8 style or KiCad9 style)
        """
        if not isinstance(node, list):
            return node

        if node and node[0] == Symbol("property"):
            name = str(node[1]).strip('"') if len(node) > 1 else ""
            if name not in ("Reference", "Value"):
                # wipe old at/hide/effects
                node[:] = [
                    x
                    for x in node
                    if not (
                        isinstance(x, list)
                        and x
                        and x[0] in (Symbol("at"), Symbol("hide"), Symbol("effects"))
                    )
                ]

                x_offset = rightmost_x + HIDDEN_OFFSET_MARGIN_X
                y_offset = HIDDEN_OFFSET_STEP_Y * prop_index[0]
                prop_index[0] += 1

                if for_kicad8:
                    node.append(
                        [
                            Symbol("effects"),
                            [Symbol("justify"), Symbol("left")],
                            [Symbol("hide")],
                        ]
                    )
                else:
                    node.append(
                        [
                            Symbol("effects"),
                            [Symbol("justify"), Symbol("left")],
                        ]
                    )
                    node.append([Symbol("hide"), Symbol("yes")])

                node.append([Symbol("at"), x_offset, y_offset, 0])

        for i, sub in enumerate(node):
            if isinstance(sub, list):
                node[i] = fix_property_layout_recursive(
                    sub, rightmost_x, prop_index, for_kicad8
                )
        return node

    def prune_properties(node):
        """Remove any (property ...) blocks not in the allowed whitelist."""
        if not isinstance(node, list):
            return node
        cleaned = []
        for child in node:
            if (
                isinstance(child, list)
                and child
                and child[0] == Symbol("property")
            ):
                name = str(child[1]).strip('"') if len(child) > 1 else ""
                if name not in ALLOWED_SYMBOL_PROPERTIES:
                    continue
            cleaned.append(prune_properties(child))
        return cleaned

    def ensure_property(sym_node, prop_name: str, default="~"):
        """Add missing property with a hidden default value for part metadata."""
        if not (
            isinstance(sym_node, list)
            and sym_node
            and sym_node[0] == Symbol("symbol")
        ):
            return

        existing = find_sexp_property(sym_node, prop_name)
        if existing:
            if len(existing) > 2 and str(existing[2]).strip() == "":
                existing[2] = default
            return

        new_prop = [
            Symbol("property"),
            prop_name,
            default,
            [Symbol("at"), 0, 0, 0],
            [
                Symbol("effects"),
                [Symbol("font"), [Symbol("size"), 1.27, 1.27]],
                [Symbol("justify"), Symbol("left")],
            ],
            [Symbol("hide"), Symbol("yes")],
        ]

        insert_pos = 2
        for idx, child in enumerate(sym_node):
            if isinstance(child, list) and child and child[0] == Symbol("property"):
                insert_pos = idx + 1
        sym_node.insert(insert_pos, new_prop)

    def add_default_part_properties(expr_root):
        """Ensure each main symbol has LCSC/MNR properties with default '~'."""
        if not isinstance(expr_root, list):
            return
        for el in expr_root:
            if isinstance(el, list) and el and el[0] == Symbol("symbol"):
                name = str(el[1]) if len(el) > 1 else ""
                if SUB_PART_PATTERN.search(name):
                    continue
                ensure_property(el, "MNR")
                ensure_property(el, "LCSC")

    expr = prune_properties(expr)
    add_default_part_properties(expr)

    # Main branch: KiCad 8 vs 9
    if project_version < KICAD9_SCHEMA:
        # KiCad 8
        expr = deep_strip(expr)
        expr = strip_hide_flags(expr)
        expr = ensure_pin_headers(expr)

        if isinstance(expr, list):
            for i, child in enumerate(expr):
                if isinstance(child, list) and child and child[0] == Symbol("symbol"):
                    rightmost_x = get_rightmost_pin_x(child)
                    expr[i] = fix_property_layout_recursive(
                        child,
                        rightmost_x,
                        prop_index=[0],
                        for_kicad8=True,
                    )

        # fix (version ...)
        found = False
        for i, e in enumerate(expr):
            if isinstance(e, list) and e and e[0] == Symbol("version"):
                expr[i][1] = KICAD8_SCHEMA
                found = True
                break
        if not found:
            expr.insert(1, [Symbol("version"), KICAD8_SCHEMA])

    else:
        # KiCad 9
        expr = add_uuids(expr)

        found = False
        for i, e in enumerate(expr):
            if isinstance(e, list) and e and e[0] == Symbol("version"):
                expr[i][1] = KICAD9_SCHEMA
                found = True
                break
        if not found:
            expr.insert(1, [Symbol("version"), KICAD9_SCHEMA])

    return expr


def ensure_project_symbol_header(project_sym_path: Path, project_version: int):
    """
    Ensure ProjectSymbols.kicad_sym has correct (version ...), (generator ...),
    and (generator_version ...).
    """
    if not project_sym_path.exists():
        return

    try:
        with open(project_sym_path, "r", encoding="utf-8") as f:
            sexpr = loads(f.read())
    except Exception as e:
        logger.warning(
            f"Failed to parse {project_sym_path.name} for header update: {e}"
        )
        return
    if not isinstance(sexpr, list) or not sexpr:
        return

    target_schema = KICAD9_SCHEMA if project_version >= KICAD9_SCHEMA else KICAD8_SCHEMA
    gen_ver = "9.0" if target_schema >= KICAD9_SCHEMA else "8.0"

    # remove any old version/generator/generator_version
    sexpr = [
        x
        for x in sexpr
        if not (
            isinstance(x, list)
            and x
            and str(x[0]) in ("version", "generator", "generator_version")
        )
    ]

    # insert updated header triplet at top after root tag
    sexpr.insert(1, [Symbol("version"), target_schema])
    sexpr.insert(2, [Symbol("generator"), "CSE-Manager"])
    sexpr.insert(3, [Symbol("generator_version"), gen_ver])

    try:
        with open(project_sym_path, "w", encoding="utf-8") as f:
            f.write(
                dumps(
                    sexpr,
                    wrap=Symbol("kicad_symbol_lib"),
                    pretty_print=True,
                )
            )
        logger.info(
            f"Updated header in {project_sym_path.name} → schema {target_schema}"
        )
    except Exception as e:
        logger.warning(
            f"Could not write updated header for {project_sym_path.name}: {e}"
        )


def append_symbols_from_file(src_sym_file: Path, rename_assets=False):
    """
    Appends symbols from a source KiCad library file to the project library.
    Automatically detects and converts between KiCad 8 and 9 symbol formats.
    Ensures correct wrapping, valid structure, and removes invalid top-level UUIDs.
    """

    def _flatten_lists(node):
        """Remove unnecessary single-item list wrappers in S-expressions."""
        if isinstance(node, list):
            if len(node) == 1 and isinstance(node[0], list):
                return _flatten_lists(node[0])
            return [_flatten_lists(n) for n in node]
        return node

    def _remove_top_uuid(node):
        """Remove top-level (uuid ...) entries under each (symbol ...) block."""
        if isinstance(node, list):
            if node and node[0] == Symbol("symbol"):
                node[:] = [
                    n
                    for n in node
                    if not (isinstance(n, list) and n and n[0] == Symbol("uuid"))
                ]
            for child in node:
                if isinstance(child, list):
                    _remove_top_uuid(child)

    existing_main_symbols = get_existing_main_symbols()
    footprint_map = {}
    if TEMP_MAP_FILE.exists():
        with open(TEMP_MAP_FILE, "r") as f:
            footprint_map = json.load(f)

    try:
        with open(src_sym_file, "r", encoding="utf-8") as f:
            src_sexp = loads(f.read())

        project_version = detect_project_version(PROJECT_DIR)
        src_sexp = normalize_expr_for_project(src_sexp, project_version)
        logger.info(f"Cleaned {src_sym_file.name} for KiCad schema {project_version}")

        # Automatically remove illegal UUIDs for KiCad 9
        if project_version >= KICAD9_SCHEMA:
            _remove_top_uuid(src_sexp)

    except FileNotFoundError:
        logger.error(f"[ERROR] Source file not found: {src_sym_file.name}")
        return False
    except Exception as e:
        logger.error(f"[ERROR] Parsing S-expression in {src_sym_file.name}: {e}")
        return False

    symbols_to_append = []
    appended_any = False

    # --- Collect new symbols ---
    for element in src_sexp[1:]:
        if (
            isinstance(element, list)
            and len(element) > 1
            and (element[0] == "symbol" or element[0] == Symbol("symbol"))
        ):
            symbol_name = str(element[1])
            base_name = canonical_part_name(symbol_name)

            if base_name not in existing_main_symbols:
                # Fix footprint linkage
                raw_fp = None
                prop = find_sexp_property(element, "Footprint")
                if prop:
                    raw_fp = str(prop[2]).split(":")[-1]
                    link_name = base_name if rename_assets else raw_fp
                    prop[2] = f"{PROJECT_FOOTPRINT_LIB_NAME}:{link_name}"

                fp_elem = find_sexp_element(element, "footprint")
                if fp_elem and len(fp_elem) > 1:
                    name_only = str(fp_elem[1]).split(":")[-1]
                    link_name = base_name if rename_assets else name_only
                    fp_elem[1] = f"{PROJECT_FOOTPRINT_LIB_NAME}:{link_name}"
                    if not raw_fp:
                        raw_fp = name_only

                if raw_fp:
                    footprint_map[raw_fp] = base_name

                symbols_to_append.append(element)
                existing_main_symbols.add(base_name)
                appended_any = True
                logger.info(f"Appended symbol: {symbol_name}")
            else:
                logger.info(f"[SKIP] Symbol already exists: {symbol_name}")

    if not appended_any:
        logger.warning(f"No new symbols added from {src_sym_file.name}")
        return False

    # --- Save footprint map ---
    with open(TEMP_MAP_FILE, "w") as f:
        json.dump(footprint_map, f, indent=4)

    project_sym_path = PROJECT_SYMBOL_LIB
    new_file_content = None

    # --- If project file exists, append to it ---
    if project_sym_path.exists():
        try:
            with open(project_sym_path, "r", encoding="utf-8") as f:
                project_sexp = loads(f.read())

            if not (
                isinstance(project_sexp, list)
                and len(project_sexp) > 0
                and str(project_sexp[0]) == "kicad_symbol_lib"
            ):
                project_sexp = [Symbol("kicad_symbol_lib")] + project_sexp

            project_sexp.extend(symbols_to_append)
            project_sexp = _flatten_lists(project_sexp)
            if project_version >= KICAD9_SCHEMA:
                _remove_top_uuid(project_sexp)
            new_file_content = dumps(project_sexp, pretty_print=True, wrap=None)

        except Exception as e:
            logger.warning(f"Error modifying project library: {e}. Recreating file.")
            project_sym_path.unlink(missing_ok=True)
            new_file_content = None

    # --- If file doesn't exist, create new ---
    if not project_sym_path.exists() or new_file_content is None:
        target_schema = (
            KICAD9_SCHEMA
            if detect_project_version(PROJECT_DIR) >= KICAD9_SCHEMA
            else KICAD8_SCHEMA
        )
        gen_version = "9.0" if target_schema >= KICAD9_SCHEMA else "8.0"

        header = [
            ["version", target_schema],
            ["generator", "CSE-Manager"],
            ["generator_version", gen_version],
        ]

        full_sexp = [Symbol("kicad_symbol_lib")] + header + symbols_to_append
        full_sexp = _flatten_lists(full_sexp)
        if target_schema >= KICAD9_SCHEMA:
            _remove_top_uuid(full_sexp)
        new_file_content = dumps(full_sexp, pretty_print=True, wrap=None)

    # --- Write final library ---
    with open(project_sym_path, "w", encoding="utf-8") as f:
        f.write(new_file_content)

    ensure_project_symbol_header(project_sym_path, detect_project_version(PROJECT_DIR))
    return True


# ---------------------------------------------------------------------------------
# Footprint (.kicad_mod) conversion and localization
# ---------------------------------------------------------------------------------

__all__ = [name for name in globals() if not name.startswith("__")]
