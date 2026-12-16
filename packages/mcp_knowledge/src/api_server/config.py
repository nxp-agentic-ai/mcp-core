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

"""API-server-specific settings: host/port/CORS.

Deliberately separate from ``nxp.mcp.knowledge.config`` (which configures
the LanceDB/embedder/corpora side); this module only configures the HTTP
transport layer added on top.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(slots=True)
class ApiServerSettings:
    """HTTP transport settings for the FastAPI layer.

    Attributes:
        host:            Bind address for uvicorn.
        port:            Bind port for uvicorn.
        cors_allow_origins: Explicit allow-list of origins permitted to call
                            this API from a browser (e.g.
                            ``["http://localhost:5173"]``). Empty by default
                            - CORS is opt-in, never "allow everything".
        knowledge_config_path: Optional path to a knowledge server YAML
                            config (same format consumed by
                            ``nxp.mcp.knowledge.config.load_standalone_config``).
                            ``None`` uses the embedded defaults.
    """

    host: str = "127.0.0.1"
    port: int = 8000
    cors_allow_origins: list[str] = field(default_factory=list)
    knowledge_config_path: str | None = None

    @classmethod
    def from_env(cls) -> "ApiServerSettings":
        """Build settings from environment variables, with safe defaults.

        Environment variables:
            KNOWLEDGE_API_HOST:            default ``127.0.0.1``.
            KNOWLEDGE_API_PORT:            default ``8000``.
            KNOWLEDGE_API_CORS_ORIGINS:    comma-separated list of allowed
                                            origins. Empty/unset disables CORS
                                            (no ``Access-Control-Allow-Origin``
                                            header is ever set to ``*``).
            KNOWLEDGE_CONFIG_PATH:         optional path to a knowledge YAML config.
        """
        raw_origins = os.environ.get("KNOWLEDGE_API_CORS_ORIGINS", "")
        origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
        return cls(
            host=os.environ.get("KNOWLEDGE_API_HOST", "127.0.0.1"),
            port=int(os.environ.get("KNOWLEDGE_API_PORT", "8000")),
            cors_allow_origins=origins,
            knowledge_config_path=os.environ.get("KNOWLEDGE_CONFIG_PATH") or None,
        )
