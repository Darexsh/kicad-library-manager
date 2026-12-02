"""Background EasyEDA downloads for the GUI."""

try:
    from ..easyeda_integration import import_component
except ImportError:
    from easyeda_integration import import_component


def _easyeda_import_worker(import_entries, options, overwrite, queue) -> None:
    succeeded = 0
    failed = 0

    def report(message: str) -> None:
        queue.put(("log", message))

    for part_number, component_name in import_entries:
        progress_label = f"{part_number} ({component_name})" if component_name else part_number
        queue.put(("progress", f"Downloading {progress_label} from EasyEDA..."))
        try:
            result = import_component(
                part_number,
                options,
                overwrite=overwrite,
                log=report,
                name_override=component_name,
            )
            succeeded += 1
            queue.put(("result", result))
        except Exception as exc:
            failed += 1
            queue.put(("error", part_number, str(exc)))

    queue.put(("complete", succeeded, failed))


__all__ = ["_easyeda_import_worker"]
