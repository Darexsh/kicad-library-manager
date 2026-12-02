"""Project symbol, ZIP scanning, import, purge, and export services."""

from __future__ import annotations

import logging
import os
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from sexpdata import loads

from .settings import logger

try:
    from .. import library_manager as _library_manager
except ImportError:
    import library_manager as _library_manager

INPUT_ZIP_FOLDER = _library_manager.INPUT_ZIP_FOLDER
OUTPUT_ZIP_FOLDER = _library_manager.OUTPUT_ZIP_FOLDER
PROJECT_FOOTPRINT_LIB = _library_manager.PROJECT_FOOTPRINT_LIB
PROJECT_SYMBOL_LIB = _library_manager.PROJECT_SYMBOL_LIB
export_symbols = _library_manager.export_symbols
get_existing_main_symbols = _library_manager.get_existing_main_symbols
process_zip = _library_manager.process_zip
purge_zip_contents = _library_manager.purge_zip_contents

SUB_PART_PATTERN = re.compile(r"_\d(_\d)+$|_\d$")


def list_project_symbols() -> List[str]:
    """Return unique main symbols from ProjectSymbols.kicad_sym."""
    if not PROJECT_SYMBOL_LIB.exists():
        return []
    try:
        sexp = loads(PROJECT_SYMBOL_LIB.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"[ERROR] reading symbol library: {e}")
        return []

    symbols: List[str] = []
    for el in sexp[1:]:
        if isinstance(el, list) and len(el) > 1 and str(el[0]) == "symbol":
            name = str(el[1])
            base = SUB_PART_PATTERN.sub("", name)
            if base not in symbols:
                symbols.append(base)
    return symbols


def update_existing_symbols_cache() -> Set[str]:
    try:
        existing = get_existing_main_symbols()
        logger.debug(f"Loaded {len(existing)} existing symbols.")
        return existing
    except Exception as e:
        logger.error(f"Failed to load existing symbols: {e}")
        return set()


def _normalized_symbol_name(name: str) -> str:
    base_name = SUB_PART_PATTERN.sub("", str(name))
    return re.sub(r"[^a-z0-9]", "", base_name.casefold())


def _symbol_names_from_zip(zf: zipfile.ZipFile, symbol_files: List[str]) -> Set[str]:
    names: Set[str] = set()
    for symbol_file in symbol_files:
        try:
            content = zf.read(symbol_file).decode("utf-8-sig")
            tree = loads(content)
        except Exception as exc:
            logger.debug(f"Could not read symbols from {symbol_file}: {exc}")
            continue
        if not isinstance(tree, list):
            continue
        for element in tree[1:]:
            if (
                isinstance(element, list)
                and len(element) > 1
                and str(element[0]) == "symbol"
            ):
                names.add(_normalized_symbol_name(str(element[1])))
    return {name for name in names if name}


def _collect_exported_symbols() -> Set[str]:
    """Collect symbols in exported packages, including EasyEDA ZIPs in input."""
    exported_symbols: Set[str] = set()
    package_paths = (
        set(OUTPUT_ZIP_FOLDER.glob("*.zip")) if OUTPUT_ZIP_FOLDER.exists() else set()
    )
    if INPUT_ZIP_FOLDER.exists():
        package_paths.update(
            path
            for path in INPUT_ZIP_FOLDER.glob("*.zip")
            if path.stem.casefold().startswith("lib_")
        )

    for package_path in package_paths:
        try:
            with zipfile.ZipFile(package_path, "r") as zf:
                symbol_files = [
                    name
                    for name in zf.namelist()
                    if name.lower().endswith(".kicad_sym")
                ]
                exported_symbols.update(_symbol_names_from_zip(zf, symbol_files))
        except Exception as exc:
            logger.debug(f"Could not inspect exported package {package_path.name}: {exc}")
    return exported_symbols


# =========================
# ZIP scanning
# =========================
def _classify_zip(
    zip_path: Path,
    existing_symbols: Set[str],
    exported_symbols: Set[str],
) -> Dict[str, Any]:
    """Inspect one ZIP and return status metadata for the UI."""
    row = {
        "path": zip_path,
        "name": zip_path.name,
        "status": "NEW",
        "export_status": "UNKNOWN",
        "tooltip": "No KiCad symbols found.",
    }
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            sym_files = [n for n in zf.namelist() if n.lower().endswith(".kicad_sym")]
            fp_files = [n for n in zf.namelist() if n.lower().endswith(".kicad_mod")]
            model_files = [
                n for n in zf.namelist() if n.lower().endswith((".stp", ".step", ".wrl"))
            ]

            if not sym_files:
                row["status"] = "MISSING_SYMBOL"
                row["export_status"] = "N/A"
                row["tooltip"] = "ZIP does not contain any .kicad_sym files (symbols)."
                return row

            symbol_names = _symbol_names_from_zip(zf, sym_files)
            if symbol_names:
                exported_matches = symbol_names & exported_symbols
                if exported_matches == symbol_names:
                    row["export_status"] = "EXPORTED"
                elif exported_matches:
                    row["export_status"] = "PARTIAL"
                else:
                    row["export_status"] = "NOT EXPORTED"

            if not fp_files:
                row["status"] = "MISSING_FOOTPRINT"
                row["tooltip"] = (
                    f"Contains {len(sym_files)} symbol file(s) but no .kicad_mod footprints."
                )
                return row

            for existing in existing_symbols:
                if existing and existing.lower() in zip_path.stem.lower():
                    row["status"] = "PARTIAL"
                    row["tooltip"] = (
                        f"Contains symbols (e.g. '{existing}') already in library. "
                        "Unchecked by default."
                    )
                    return row

            row["status"] = "NEW"
            row["tooltip"] = (
                f"Contains {len(sym_files)} symbol file(s), "
                f"{len(fp_files)} footprint(s), {len(model_files)} model(s)."
            )
            return row

    except Exception as e:
        row["status"] = "ERROR"
        row["tooltip"] = f"Could not scan ZIP: {e}"
        return row


