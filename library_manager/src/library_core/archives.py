"""Component ZIP import, purge, and project symbol export operations."""

import logging
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from sexpdata import Symbol, dumps, loads

from .project import *  # noqa: F401,F403
from .project import logger

from .symbols import *  # noqa: F401,F403
from .assets import *  # noqa: F401,F403

def process_zip(zip_file, rename_assets: bool = False, use_symbol_name: bool = False):
    """
    Import one vendor ZIP:
    - extract
    - import/normalize symbols
    - rename assets if requested
    - convert footprints to project schema and localize model paths
    - copy STEP and WRL models
    """
    if use_symbol_name:
        logger.info(
            f"Using symbol name as footprint and 3D model name for {zip_file.name}"
        )

    # Prep temp extraction dir
    zip_file = Path(str(zip_file).strip()).resolve()
    tempdir = (INPUT_ZIP_FOLDER / "temp_extracted").resolve()
    if tempdir.exists():
        shutil.rmtree(tempdir)
    tempdir.mkdir(exist_ok=True)

    logger.debug(f"Importing ZIP: {zip_file}")
    logger.debug(f"Temporary extraction folder: {tempdir}")

    try:
        with zipfile.ZipFile(zip_file, "r") as zip_ref:
            zip_ref.extractall(tempdir)
    except Exception as e:
        logger.error(f"[FAIL] Error extracting ZIP file {zip_file.name}: {e}")
        return

    # Detect KiCad + 3D roots inside extraction
    all_dirs = [p for p in tempdir.rglob("*") if p.is_dir()]
    kicad_root = None
    model_root = None

    for d in all_dirs:
        if d.name.lower() == "kicad":
            kicad_root = d
        elif d.name.lower() == "3d":
            model_root = d

    if not kicad_root and not model_root:
        subs = [f for f in tempdir.iterdir() if f.is_dir()]
        if len(subs) == 1:
            nested_root = subs[0]
            logger.debug(f"Found nested folder: {nested_root.name}")
            for d in nested_root.rglob("*"):
                if d.is_dir() and d.name.lower() == "kicad":
                    kicad_root = d
                elif d.is_dir() and d.name.lower() == "3d":
                    model_root = d

    if not kicad_root:
        kicad_root = tempdir
        logger.warning("KiCad folder not found, using temp root.")
    if not model_root:
        model_root = tempdir
        logger.warning("3D folder not found, using temp root.")

    logger.debug(f"KiCad root detected: {kicad_root}")
    logger.debug(f"3D root detected: {model_root}")

    # --- symbols ---
    symbol_files = list(kicad_root.rglob("*.kicad_sym"))
    logger.debug(f"Found {len(symbol_files)} .kicad_sym files.")

    if not symbol_files:
        logger.error(f"[FAIL] No symbol files found in extracted ZIP {zip_file.name}.")
        shutil.rmtree(tempdir)
        return

    symbols_added = False
    for sym_file in symbol_files:
        logger.debug(f"Processing symbol file: {sym_file}")
        if append_symbols_from_file(
            sym_file, rename_assets=(rename_assets or use_symbol_name)
        ):
            symbols_added = True

    if not symbols_added and not TEMP_MAP_FILE.exists():
        logger.warning("No new symbols added — skipping footprints and 3D models.")
        shutil.rmtree(tempdir)
        return

    # load footprint_map after symbol import
    footprint_map = {}
    if TEMP_MAP_FILE.exists():
        with open(TEMP_MAP_FILE, "r") as f:
            footprint_map = json.load(f)
        logger.debug(f"Loaded footprint map with {len(footprint_map)} entries.")

    # --- rename assets in temp if desired ---
    if rename_assets or use_symbol_name:
        mode = "Symbol-name based" if use_symbol_name else "Default"
        logger.info(f"Renaming of Footprints/3D Models ENABLED ({mode}).")

        rename_count = rename_extracted_assets(
            tempdir, footprint_map, use_symbol_name=use_symbol_name
        )

        if rename_count > 0 and TEMP_MAP_FILE.exists():
            with open(TEMP_MAP_FILE, "r") as f:
                footprint_map = json.load(f)
        logger.info(f"Renamed {rename_count} assets.")

    # --- footprints ---
    project_version = detect_project_version(PROJECT_DIR)
    dst_schema = (
        KICAD8_SCHEMA
        if project_version < KICAD9_SCHEMA
        else KICAD9_FOOTPRINT_SCHEMA
    )

    for mod_file in kicad_root.rglob("*.kicad_mod"):
        dest = PROJECT_FOOTPRINT_LIB / mod_file.name
        if dest.exists():
            logger.warning(f'Skipped footprint "{mod_file.name}": already exists.')
            continue

        try:
            with open(mod_file, "r", encoding="utf-8") as f:
                mod_text = f.read()

            # detect source schema
            src_schema = KICAD8_SCHEMA
            mver = re.search(r"\(version\s+(\d+)\)", mod_text)
            if mver:
                try:
                    src_schema = int(mver.group(1))
                except ValueError:
                    pass

            # Normalize version/root
            if src_schema != dst_schema:
                mod_text = force_footprint_version(mod_text, dst_schema)

            # Fix arcs (KiCad 9 only)
            if dst_schema >= KICAD9_FOOTPRINT_SCHEMA:
                before = mod_text.count("(angle")
                mod_text = fix_all_fp_arcs(mod_text)
                after = mod_text.count("(angle")
                logger.info(f"{mod_file.name}: converted {before - after} arc(s)")

            # --- Localize 3D paths first ---
            mod_text = localize_3d_model_path(mod_file, footprint_map, mod_text)

            # --- Then reset 3D model offsets (center models) ---
            #   This ensures any large vendor offsets are zeroed
            offset_pattern = re.compile(
                r'\(at\s*\(\s*xyz\s+[-\d\.eE\s]+\)\)',
                flags=re.IGNORECASE
            )
            if offset_pattern.search(mod_text):
                mod_text = offset_pattern.sub('(at (xyz 0 0 0))', mod_text)
                logger.debug(f"{mod_file.name}: normalized 3D model offset to (0,0,0)")


            # Write final footprint
            with open(dest, "w", encoding="utf-8") as outf:
                outf.write(mod_text)

            logger.info(
                f'Added footprint "{mod_file.name}" '
                f'(KiCad {"8" if dst_schema < KICAD9_SCHEMA else "9"} schema).'
            )

        except Exception as e:
            logger.error(f"[FAIL] Error processing footprint {mod_file.name}: {e}")

    # --- 3D models ---
    copied_3d_count = 0
    for model_file in model_root.rglob("*"):
        if not model_file.is_file() or model_file.suffix.lower() not in {".stp", ".step", ".wrl"}:
            continue
        dest_file = PROJECT_3D_DIR / model_file.name
        if dest_file.exists():
            logger.warning(f'Skipped 3D model "{model_file.name}" (already exists).')
            continue
        try:
            shutil.copy(model_file, dest_file)
            copied_3d_count += 1
            logger.info(f'Copied 3D model "{model_file.name}" → {PROJECT_3D_DIR.name}')
        except Exception as e:
            logger.error(f"[FAIL] Error copying 3D model {model_file.name}: {e}")

    if copied_3d_count == 0:
        logger.warning("No new 3D models found or copied.")

    # cleanup temp + temp map
    relink_symbols_to_existing_footprints()
    shutil.rmtree(tempdir)
    if TEMP_MAP_FILE.exists():
        TEMP_MAP_FILE.unlink()

    logger.info(f"Finished importing {zip_file.name}")




