class NativeFailure(Exception):
    """A refusal with a stable code returned to the DSH Host."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def fail_if(cancelled, message: str = "Operation was cancelled") -> None:
    if cancelled is not None and cancelled.is_set():
        raise NativeFailure("NATIVE_CANCELLED", message)
