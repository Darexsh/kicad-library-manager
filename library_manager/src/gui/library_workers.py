"""Background tasks for project library and DRC operations."""

from pathlib import Path
import zipfile

try:
    from .. import gui_core as _gui_core
    from .. import library_manager as _library_manager
except ImportError:
    import gui_core as _gui_core
    import library_manager as _library_manager


def _scan_zip_folder_worker(folder_str: str, queue) -> None:
    try:
        rows = _gui_core.scan_zip_folder(Path(folder_str))
        queue.put(("ok", rows))
    except Exception as e:
        queue.put(("error", str(e)))

def _process_archives_worker(
    paths,
    is_purge,
    rename_assets,
    use_symbol_name,
    delete_archives,
    queue,
) -> None:
    try:
        if delete_archives:
            if not is_purge:
                raise ValueError("An archive can only be removed after a purge.")
            unreadable = [path for path in paths if not zipfile.is_zipfile(path)]
            if unreadable:
                raise ValueError(f"Cannot purge unreadable archive: {unreadable[0]}")

        ok = _gui_core.process_archives(
            [Path(p) for p in paths],
            is_purge=is_purge,
            rename_assets=rename_assets,
            use_symbol_name=use_symbol_name,
        )
        if ok and delete_archives:
            for path in paths:
                Path(path).unlink(missing_ok=True)
        queue.put(("ok", ok))
    except Exception as e:
        queue.put(("error", str(e)))

def _list_symbols_worker(queue) -> None:
    try:
        symbols = _gui_core.list_project_symbols()
        queue.put(("ok", symbols))
    except Exception as e:
        queue.put(("error", str(e)))

def _export_symbols_worker(selected_symbols, queue) -> None:
    try:
        success, export_paths = _gui_core.export_symbols_with_checks(selected_symbols)
        queue.put(("ok", success, [str(p) for p in export_paths]))
    except Exception as e:
        queue.put(("error", str(e)))

def _delete_symbols_worker(selected_symbols, queue) -> None:
    try:
        from sexpdata import loads, dumps

        project_symbol_lib = _library_manager.PROJECT_SYMBOL_LIB
        project_footprint_lib = _library_manager.PROJECT_FOOTPRINT_LIB
        project_3d_dir = _library_manager.PROJECT_3D_DIR
        deleted_syms = deleted_fp = deleted_3d = 0
        linked_footprints = set()

        with open(project_symbol_lib, "r", encoding="utf-8") as f:
            sym_data = loads(f.read())

        new_sym_data = [sym_data[0]]
        for el in sym_data[1:]:
            if not (isinstance(el, list) and len(el) > 1 and str(el[0]) == "symbol"):
                new_sym_data.append(el)
                continue

            sym_name = str(el[1])
            if sym_name in selected_symbols:
                for item in el:
                    if (
                        isinstance(item, list)
                        and len(item) >= 3
                        and str(item[0]) == "property"
                        and str(item[1]) == "Footprint"
                    ):
                        fp_name = str(item[2]).split(":")[-1]
                        linked_footprints.add(fp_name)
                deleted_syms += 1
                continue
            new_sym_data.append(el)

        if deleted_syms:
            with open(project_symbol_lib, "w", encoding="utf-8") as f:
                f.write(dumps(new_sym_data, pretty_print=True))

        for fp_name in linked_footprints:
            fp_path = project_footprint_lib / f"{fp_name}.kicad_mod"
            if fp_path.exists():
                fp_path.unlink()
                deleted_fp += 1
            for suffix in (".stp", ".step", ".wrl"):
                model_path = project_3d_dir / f"{fp_name}{suffix}"
                if model_path.exists():
                    model_path.unlink()
                    deleted_3d += 1

        queue.put(("ok", deleted_syms, deleted_fp, deleted_3d))
    except Exception as e:
        queue.put(("error", str(e)))

def _update_drc_worker(queue) -> None:
    try:
        layers = _gui_core.detect_drc_layer_count()
        ok = _gui_core.update_drc_rules()
        queue.put(("ok", ok, layers))
    except Exception as e:
        queue.put(("error", str(e)))

__all__ = [
    "_delete_symbols_worker",
    "_export_symbols_worker",
    "_list_symbols_worker",
    "_process_archives_worker",
    "_scan_zip_folder_worker",
    "_update_drc_worker",
]