def purge_zip_contents(zip_path: Path):
    """
    Delete from the project whatever the given vendor ZIP previously added:
    - symbols in ProjectSymbols.kicad_sym
    - .kicad_mod footprints in ProjectFootprints.pretty
    - STEP and WRL 3D models in /3dmodels
    """
    tempdir = INPUT_ZIP_FOLDER / "temp_extracted_purge"
    if tempdir.exists():
        shutil.rmtree(tempdir)
    tempdir.mkdir(exist_ok=True)

    logger.info(f"--- Purging contents of {zip_path.name} ---")

    try:
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            all_zip_names = zip_ref.namelist()
    except Exception as e:
        logger.error(f"Error reading ZIP file {zip_path.name}: {e}")
        shutil.rmtree(tempdir)
        return

    symbols_to_delete = set()
    original_footprint_stems = set()
    original_model_stems = set()

    # identify what needs to be purged
    for name in all_zip_names:
        name_path = Path(name)

        if name_path.suffix == ".kicad_sym":
            try:
                with zipfile.ZipFile(zip_path, "r") as zip_ref:
                    zip_ref.extract(name, tempdir)
                extracted_sym_file = tempdir / name

                with open(extracted_sym_file, "r", encoding="utf-8") as f:
                    sexp_list = loads(f.read())

                for element in sexp_list[1:]:
                    if (
                        isinstance(element, list)
                        and len(element) > 1
                        and (element[0] == "symbol" or element[0] == Symbol("symbol"))
                    ):
                        sym_name = str(element[1])
                        base_name = canonical_part_name(sym_name)
                        symbols_to_delete.add(base_name)

            except Exception as e:
                logger.error(f"Error processing symbol file {name} during purge: {e}")

        elif name_path.suffix == ".kicad_mod":
            original_footprint_stems.add(name_path.stem)

        elif name_path.suffix.lower() in {".stp", ".step", ".wrl"}:
            original_model_stems.add(name_path.stem)

    # remove symbols from ProjectSymbols.kicad_sym
    if symbols_to_delete and PROJECT_SYMBOL_LIB.exists():
        logger.info(
            f"Attempting to delete {len(symbols_to_delete)} main symbols from {PROJECT_SYMBOL_LIB.name}..."
        )

        try:
            with open(PROJECT_SYMBOL_LIB, "r", encoding="utf-8") as f:
                project_sexp = loads(f.read())

            deleted_count = 0
            new_project_sexp = [project_sexp[0]]

            for element in project_sexp[1:]:
                if (
                    isinstance(element, list)
                    and len(element) > 1
                    and (element[0] == "symbol" or element[0] == Symbol("symbol"))
                ):
                    symbol_name = str(element[1])
                    base_name = canonical_part_name(symbol_name)
                    if base_name in symbols_to_delete:
                        deleted_count += 1
                        continue
                new_project_sexp.append(element)

            if deleted_count > 0:
                with open(PROJECT_SYMBOL_LIB, "w", encoding="utf-8") as f:
                    f.write(dumps(new_project_sexp, pretty_print=True))
                logger.info(
                    f"Deleted {deleted_count} symbol block(s) corresponding to {len(symbols_to_delete)} main symbols."
                )
            else:
                logger.info("No matching symbols found for deletion.")

        except Exception as e:
            logger.error(f"ERROR during S-expression symbol deletion: {e}")

    # remove .kicad_mod footprints
    deleted_fp_count = 0
    stems_checked = set()
    stems_to_check = set()
    for stem in original_footprint_stems.union(symbols_to_delete):
        c = canonical_part_name(stem)
        stems_to_check.add(stem)
        stems_to_check.add(c)
        stems_to_check.add(f"LIB_{c}")

    for stem in stems_to_check:
        fp_path = PROJECT_FOOTPRINT_LIB / (stem + ".kicad_mod")
        if fp_path.exists():
            fp_path.unlink()
            deleted_fp_count += 1

        stems_checked.add(stem)

    logger.info(
        f"Deleted {deleted_fp_count} footprints from {PROJECT_FOOTPRINT_LIB.name}."
    )

    # remove STEP models
    deleted_3d_count = 0
    stems_to_check = set()
    for stem in original_model_stems.union(symbols_to_delete):
        c = canonical_part_name(stem)
        stems_to_check.add(stem)
        stems_to_check.add(c)
        stems_to_check.add(f"LIB_{c}")
    for stem in stems_to_check:
        for suffix in (".stp", ".step", ".wrl"):
            model_path = PROJECT_3D_DIR / (stem + suffix)
            if model_path.exists():
                model_path.unlink()
                deleted_3d_count += 1

    logger.info(
        f"Deleted {deleted_3d_count} 3D model files from {PROJECT_3D_DIR.name}."
    )

    shutil.rmtree(tempdir)


