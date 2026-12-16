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

"""FastAPI application factory for the knowledge-base HTTP/RPC layer.

This wires together:

* The existing LanceDB business logic (``KnowledgeStoreRegistry`` +
  ``IngestionPipeline``), built exactly the way
  ``nxp.mcp.knowledge.server.factory.create_mcp_server`` builds it, so the
  FastMCP tools and this HTTP layer share the same embedder/registry/pipeline
  behavior.
* The transport-independent operation runtime (``OperationRegistry``,
  ``InMemoryOperationStore``, ``OperationRunner``).
* The HTTP routers and a configurable CORS policy.

Nothing here duplicates LanceDB access - see ``operations/builtin.py``.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from nxp.mcp.knowledge.config import KnowledgeMcpServerConfig, load_standalone_config
from nxp.mcp.knowledge.db import KnowledgeStoreRegistry
from nxp.mcp.knowledge.embeddings import create_embedder
from nxp.mcp.knowledge.ingestion import IngestionPipeline

from .config import ApiServerSettings
from .operations.builtin import register_builtin_operations
from .operations.registry import OperationRegistry
from .operations.runner import OperationRunner
from .operations.store import InMemoryOperationStore, OperationStore
from .routers import build_operations_router
from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME

logger = logging.getLogger(f"{MCP_SERVER_NAME}.api")


def _build_knowledge_components(knowledge_config: KnowledgeMcpServerConfig, embedder=None):
    """Build the registry/pipeline exactly as the MCP server does.

    Only the embedder may be shared with the MCP server (it is stateless apart
    from the loaded model). The registry and pipeline are always private to the
    UI backend, so UI-side changes never touch the running MCP's state.
    """
    if embedder is None:
        embedder = create_embedder(knowledge_config.settings.embedder)
    corpus_names_and_groups = [(c.name, c.group) for c in knowledge_config.settings.corpora]
    registry = KnowledgeStoreRegistry(
        db_path=knowledge_config.settings.db_path,
        embedder=embedder,
        corpora=corpus_names_and_groups,
    )
    pipeline = IngestionPipeline(
        registry=registry,
        chunk_size=knowledge_config.settings.chunk_size,
        chunk_overlap=knowledge_config.settings.chunk_overlap,
    )
    return registry, pipeline


def _resolve_ui_dir() -> Path | None:
    """Locate the built UI. Order: env KNOWLEDGE_UI_DIR (``off`` disables),
    the copy bundled in the wheel (``nxp/mcp/knowledge/ui_dist``), then
    ``<repo>/knowledge_ui/dist`` for source checkouts."""
    env = os.environ.get("KNOWLEDGE_UI_DIR", "").strip()
    if env.lower() in ("off", "none", "0"):
        return None
    candidates: list[Path] = [Path(env)] if env else []
    # This file is nxp/mcp/knowledge/api_server/app.py (src/api_server in the
    # repo); the UI is staged at nxp/mcp/knowledge/ui_dist (src/ui_dist).
    candidates.append(Path(__file__).resolve().parent.parent / "ui_dist")
    for parent in Path(__file__).resolve().parents:
        candidates.append(parent / "knowledge_ui" / "dist")
    for c in candidates:
        if (c / "index.html").is_file():
            return c
    return None


def create_app(
    api_settings: ApiServerSettings | None = None,
    *,
    knowledge_config: KnowledgeMcpServerConfig | None = None,
    operation_store: OperationStore | None = None,
    embedder=None,
) -> FastAPI:
    """Build and return a fully configured :class:`FastAPI` application.

    Args:
        api_settings:     HTTP transport settings (host/port are only used by
                           ``main.py``; CORS is applied here). Defaults to
                           :meth:`ApiServerSettings.from_env`.
        knowledge_config:  Pre-built knowledge server config. When ``None``,
                           loaded via
                           :func:`nxp.mcp.knowledge.config.load_standalone_config`
                           using ``api_settings.knowledge_config_path``.
        operation_store:   Pluggable :class:`OperationStore`. Defaults to a
                           fresh :class:`InMemoryOperationStore` - see that
                           class's docstring for the limitations of this
                           default (no persistence, no multi-worker sharing).
        embedder:          Optional already-loaded embedder to reuse (e.g. the
                           MCP server's). When ``None`` a new one is created.
    """
    api_settings = api_settings or ApiServerSettings.from_env()
    knowledge_config = knowledge_config or load_standalone_config(
        api_settings.knowledge_config_path
    )

    knowledge_registry, pipeline = _build_knowledge_components(knowledge_config, embedder)

    store = operation_store or InMemoryOperationStore()
    op_registry = OperationRegistry()
    register_builtin_operations(
        op_registry,
        knowledge_registry,
        pipeline,
        mutable=knowledge_config.settings.mutable,
        settings=knowledge_config.settings,
        config_path=(
            os.path.abspath(api_settings.knowledge_config_path)
            if api_settings.knowledge_config_path
            else None
        ),
    )
    runner = OperationRunner(store)

    app = FastAPI(
        title="NXP Knowledge Base API",
        description=(
            "Local HTTP/RPC layer over the mcp_knowledge LanceDB operations. "
            "Supports synchronous and asynchronous (poll-based) execution of "
            "shared operations."
        ),
        version="1.0.0",
    )

    # CORS is opt-in: an empty allow-list (the default) means no browser
    # origin is granted access. Never falls back to "*" implicitly.
    if api_settings.cors_allow_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=api_settings.cors_allow_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        logger.info("CORS enabled for origins: %s", api_settings.cors_allow_origins)
    else:
        logger.info("CORS disabled (no KNOWLEDGE_API_CORS_ORIGINS configured)")

    app.include_router(build_operations_router(op_registry, store, runner))

    # Expose internals for tests / introspection without encouraging scattered
    # global access - everything still goes through the same objects.
    app.state.operation_registry = op_registry
    app.state.operation_store = store
    app.state.knowledge_registry = knowledge_registry
    app.state.ingestion_pipeline = pipeline

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict:
        return {
            "status": "ok",
            "config_path": (
                os.path.abspath(api_settings.knowledge_config_path)
                if api_settings.knowledge_config_path
                else None
            ),
            "db_path": (
                os.path.abspath(str(knowledge_config.settings.db_path))
                if knowledge_config.settings.db_path
                else None
            ),
            "pid": os.getpid(),
        }

    # Serve the built UI from the same origin as the API (no CORS needed).
    # Mounted last so API routes take precedence.
    ui_dir = _resolve_ui_dir()
    if ui_dir is not None:
        app.mount("/ui", StaticFiles(directory=str(ui_dir), html=True), name="ui")
        logger.info(
            "Serving UI index.html from %s at /ui/", (ui_dir / "index.html").resolve()
        )
    else:
        logger.info(
            "UI not served (no index.html in KNOWLEDGE_UI_DIR, bundled ui_dist, "
            "or knowledge_ui/dist)"
        )

    return app
