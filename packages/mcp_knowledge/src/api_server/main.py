# Copyright 2026 NXP
#
# NXP Proprietary. This software is owned or controlled by NXP and may
# only be used strictly in accordance with the applicable license terms.
# By expressly accepting such terms or by downloading, installing,
# activating and/or otherwise using the software, you are agreeing that
# you have read, and that you agree to comply with and are bound by,
# such license terms.  If you do not agree to be bound by the applicable
# license terms, then you may not retain, install, activate or otherwise
# use the software.

"""Standalone entry point: ``python -m nxp.mcp.knowledge.api_server.main``.

See ``api_server/README.md`` for full startup instructions, curl examples,
and a JavaScript ``fetch()`` polling example.

IMPORTANT (single-process limitation): the default operation store
(:class:`~api_server.operations.store.InMemoryOperationStore`) keeps state
only in this process's memory. Run with a single uvicorn worker
(``--workers 1``, the default) so that a client polling
``GET /api/operations/{operation_id}`` always reaches the worker that holds
the operation. Running multiple workers (or restarting the process) loses
in-flight/async operation state - see the ``OperationStore`` docstring for
how to plug in a shared backend instead.
"""
from __future__ import annotations

import argparse
import logging

import uvicorn

from .app import create_app
from .config import ApiServerSettings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the NXP Knowledge Base FastAPI HTTP/RPC server."
    )
    parser.add_argument("--host", default=None, help="Bind host (default 127.0.0.1 or $KNOWLEDGE_API_HOST).")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default 8000 or $KNOWLEDGE_API_PORT).")
    parser.add_argument(
        "--config",
        default=None,
        help="Path to a knowledge server YAML config (same format as the MCP server).",
    )
    parser.add_argument(
        "--cors-origin",
        action="append",
        default=None,
        dest="cors_origins",
        help="Allowed CORS origin (repeatable). Overrides $KNOWLEDGE_API_CORS_ORIGINS.",
    )
    parser.add_argument("--reload", action="store_true", help="Enable uvicorn auto-reload (dev only).")
    return parser


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    args = build_arg_parser().parse_args(argv)

    settings = ApiServerSettings.from_env()
    if args.host:
        settings.host = args.host
    if args.port is not None:
        if not 0 <= args.port <= 65535:
            raise SystemExit(f"--port must be between 0 and 65535 (got {args.port})")
        settings.port = args.port
    if args.config:
        settings.knowledge_config_path = args.config
    if args.cors_origins:
        settings.cors_allow_origins = args.cors_origins

    app = create_app(settings)
    # workers=1 (the uvicorn default) is intentional - see module docstring.
    uvicorn.run(app, host=settings.host, port=settings.port, reload=args.reload)


if __name__ == "__main__":
    main()