def export_symbols(selected_symbols: list[str]) -> list[Path]:
    """
    Export selected symbols (plus their footprints + 3D models) into
    library_output/LIB_<part>.zip with subfolders KiCad/ and 3D/.
    """
    import unicodedata

    export_paths: list[Path] = []

    try:
        if not selected_symbols:
            logger.error("[FAIL] No symbols provided for export.")
            return []

        if not PROJECT_SYMBOL_LIB.exists():
            logger.error("[FAIL] Project symbol library not found.")
            return []

        with open(PROJECT_SYMBOL_LIB, "r", encoding="utf-8") as f:
            sym_tree = loads(f.read())

        # map symbol -> "LIB:FootprintName"
        symbol_footprints: dict[str, str] = {}
        for el in sym_tree[1:]:
            if isinstance(el, list) and len(el) > 1 and str(el[0]) == "symbol":
                sym_name = str(el[1])
                footprint = None
                for item in el:
                    if (
                        isinstance(item, list)
                        and len(item) >= 3
                        and str(item[0]) == "property"
                        and str(item[1]) == "Footprint"
                    ):
                        footprint = str(item[2])
                        break
                if footprint:
                    symbol_footprints[sym_name] = footprint

        output_root = INPUT_ZIP_FOLDER.parent / "library_output"
        output_root.mkdir(parents=True, exist_ok=True)

        def normalize_name(s: str) -> str:
            return re.sub(r"[^A-Za-z0-9]", "", s).lower()

        for sym in selected_symbols:
            # find footprint ref either by exact symbol or LIB_symbol
            footprint_ref = None
            for name in [sym, f"LIB_{sym}"]:
                if name in symbol_footprints:
                    footprint_ref = symbol_footprints[name]
                    break

            if not footprint_ref:
                logger.warning(f"Symbol '{sym}' has no footprint assigned, skipping.")
                continue

            footprint_basename = footprint_ref.split(":")[-1]
            found_fp = None
            tgt_norm = normalize_name(footprint_basename)
            for fp in PROJECT_FOOTPRINT_LIB.rglob("*.kicad_mod"):
                if normalize_name(fp.stem) == tgt_norm:
                    found_fp = fp
                    break
            if not found_fp:
                logger.warning(
                    f"Footprint '{footprint_basename}' not found for {sym}, skipping."
                )
                continue

            # extract symbol definition
            single_symbol_sexpr = None
            for el in sym_tree[1:]:
                if (
                    isinstance(el, list)
                    and len(el) > 1
                    and str(el[0]) == "symbol"
                    and (str(el[1]) == sym or str(el[1]) == f"LIB_{sym}")
                ):
                    single_symbol_sexpr = el
                    break
            if not single_symbol_sexpr:
                logger.warning(
                    f"Symbol '{sym}' not found in {PROJECT_SYMBOL_LIB.name}."
                )
                continue

            # prep temp layout for this export
            part_name = sym
            zip_name = f"LIB_{part_name}.zip"
            part_folder = output_root / part_name
            kicad_folder = part_folder / "KiCad"
            model_folder = part_folder / "3D"

            if part_folder.exists():
                shutil.rmtree(part_folder)
            kicad_folder.mkdir(parents=True, exist_ok=True)
            model_folder.mkdir(parents=True, exist_ok=True)

            # write symbol file
            symbol_out = kicad_folder / f"{part_name}.kicad_sym"
            with open(symbol_out, "w", encoding="utf-8") as f:
                f.write(
                    "(kicad_symbol_lib (version 20211014) (generator CSE-Manager)\n"
                )
                f.write("  " + dumps(single_symbol_sexpr, pretty_print=True) + "\n)\n")

            # copy footprint
            fp_out = kicad_folder / found_fp.name
            shutil.copy2(found_fp, fp_out)

            # parse footprint to find model paths
            model_blocks = []
            collecting = False
            depth = 0
            current_block = []

            with open(found_fp, "r", encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not collecting and (
                        "(model" in line or line == "model" or line.endswith("model")
                    ):
                        collecting = True
                        depth = line.count("(") - line.count(")")
                        current_block = [line]
                        continue
                    if collecting:
                        current_block.append(line)
                        depth += line.count("(") - line.count(")")
                        if depth <= 0:
                            model_blocks.append(" ".join(current_block))
                            collecting = False
                            current_block = []

            resolved_models = []
            for block in model_blocks:
                try:
                    m = re.search(
                        r'["\']?([^"\']+\.(?:stp|step|wrl))["\']?',
                        block,
                        flags=re.IGNORECASE,
                    )
                    if not m:
                        logger.warning(
                            f"Could not extract model path from block: {block[:80]}..."
                        )
                        continue

                    raw_path = m.group(1).replace("\\", "/")
                    # normalize weird unicode / escapes
                    raw_path = unicodedata.normalize("NFKC", raw_path)
                    raw_path = raw_path.encode("ascii", "ignore").decode()

                    raw_path = os.path.expandvars(raw_path)
                    for env_var in (
                        "${KICAD7_3DMODEL_DIR}",
                        "${KICAD6_3DMODEL_DIR}",
                        "${KICAD8_3DMODEL_DIR}",
                    ):
                        raw_path = raw_path.replace(env_var, "3d_models")

                    model_path = Path(raw_path)
                    if "${KIPRJMOD}" in str(model_path):
                        model_path = Path(
                            str(model_path).replace("${KIPRJMOD}", str(PROJECT_DIR))
                        )

                    if model_path.exists():
                        resolved_models.append(model_path)
                        logger.debug(f"Found 3D model for {sym}: {model_path}")
                    else:
                        # try relative to footprint dir
                        rel_model = (
                            PROJECT_FOOTPRINT_LIB.parent / model_path.name
                        ).resolve()
                        if rel_model.exists():
                            resolved_models.append(rel_model)
                            logger.debug(
                                f"Found relative 3D model for {sym}: {rel_model}"
                            )
                        else:
                            project_model = (PROJECT_3D_DIR / model_path.name).resolve()
                            if project_model.exists():
                                resolved_models.append(project_model)
                                logger.debug(f"Found project 3D model for {sym}: {project_model}")
                            else:
                                logger.warning(f"3D model not found: {model_path}")

                except Exception as e:
                    logger.warning(f"Failed to parse model block: {e}")

            for model_path in resolved_models:
                if model_path.exists():
                    shutil.copy2(model_path, model_folder / model_path.name)

            # zip up part_folder into LIB_<part>.zip (inside library_output)
            zip_path = output_root / zip_name
            shutil.make_archive(
                base_name=str(zip_path.with_suffix("")),
                format="zip",
                root_dir=output_root,
                base_dir=part_folder.name,
            )
            export_paths.append(zip_path)

            logger.info(f"Exported {zip_name}")
            shutil.rmtree(part_folder)

        if export_paths:
            logger.info(f"Created {len(export_paths)} ZIP file(s) in {output_root}")
        else:
            logger.warning("No ZIPs created.")
        logger.info(f"Output directory: {output_root}")
        return export_paths

    except Exception as e:
        logger.error(f"[FAIL] Export failed: {e}")
        return []


# ---------------------------------------------------------------------------------

__all__ = [name for name in globals() if not name.startswith("__")]