def scan_zip_folder(folder: Path) -> List[Dict[str, Any]]:
    """Return status rows for all .zip files in a folder."""
    if not folder.exists() or not folder.is_dir():
        logger.error(f"Folder not found at '{folder}'.")
        return []
    existing_symbols = update_existing_symbols_cache()
    exported_symbols = _collect_exported_symbols()
    zip_paths = sorted(p for p in folder.glob("*.zip") if p.is_file())
    return [_classify_zip(p, existing_symbols, exported_symbols) for p in zip_paths]


# =========================
# Process and purge helpers
# =========================
def process_archives(
    paths: List[Path], *, is_purge: bool, rename_assets: bool, use_symbol_name: bool
) -> bool:
    """Process or purge selected ZIPs; returns success."""
    if not paths:
        logger.error("No ZIP files selected for action.")
        return False

    action_name = "PURGE" if is_purge else "PROCESS"
    logger.info(f"--- Initiating {action_name} for {len(paths)} file(s) ---")

    success = True
    for z in paths:
        logger.info(f"--- {action_name} {z.name} ---")
        try:
            if is_purge:
                purge_zip_contents(z)
            else:
                process_zip(z, rename_assets=rename_assets, use_symbol_name=use_symbol_name)
            logger.info(f"{z.name} done.")
        except Exception as e:
            logger.error(f"[FAIL] {z.name} failed: {e}")
            success = False

    logger.info(f"--- {action_name} COMPLETE ---")
    return success


# =========================
# Export logic
# =========================
def _load_symbol_footprints() -> Dict[str, str]:
    """Map symbol -> footprint field from project symbol lib."""
    try:
        sexp = loads(PROJECT_SYMBOL_LIB.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"[FAIL] Could not read symbol library: {e}")
        return {}

    symbol_footprints: Dict[str, str] = {}
    for el in sexp[1:]:
        if isinstance(el, list) and len(el) > 1 and str(el[0]) == "symbol":
            sym_name = str(el[1])
            footprint_field = None
            for item in el:
                if (
                    isinstance(item, list)
                    and len(item) >= 3
                    and str(item[0]) == "property"
                    and str(item[1]) == "Footprint"
                ):
                    footprint_field = str(item[2])
                    break
            if footprint_field:
                symbol_footprints[sym_name] = footprint_field
    return symbol_footprints


def export_symbols_with_checks(selected_symbols: List[str]) -> Tuple[bool, List[Path]]:
    """
    Validate footprints/3D models for selected symbols, then export.
    Returns (success, export_paths).
    """
    if not selected_symbols:
        logger.warning("No symbols selected for export.")
        return False, []

    symbol_footprints = _load_symbol_footprints()
    valid_symbols: List[str] = []
    missing_footprints: List[str] = []
    missing_models: List[str] = []

    for sym in selected_symbols:
        footprint_name = None
        for candidate in (sym, f"LIB_{sym}"):
            if candidate in symbol_footprints:
                footprint_name = symbol_footprints[candidate]
                break
        if not footprint_name:
            missing_footprints.append(sym)
            continue

        footprint_basename = footprint_name.split(":")[-1]
        found_fp = None
        for fp in PROJECT_FOOTPRINT_LIB.rglob("*.kicad_mod"):
            if fp.stem == footprint_basename:
                found_fp = fp
                break

        if not found_fp:
            missing_footprints.append(sym)
            continue

        model_files: List[Path] = []
        try:
            for raw_line in found_fp.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if line.startswith("(model "):
                    segment = line.split("(model", 1)[1]
                    segment = segment.split(")", 1)[0].strip().strip('"')
                    expanded = os.path.expandvars(segment)
                    expanded = (
                        expanded.replace("${KICAD7_3DMODEL_DIR}", "3d_models")
                        .replace("${KICAD6_3DMODEL_DIR}", "3d_models")
                        .replace("${KICAD8_3DMODEL_DIR}", "3d_models")
                    )
                    model_files.append(Path(expanded))
        except Exception:
            pass

        resolved_models: List[Path] = []
        for m in model_files:
            if m.is_absolute() and m.exists():
                resolved_models.append(m)
            else:
                test_path = (PROJECT_FOOTPRINT_LIB.parent / m).resolve()
                if test_path.exists():
                    resolved_models.append(test_path)
                else:
                    missing_models.append(str(m))

        logger.info(
            f"Found {len(resolved_models)} 3D file(s) for {sym}: "
            + ", ".join(m.name for m in resolved_models)
        )
        valid_symbols.append(sym)

    if missing_footprints:
        logger.warning(f"Missing footprints for: {', '.join(missing_footprints)}")
    if missing_models:
        logger.warning(f"Missing 3D models: {', '.join(missing_models)}")
    if not valid_symbols:
        logger.error("No valid symbols found (missing or unresolved footprints).")
        return False, []

    export_paths = export_symbols(valid_symbols)
    if export_paths:
        logger.info(f"Exported {len(export_paths)} ZIP file(s) successfully.")
        outdir = export_paths[0].parent if hasattr(export_paths[0], "parent") else None
        if outdir:
            logger.info(f"Output directory: {outdir}")
        else:
            logger.warning("Could not determine output directory.")
        return True, export_paths

    logger.error("[FAIL] Export returned no files.")
    return False, []

__all__ = [name for name in globals() if not name.startswith("__")]
