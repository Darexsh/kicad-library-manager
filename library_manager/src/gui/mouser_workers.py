"""Background tasks for Mouser BOM parsing and cart submission."""

import contextlib
import time as _time


def _import_mouser():
    """Import the Mouser service in plugin and source-run layouts."""
    try:
        from .. import mouser_integration as mouser
    except (ImportError, ValueError):
        import mouser_integration as mouser
    return mouser


def _parse_bom_worker(bom_path: str, group_by_field: str | None, queue) -> None:
    try:
        mouser = _import_mouser()
        handler = mouser.BOMHandler()
        data = handler.process_bom_file(bom_path, group_by_field=group_by_field)
        queue.put(("ok", data))
    except Exception as e:
        queue.put(("error", str(e)))


def _submit_order_worker(data_for_order: dict, queue) -> None:
    try:
        mouser = _import_mouser()
        client = mouser.MouserOrderClient()

        class QueueWriter:
            def write(self, s):
                if s is None:
                    return
                for line in str(s).splitlines():
                    if line.strip():
                        queue.put(("log", line))

            def flush(self): pass

        writer = QueueWriter()
        with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
            attempts = 0
            success = False
            for attempts in range(mouser.API_TIMEOUT_MAX_RETRIES):
                queue.put(("log", f"Attempt {attempts+1}/{mouser.API_TIMEOUT_MAX_RETRIES}"))
                try:
                    ok = client.order_parts_from_data_array(dict(data_for_order))
                except Exception as e:
                    ok = False
                    queue.put(("log", f"Exception during order attempt: {e}"))
                if ok:
                    success = True
                    break
                if attempts < mouser.API_TIMEOUT_MAX_RETRIES - 1:
                    queue.put(("log", f"Attempt failed. Retrying in {mouser.API_TIMEOUT_SLEEP_S} s..."))
                    _time.sleep(mouser.API_TIMEOUT_SLEEP_S)
            queue.put(("log", f"[INFO] Final result: Attempts -> {attempts+1}, Success -> {success}"))
        queue.put(("ok", success))
    except Exception as e:
        queue.put(("error", str(e)))

__all__ = ["_import_mouser", "_parse_bom_worker", "_submit_order_worker"]
