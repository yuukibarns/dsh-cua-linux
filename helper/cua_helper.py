#!/usr/bin/env python3
"""Entry point for the Linux Computer Use helper."""

import os
import sys

from cua_linux.backends import create_backend
from cua_linux.errors import NativeFailure
from cua_linux.options import Options
from cua_linux.protocol import Server, install_signals
from cua_linux.service import Service


def main() -> int:
    install_signals()
    options = Options.from_env(os.environ)
    try:
        backend = create_backend(options.backend, options)
    except NativeFailure as failure:
        print(
            f"[cua-linux] {failure.code}: {failure.message}",
            file=sys.stderr,
            flush=True,
        )
        return 1
    service = Service(backend, input_blocked=options.input_blocked)
    try:
        server = Server(service)
        server.serve()
    except KeyboardInterrupt:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
