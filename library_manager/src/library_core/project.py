# SPDX-License-Identifier: BSD-3-Clause
# Refactored for clarity/minimal duplication. Runtime behavior preserved.

import os
import re
import sys
import json
import shutil
import zipfile
from uuid import uuid4
from pathlib import Path
from datetime import datetime
try:
    from dotenv import load_dotenv
except Exception:
    def load_dotenv(*_args, **_kwargs):  # type: ignore
        return False
from sexpdata import loads, dumps, Symbol

# ==========
# Logger
# ==========
import logging

logger = logging.getLogger("kicad_library_manager")

# ---------------------------------------------------------------------------------
# Constants / schema markers
# ---------------------------------------------------------------------------------

KICAD8_SCHEMA = 20221018
KICAD9_SCHEMA = 20240115
KICAD9_FOOTPRINT_SCHEMA = 20241229  # KiCad 9 .kicad_mod "version"

SUB_PART_PATTERN = re.compile(r"_\d(_\d)+$|_\d$")  # strip _1_1 / _2 etc.

# Only persist these properties when importing symbols
ALLOWED_SYMBOL_PROPERTIES = {
    "Value",
    "Reference",
    "Footprint",
    "Datasheet",
    "Description",
    "LCSC",
    "MNR",
}

# will be defined after environment bootstrap
PROJECT_DIR: Path
PROJECT_SYMBOL_LIB: Path
PROJECT_FOOTPRINT_LIB: Path
PROJECT_FOOTPRINT_LIB_NAME: str
PROJECT_3D_DIR: Path
INPUT_ZIP_FOLDER: Path
TEMP_MAP_FILE: Path

# ---------------------------------------------------------------------------------
# Small generic helpers
# ---------------------------------------------------------------------------------

def find_upward(target: str, start_path: Path) -> Path | None:
    """
    Walk upwards from start_path looking for either:
    - a folder with the exact name `target`, or
    - a file matching glob `target` (e.g. "*.kicad_pro").
    """
    for parent in [start_path] + list(start_path.parents):
        # Folder exact match
        candidate = parent / target
        if candidate.exists() and candidate.is_dir():
            return candidate
        # File glob
        matches = list(parent.glob(target))
        if matches:
            return matches[0]
    return None


def detect_project_version(start_path: Path) -> int:
    """
    Detect current project's KiCad 'schema version' to decide 8 vs 9 behavior.
    Order:
      1. Read (generator_version "X.Y") from nearest .kicad_sch
      2. Fallback to (version XXXXX) from .kicad_pro or .kicad_pcb
      3. Default KiCad 8 schema
    """

    def major_to_schema(ver_str: str) -> int:
        try:
            major = int(ver_str.split(".")[0])
        except Exception:
            return KICAD8_SCHEMA
        return KICAD9_SCHEMA if major >= 9 else KICAD8_SCHEMA

    sch_file = find_upward("*.kicad_sch", start_path)
    if sch_file and sch_file.exists():
        try:
            with open(sch_file, encoding="utf-8") as f:
                sch_data = loads(f.read())
            for node in sch_data:
                if (
                    isinstance(node, list)
                    and len(node) >= 2
                    and (
                        node[0] == Symbol("generator_version")
                        or node[0] == "generator_version"
                    )
                ):
                    ver = str(node[1]).strip('"')
                    schema = major_to_schema(ver)
                    logger.debug(f"Detectegenerator_version {ver} → schema {schema}")
                    return schema
        except Exception as e:
            logger.warning(
                f"Failed to parse {sch_file.name} for generator_version: {e}"
            )

    for pattern in ["*.kicad_pro", "*.kicad_pcb"]:
        proj_file = find_upward(pattern, start_path)
        if proj_file and proj_file.exists():
            try:
                with open(proj_file, encoding="utf-8") as f:
                    proj_data = loads(f.read())
                for node in proj_data:
                    if (
                        isinstance(node, list)
                        and len(node) >= 2
                        and (node[0] == Symbol("version") or node[0] == "version")
                    ):
                        ver_val = int(node[1])
                        logger.debug(
                            f"Detected version {ver_val} from {proj_file.name}"
                        )
                        return ver_val
            except Exception as e:
                logger.warning(f"Failed to parse {proj_file.name} for version: {e}")

    logger.warning("Could not detect KiCad version; defaulting to KiCad 8 (20221018).")
    return KICAD8_SCHEMA


