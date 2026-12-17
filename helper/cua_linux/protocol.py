import json
import signal
import sys
import threading
import traceback

from .errors import NativeFailure


class Server:
    """One JSONL connection to the DSH Host."""

    def __init__(self, service):
        self.service = service
        self.write_lock = threading.Lock()
        self.active_id = None
        self.active_cancel = None
        self.worker = None
        self.release_after_operation = False
        self.state_lock = threading.Lock()

    def emit(self, value: dict) -> None:
        line = json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self.write_lock:
            sys.stdout.write(line)
            sys.stdout.flush()

    def handle(self, request: dict) -> None:
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        if not isinstance(request_id, str) or not isinstance(method, str):
            return
        if self.active_id is not None:
            self.emit(
                {
                    "id": request_id,
                    "error": {
                        "code": "NATIVE_BUSY",
                        "message": "Another operation is still running",
                    },
                }
            )
            return
        cancel = threading.Event()
        self.active_id = request_id
        self.active_cancel = cancel

        def run():
            try:
                result = self.service.dispatch(
                    method, params if isinstance(params, dict) else {}, cancel
                )
                self.finish(request_id, {"id": request_id, "result": result})
            except NativeFailure as failure:
                self.finish(
                    request_id,
                    {
                        "id": request_id,
                        "error": {"code": failure.code, "message": failure.message},
                    },
                )
            except Exception as error:
                traceback.print_exc(file=sys.stderr)
                self.finish(
                    request_id,
                    {
                        "id": request_id,
                        "error": {"code": "NATIVE_ERROR", "message": str(error)},
                    },
                )

        self.worker = threading.Thread(target=run, name="cua-operation", daemon=True)
        self.worker.start()

    def finish(self, request_id: str, message: dict) -> None:
        release = False
        with self.state_lock:
            if self.active_id == request_id:
                release = "error" in message or self.active_cancel.is_set()
                self.active_id = None
                self.active_cancel = None
                if self.release_after_operation:
                    self.release_after_operation = False
                    release |= self.service.input_blocked
        if release:
            self.release_held()
        self.emit(message)

    def release_held(self) -> None:
        try:
            self.service.release_inputs()
        except Exception as error:
            print(
                f"[cua-linux] could not release held inputs: {error}",
                file=sys.stderr,
                flush=True,
            )

    def set_input_blocked(self, blocked: bool) -> None:
        release = False
        with self.state_lock:
            self.service.set_input_blocked(blocked)
            if not blocked:
                self.release_after_operation = False
            elif self.active_id is None:
                release = True
            else:
                self.release_after_operation = True
        if release:
            self.release_held()

    def cancel(self, request_id: str) -> None:
        if request_id == self.active_id and self.active_cancel is not None:
            self.active_cancel.set()

    def serve(self) -> None:
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    print(
                        "[cua-linux] ignored a malformed frame",
                        file=sys.stderr,
                        flush=True,
                    )
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("type") == "cancel":
                    request_id = message.get("id")
                    if isinstance(request_id, str):
                        self.cancel(request_id)
                    continue
                if message.get("type") == "inputBlocked":
                    self.set_input_blocked(bool(message.get("blocked")))
                    continue
                self.handle(message)
        finally:
            if self.worker is not None:
                self.worker.join(timeout=2)
            self.service.close()

    def close(self) -> None:
        if self.worker is not None:
            self.worker.join(timeout=2)
        self.service.close()


def install_signals() -> None:
    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
