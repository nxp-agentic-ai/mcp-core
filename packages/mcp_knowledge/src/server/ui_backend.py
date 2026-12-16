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

"""Run the HTTP backend (api_server) inside the MCP server process.

Started when ``settings.ui_server.enabled`` is true. The backend runs in a
daemon thread and is shut down when the MCP server process exits.

The configured port is fixed. It is bound exclusively (no port sharing), so a
second process fails loudly instead of silently sharing the port. If the port
is already served by a knowledge backend using the same config file and
database, that instance is reused; otherwise an error is logged.
"""
import atexit
import json
import logging
import os
import socket
import sys
import threading
import urllib.request

from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME

logger = logging.getLogger(MCP_SERVER_NAME)

_LOCK = threading.Lock()
_STATE: dict = {}


def _bind_exclusive(host: str, port: int) -> socket.socket:
    """Bind a listening socket that no other process can share.

    uvicorn uses SO_REUSEADDR, which on Windows lets several processes bind
    the same port silently. SO_EXCLUSIVEADDRUSE prevents that. Raises OSError
    when the port is taken.
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.set_inheritable(True)
    except OSError:
        sock.close()
        raise
    return sock


def _probe_knowledge_ui(host: str, port: int) -> dict | None:
    """Return the /healthz payload of an existing knowledge backend, else None."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data if isinstance(data, dict) and data.get("status") == "ok" else None
    except Exception:
        return None


def _same_path(a, b) -> bool:
    if not a or not b:
        return False
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def start_ui_backend(config, embedder=None) -> bool:
    """Start the backend if enabled. Never raises; returns True when the UI is available.

    ``embedder`` is the MCP server's already-loaded embedder; it is reused so the
    model is not loaded twice. Registry and pipeline stay private to the backend.
    """
    ui = config.settings.ui_server
    if not ui.enabled:
        logger.info("UI backend disabled")
        return False
    if getattr(ui, "shared_http", False):
        return _prepare_shared_app(config, embedder)
    logger.info("preparing UI backend")
    with _LOCK:
        if _STATE.get("server") is not None:
            logger.info("UI backend already started")
            return True
        sock = None
        try:
            import uvicorn

            host, port = ui.host, int(ui.port)
            try:
                sock = _bind_exclusive(host, port)
            except OSError as exc:
                info = _probe_knowledge_ui(host, port)
                if info is None:
                    logger.error(
                        "UI port %s:%s is in use by another process (%s); UI not started",
                        host, port, exc,
                    )
                    return False
                my_cfg = config.settings.config_file_path
                my_db = config.settings.db_path
                if _same_path(info.get("config_path"), my_cfg) and _same_path(info.get("db_path"), my_db):
                    logger.info(
                        "UI already running at http://%s:%s/ui/ (reusing it, pid %s, configuration file %s)",
                        host, port, info.get("pid"), my_cfg,
                    )
                    return True
                logger.error(
                    "UI port %s:%s is used by a knowledge UI from a DIFFERENT installation/config "
                    "(pid %s, config=%s, db=%s); this server uses config=%s, db=%s. UI not started.",
                    host, port, info.get("pid"), info.get("config_path"), info.get("db_path"),
                    my_cfg, my_db,
                )
                return False

            from nxp.mcp.knowledge.api_server.app import create_app
            from nxp.mcp.knowledge.api_server.config import ApiServerSettings

            api_settings = ApiServerSettings(
                host=host,
                port=port,
                cors_allow_origins=list(ui.cors_origins or []),
                knowledge_config_path=config.settings.config_file_path,
            )
            app = create_app(api_settings, knowledge_config=config, embedder=embedder)
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host=host,
                    port=port,
                    log_config=None,  # keep stdout clean (stdio MCP transport)
                )
            )
            # Signal handlers can only be installed in the main thread.
            server.install_signal_handlers = lambda: None
            bound = sock
            thread = threading.Thread(
                target=lambda: server.run(sockets=[bound]),
                name="knowledge-ui-backend",
                daemon=True,
            )
            thread.start()
        except Exception:
            logger.exception("Failed to start UI backend")
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
            return False
        _STATE.update(server=server, thread=thread)
        atexit.register(stop_ui_backend)
        logger.info(
            "UI backend started on http://%s:%s/ui/, config file: %s",
            host, port, config.settings.config_file_path,
        )
        return True


def _prepare_shared_app(config, embedder=None) -> bool:
    """HTTP mode: build the FastAPI app without binding any port.

    The app is later attached to the MCP HTTP server by
    :func:`register_http_routes`, so the UI shares the MCP host and port.
    ``ui_server.host`` / ``ui_server.port`` are ignored.
    """
    ui = config.settings.ui_server
    with _LOCK:
        if _STATE.get("shared_app") is not None:
            return True
        try:
            from nxp.mcp.knowledge.api_server.app import create_app
            from nxp.mcp.knowledge.api_server.config import ApiServerSettings

            api_settings = ApiServerSettings(
                host=ui.host,
                port=int(ui.port),
                cors_allow_origins=list(ui.cors_origins or []),
                knowledge_config_path=config.settings.config_file_path,
            )
            _STATE["shared_app"] = create_app(
                api_settings, knowledge_config=config, embedder=embedder
            )
        except Exception:
            logger.exception("Failed to build shared UI app")
            return False
    logger.info(
        "UI will be served on the MCP HTTP host/port at /ui/ "
        "(ui_server host/port are ignored in HTTP mode)"
    )
    return True


def register_http_routes(server) -> bool:
    """Attach the UI and API routes to the MCP HTTP server (HTTP mode only).

    Registers custom routes on *server* (the root FastMCP instance that is run
    with the streamable-http transport) that forward to the knowledge FastAPI
    app: ``/ui``, ``/api/...`` and ``/healthz``. Returns False when there is
    nothing to register.
    """
    app = _STATE.get("shared_app")
    if app is None:
        return False

    from starlette.requests import Request
    from starlette.responses import Response

    class _Forward(Response):
        """Response that hands the whole ASGI exchange to the FastAPI app."""

        def __init__(self, asgi_app) -> None:
            self._asgi_app = asgi_app

        async def __call__(self, scope, receive, send) -> None:
            await self._asgi_app(scope, receive, send)

    async def _forward(request: Request) -> Response:
        return _Forward(app)

    all_methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    server.custom_route("/healthz", methods=["GET"])(_forward)
    server.custom_route("/api/{path:path}", methods=all_methods)(_forward)
    server.custom_route("/ui", methods=["GET", "HEAD"])(_forward)
    server.custom_route("/ui/{path:path}", methods=["GET", "HEAD"])(_forward)
    logger.info("Registered UI routes (/ui, /api, /healthz) on the MCP HTTP server")
    return True


def stop_ui_backend() -> None:
    """Ask the backend to exit and wait briefly for it."""
    with _LOCK:
        server = _STATE.pop("server", None)
        thread = _STATE.pop("thread", None)
    if server is None:
        return
    server.should_exit = True
    if thread is not None:
        thread.join(timeout=5)
    logger.info("UI backend stopped")
