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

"""Local FastAPI-based HTTP/RPC layer over the mcp_knowledge LanceDB operations.

This package is a thin transport layer: it does not reimplement any vector
search or ingestion logic. All business logic continues to live in
``nxp.mcp.knowledge.db`` and ``nxp.mcp.knowledge.ingestion`` (and is shared
with the FastMCP tools in ``nxp.mcp.knowledge.tools``). See
``api_server.operations.builtin`` for the thin adapters that expose the
existing ``KnowledgeStoreRegistry`` / ``IngestionPipeline`` as HTTP
operations, and ``api_server/README.md`` for usage, curl/JS examples, and
startup instructions.
"""

from .app import create_app

__all__ = ["create_app"]