def get_existing_main_symbols() -> set[str]:
    """Return the set of main symbol base names already in ProjectSymbols.kicad_sym."""
    return set(list_symbols_simple(PROJECT_SYMBOL_LIB, print_list=False))


def list_symbols_simple(sym_file: Path, print_list: bool = True) -> list[str]:
    """
    Return list of "main" symbol names from sym_file.
    Filters out sub-units like "_1_1".
    """
    if not sym_file.exists():
        if print_list:
            logger.warning(f"File not found: {sym_file.name}")
        return []

    try:
        with open(sym_file, "r", encoding="utf-8") as f:
            sexp_list = loads(f.read())
    except Exception as e:
        if print_list:
            logger.error(f"ERROR: Failed to parse S-expression in {sym_file.name}: {e}")
        return []

    symbols: list[str] = []
    for element in sexp_list[1:]:
        if (
            isinstance(element, list)
            and len(element) > 1
            and (element[0] == "symbol" or element[0] == Symbol("symbol"))
        ):
            symbol_name = str(element[1])
            if not SUB_PART_PATTERN.search(symbol_name):
                symbols.append(symbol_name)

    if print_list:
        logger.info(f"Found {len(symbols)} (main) symbols in {sym_file.name}:")
        logger.info(", ".join(symbols) if symbols else "No main symbols found.")

    return symbols


def find_sexp_element(sexp_list, target_tag: str):
    """Return the first S-expression (list) in sexp_list whose head == target_tag."""
    head_sym = Symbol(target_tag)
    for el in sexp_list:
        if isinstance(el, list) and el and (el[0] == target_tag or el[0] == head_sym):
            return el
    return None


def find_sexp_property(sexp_list, prop_name: str):
    """
    Return the first
        (property "<name>" "<value>" ...)
    in sexp_list with matching <name>.
    """
    prop_sym = Symbol("property")
    for el in sexp_list:
        if (
            isinstance(el, list)
            and len(el) > 2
            and (el[0] == "property" or el[0] == prop_sym)
        ):
            if str(el[1]) == prop_name:
                return el
    return None


def canonical_part_name(name: str) -> str:
    """Normalize symbol/asset base names for robust matching."""
    out = SUB_PART_PATTERN.sub("", str(name))
    if out.startswith("LIB_"):
        out = out[4:]
    return out


def _project_uri_for(path: Path) -> str:
    """Return a KiCad ${KIPRJMOD}-based URI for an absolute path."""
    rel = Path(os.path.relpath(path, PROJECT_DIR)).as_posix()
    return "${KIPRJMOD}" if rel in (".", "") else f"${{KIPRJMOD}}/{rel}"


def _ensure_library_table_entry(
    table_path: Path,
    root_tag: str,
    lib_name: str,
    uri: str,
    lib_type: str = "KiCad",
) -> None:
    """
    Ensure/update a single library entry in KiCad table files:
      - fp-lib-table  root tag: fp_lib_table
      - sym-lib-table root tag: sym_lib_table
    """
    root_sym = Symbol(root_tag)
    lib_sym = Symbol("lib")

    if table_path.exists():
        try:
            with open(table_path, "r", encoding="utf-8") as f:
                table = loads(f.read())
        except Exception as e:
            logger.warning(f"Could not parse {table_path.name}, recreating: {e}")
            table = [root_sym, [Symbol("version"), 7]]
    else:
        table = [root_sym, [Symbol("version"), 7]]

    # Repair older wrapped form: ((fp_lib_table ...)) / ((sym_lib_table ...))
    if (
        isinstance(table, list)
        and len(table) == 1
        and isinstance(table[0], list)
        and table[0]
    ):
        table = table[0]

    if not isinstance(table, list) or not table:
        table = [root_sym, [Symbol("version"), 7]]
    elif str(table[0]) != root_tag:
        table = [root_sym, [Symbol("version"), 7]]

    new_entry = [
        lib_sym,
        [Symbol("name"), lib_name],
        [Symbol("type"), lib_type],
        [Symbol("uri"), uri],
        [Symbol("options"), ""],
        [Symbol("descr"), ""],
    ]

    replaced = False
    for idx, el in enumerate(table):
        if not (isinstance(el, list) and el and str(el[0]) == "lib"):
            continue
        name_node = find_sexp_element(el[1:], "name")
        if name_node and len(name_node) > 1 and str(name_node[1]) == lib_name:
            table[idx] = new_entry
            replaced = True
            break

    if not replaced:
        table.append(new_entry)

    # Write a strict KiCad-compatible table text (avoid serializer quirks).
    lines = [f"({root_tag}", "  (version 7)"]
    for el in table:
        if not (isinstance(el, list) and el and str(el[0]) == "lib"):
            continue
        name_node = find_sexp_element(el[1:], "name")
        type_node = find_sexp_element(el[1:], "type")
        uri_node = find_sexp_element(el[1:], "uri")
        opts_node = find_sexp_element(el[1:], "options")
        descr_node = find_sexp_element(el[1:], "descr")
        name_val = str(name_node[1]) if name_node and len(name_node) > 1 else ""
        type_val = str(type_node[1]) if type_node and len(type_node) > 1 else lib_type
        uri_val = str(uri_node[1]) if uri_node and len(uri_node) > 1 else ""
        opts_val = str(opts_node[1]) if opts_node and len(opts_node) > 1 else ""
        descr_val = str(descr_node[1]) if descr_node and len(descr_node) > 1 else ""
        lines.append(
            f'  (lib (name "{name_val}") (type "{type_val}") (uri "{uri_val}") (options "{opts_val}") (descr "{descr_val}"))'
        )
    lines.append(")")

    with open(table_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def ensure_project_library_tables() -> None:
    """Make sure KiCad project lib tables point to current symbol/footprint locations."""
    try:
        fp_table = PROJECT_DIR / "fp-lib-table"
        sym_table = PROJECT_DIR / "sym-lib-table"

        fp_uri = _project_uri_for(PROJECT_FOOTPRINT_LIB)
        sym_uri = _project_uri_for(PROJECT_SYMBOL_LIB)

        _ensure_library_table_entry(
            table_path=fp_table,
            root_tag="fp_lib_table",
            lib_name=PROJECT_FOOTPRINT_LIB_NAME,
            uri=fp_uri,
            lib_type="KiCad",
        )
        _ensure_library_table_entry(
            table_path=sym_table,
            root_tag="sym_lib_table",
            lib_name="ProjectSymbols",
            uri=sym_uri,
            lib_type="KiCad",
        )
        logger.info(
            f"Updated KiCad lib tables: {fp_table.name}, {sym_table.name}"
        )
    except Exception as e:
        logger.warning(f"Failed to update KiCad lib tables: {e}")


def normalize_project_symbol_footprint_links() -> None:
    """
    Keep legacy behavior: all symbol footprint links use the active project
    footprint library nickname, independent of where files are stored.
    """
    if not PROJECT_SYMBOL_LIB.exists():
        return

    try:
        with open(PROJECT_SYMBOL_LIB, "r", encoding="utf-8") as f:
            sym_tree = loads(f.read())
    except Exception as e:
        logger.warning(f"Could not parse {PROJECT_SYMBOL_LIB.name}: {e}")
        return

    changed = False
    for element in sym_tree[1:]:
        if not (
            isinstance(element, list)
            and len(element) > 1
            and str(element[0]) == "symbol"
        ):
            continue

        prop = find_sexp_property(element, "Footprint")
        if prop and len(prop) > 2:
            raw_val = str(prop[2])
            fp_name = raw_val.split(":")[-1]
            new_val = f"{PROJECT_FOOTPRINT_LIB_NAME}:{fp_name}"
            if raw_val != new_val:
                prop[2] = new_val
                changed = True

        fp_elem = find_sexp_element(element, "footprint")
        if fp_elem and len(fp_elem) > 1:
            raw_val = str(fp_elem[1])
            fp_name = raw_val.split(":")[-1]
            new_val = f"{PROJECT_FOOTPRINT_LIB_NAME}:{fp_name}"
            if raw_val != new_val:
                fp_elem[1] = new_val
                changed = True

    if changed:
        with open(PROJECT_SYMBOL_LIB, "w", encoding="utf-8") as f:
            f.write(dumps(sym_tree, pretty_print=True))
        logger.info("Normalized symbol footprint links to current project footprint library.")


def relink_symbols_to_existing_footprints() -> None:
    """
    Ensure symbol Footprint links point to footprints that actually exist in the
    current footprint library directory.
    """
    if not PROJECT_SYMBOL_LIB.exists() or not PROJECT_FOOTPRINT_LIB.exists():
        return

    available = {p.stem for p in PROJECT_FOOTPRINT_LIB.glob("*.kicad_mod")}
    if not available:
        return

    try:
        with open(PROJECT_SYMBOL_LIB, "r", encoding="utf-8") as f:
            sym_tree = loads(f.read())
    except Exception as e:
        logger.warning(f"Could not parse {PROJECT_SYMBOL_LIB.name}: {e}")
        return

    changed = False
    for element in sym_tree[1:]:
        if not (
            isinstance(element, list)
            and len(element) > 1
            and str(element[0]) == "symbol"
        ):
            continue

        symbol_name = str(element[1])
        base_name = SUB_PART_PATTERN.sub("", symbol_name)

        prop = find_sexp_property(element, "Footprint")
        if not (prop and len(prop) > 2):
            continue

        raw_val = str(prop[2])
        current_fp = raw_val.split(":")[-1]
        if current_fp in available:
            wanted = f"{PROJECT_FOOTPRINT_LIB_NAME}:{current_fp}"
            if raw_val != wanted:
                prop[2] = wanted
                changed = True
            continue

        # Fallback to base symbol name if that footprint exists.
        if base_name in available:
            prop[2] = f"{PROJECT_FOOTPRINT_LIB_NAME}:{base_name}"
            changed = True

    if changed:
        with open(PROJECT_SYMBOL_LIB, "w", encoding="utf-8") as f:
            f.write(dumps(sym_tree, pretty_print=True))
        logger.info("Relinked symbol footprint fields to existing .kicad_mod files.")


# ---------------------------------------------------------------------------------
# Symbol conversion (8 <-> 9) helpers
# ---------------------------------------------------------------------------------

# ---------------------------------------------------------------------------------
# Environment bootstrap
# ---------------------------------------------------------------------------------

# Environment bootstrap (must run at import time so GUI can call functions)
# ---------------------------------------------------------------------------------

load_dotenv()

env_project_dir = os.getenv("KLM_PROJECT_DIR")
env_base_path = os.getenv("KLM_BASE_PATH")
if env_project_dir:
    _base_path = Path(env_project_dir).resolve()
elif env_base_path:
    _base_path = Path(env_base_path).resolve()
else:
    _base_path = (
        Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    )

if env_project_dir:
    project_file = find_upward("*.kicad_pro", _base_path)
    if not project_file:
        raise RuntimeError("No KiCad project (*.kicad_pro) found in KLM_PROJECT_DIR.")
else:
    project_file = find_upward("*.kicad_pro", _base_path)
    if not project_file:
        raise RuntimeError("No KiCad project (*.kicad_pro) found.")

PROJECT_DIR = project_file.parent
project_symbol_lib_name = os.getenv(
    "KLM_SYMBOL_LIB", "../data/symbols/ProjectSymbols.kicad_sym"
)
PROJECT_SYMBOL_LIB = (PROJECT_DIR / project_symbol_lib_name).resolve()
project_footprint_dir_name = os.getenv(
    "KLM_FOOTPRINT_DIR", "../data/footprints/ProjectFootprints.pretty"
)
PROJECT_FOOTPRINT_LIB = (PROJECT_DIR / project_footprint_dir_name).resolve()
PROJECT_FOOTPRINT_LIB_NAME = PROJECT_FOOTPRINT_LIB.stem

data_root_name = os.getenv("KLM_DATA_DIR", "klm_data")
KLM_DATA_DIR = (PROJECT_DIR / data_root_name).resolve()
project_3d_dir_name = os.getenv("KLM_3D_DIR", "../data/3dmodels")
PROJECT_3D_DIR = (PROJECT_DIR / project_3d_dir_name).resolve()
input_folder_name = os.getenv("INPUT_ZIP_FOLDER", "library_input")
INPUT_ZIP_FOLDER = KLM_DATA_DIR / input_folder_name
OUTPUT_ZIP_FOLDER = KLM_DATA_DIR / "library_output"
IMAGE_FOLDER = KLM_DATA_DIR / "images"

TEMP_MAP_FILE = INPUT_ZIP_FOLDER / "footprint_to_symbol_map.json"

os.makedirs(PROJECT_SYMBOL_LIB.parent, exist_ok=True)
os.makedirs(PROJECT_FOOTPRINT_LIB, exist_ok=True)
os.makedirs(PROJECT_3D_DIR, exist_ok=True)
os.makedirs(KLM_DATA_DIR, exist_ok=True)
os.makedirs(INPUT_ZIP_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_ZIP_FOLDER, exist_ok=True)
os.makedirs(IMAGE_FOLDER, exist_ok=True)
ensure_project_library_tables()
normalize_project_symbol_footprint_links()

__all__ = [name for name in globals() if not name.startswith("__")]
