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

"""Adapters exposing the existing LanceDB business logic as HTTP operations.

Every function here is a thin wrapper: all actual work (embedding, LanceDB
upsert/search/delete, parsing, chunking, change detection) is delegated to
the already-existing :class:`~nxp.mcp.knowledge.db.registry.KnowledgeStoreRegistry`
and :class:`~nxp.mcp.knowledge.ingestion.pipeline.IngestionPipeline` - the
exact same objects used by the FastMCP tools in
``nxp.mcp.knowledge.tools``. Nothing here reimplements LanceDB access.

``kb_ingest_with_progress`` is the "existing operation adapted to report
progress" requested for this layer: it mirrors
:meth:`IngestionPipeline.ingest_path` file-by-file instead of delegating to
it in one call, purely so it can call ``ctx.set_status`` / ``ctx.set_progress``
between files (e.g. "Processing document 25 of 100"). The per-file logic
itself (hashing, parsing, chunking, upsert) is still delegated to
``IngestionPipeline`` / ``KnowledgeStore`` - this function does not
reimplement it.

``kb_get_config``, ``kb_corpus_schema``, ``kb_list_chunks``, ``kb_get_chunk``,
``kb_update_chunk``, ``kb_delete_chunk``, ``kb_rebuild_ann_index``, and
``kb_drop_ann_index`` support the ``knowledge_ui`` React app (configuration
dashboard, per-corpus schema view, filterable chunk browser, single-chunk
edit/delete, and corpus-level index maintenance from the Settings tab).
They are likewise thin wrappers over :class:`KnowledgeStoreRegistry` /
:class:`KnowledgeStore` - see ``nxp.mcp.knowledge.db.store.KnowledgeStore``
for the actual LanceDB calls (``list_chunks``, ``get_chunk``,
``update_chunk_text``, ``delete_chunk``, ``schema_info``,
``ensure_ann_index``, ``drop_ann_index``).
"""
from __future__ import annotations

from pathlib import Path

from nxp.mcp.knowledge.db.registry import KnowledgeStoreRegistry, UnknownCorpusError, UnknownGroupError
from nxp.mcp.knowledge.ingestion.pipeline import IngestionPipeline

from .context import OperationCancelledError, OperationContext
from .registry import OperationRegistry


def register_builtin_operations(
    registry: OperationRegistry,
    knowledge_registry: KnowledgeStoreRegistry,
    pipeline: IngestionPipeline,
    *,
    mutable: bool = False,
    settings=None,
    config_path: str | None = None,
) -> None:
    """Register the built-in knowledge-base operations on *registry*.

    Args:
        registry:           Shared :class:`OperationRegistry` used by both
                             the sync and async HTTP routes.
        knowledge_registry: Existing per-corpus LanceDB store registry.
        pipeline:            Existing ingestion pipeline (parsing/chunking/upsert).
        mutable:             Mirrors ``KnowledgeSettings.mutable``. When
                             False (the default, read-only knowledge base),
                             ``kb_update_chunk`` / ``kb_delete_chunk`` refuse
                             to run (same policy as the FastMCP ingest/remove
                             tools, which are only registered when mutable).
    """

    def kb_search(query: str, top_k: int = 5, corpus: str | None = None, ctx: OperationContext | None = None) -> list[dict]:
        """Semantic search over one or all configured corpora.

        Thin wrapper over :meth:`KnowledgeStore.search` /
        :meth:`KnowledgeStoreRegistry.get_by_group` - identical business
        logic to the ``kb_search`` FastMCP tool.
        """
        if ctx:
            ctx.set_status("Opening LanceDB table")
        try:
            if corpus is not None:
                stores = [(s.collection, s) for s in knowledge_registry.get_by_group(corpus)]
            elif knowledge_registry.default() is not None:
                name = knowledge_registry.default()
                stores = [(name, knowledge_registry.get(name))]
            else:
                stores = knowledge_registry.items()
        except (UnknownGroupError, UnknownCorpusError) as exc:
            raise ValueError(str(exc)) from exc

        if ctx:
            ctx.set_status("Generating embeddings")
        query_vector = knowledge_registry.embedder.embed([query])[0]

        merged: list[dict] = []
        for idx, (name, store) in enumerate(stores):
            if ctx and ctx.is_cancelled():
                raise OperationCancelledError()
            if ctx:
                ctx.update(
                    status=f"Searching corpus {idx + 1} of {len(stores)} ({name})",
                    progress=idx / max(len(stores), 1),
                )
            hits = store.search_by_vector(query_vector, top_k=top_k)
            merged.extend(
                {
                    "table": name,
                    "source": r.source,
                    "chunk_index": r.chunk_index,
                    "text": r.text,
                    "score": r.score,
                }
                for r in hits
            )

        merged.sort(key=lambda d: d["score"], reverse=True)
        if ctx:
            ctx.set_progress(1.0)
        return merged[:top_k]

    def kb_ingest(path: str, corpus: str | None = None) -> dict:
        """Ingest a file or directory into a corpus.

        Delegates entirely to :meth:`IngestionPipeline.ingest_path` - no
        progress reporting (see ``kb_ingest_with_progress`` for that).
        """
        try:
            stats = pipeline.ingest_path(path, corpus=corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        resolved = corpus if corpus is not None else pipeline.registry.default()
        stats["corpus"] = resolved
        return stats

    def kb_pick_path(kind: str = "file") -> dict:
        """Open a native file/folder chooser on the machine running the server.

        The API server is expected to run locally next to the UI, so a
        native dialog (tkinter, run in a subprocess to stay thread-safe)
        is the only way to obtain a real absolute path usable by
        :meth:`IngestionPipeline.ingest_path`. Returns ``{"path": None}``
        when the dialog is cancelled.
        """
        import subprocess
        import sys

        if kind not in ("file", "folder"):
            raise ValueError("kind must be 'file' or 'folder'")
        fn = "askopenfilename" if kind == "file" else "askdirectory"
        script = (
            "import tkinter as tk\n"
            "from tkinter import filedialog\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            f"p = filedialog.{fn}(parent=r)\n"
            "print(p or '')\n"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Path selection timed out") from exc
        if proc.returncode != 0:
            raise ValueError(f"Could not open file dialog: {proc.stderr.strip()}")
        lines = proc.stdout.strip().splitlines()
        selected = lines[-1].strip() if lines else ""
        return {"path": selected or None}

    def kb_ingest_with_progress(
        path: str, corpus: str | None = None, ctx: OperationContext | None = None
    ) -> dict:
        """Ingest a file or directory, reporting per-file progress.

        This is the "existing operation adapted to report progress"
        example: it walks the same file list
        :meth:`IngestionPipeline.ingest_path` would, but processes one file
        at a time through the already-existing
        :meth:`IngestionPipeline._ingest_file` helper so that
        ``ctx.set_status`` / ``ctx.set_progress`` can be called between
        files. All per-file work (hashing, parsing, chunking, LanceDB
        upsert) is still done by :class:`IngestionPipeline` /
        :class:`~nxp.mcp.knowledge.db.store.KnowledgeStore` - nothing is
        duplicated here.
        """
        if ctx:
            ctx.set_status("Opening LanceDB table")
        try:
            store = pipeline.registry.resolve(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc

        target = Path(path)
        if not target.exists():
            raise FileNotFoundError(f"Path does not exist: {path}")
        files = sorted(
            [target] if target.is_file() else [f for f in target.rglob("*") if f.is_file()]
        )

        ingested = skipped = errors = 0
        total = len(files) or 1
        for idx, file_path in enumerate(files):
            if ctx and ctx.is_cancelled():
                raise OperationCancelledError()
            if ctx:
                ctx.update(
                    status=f"Processing document {idx + 1} of {len(files)}",
                    progress=idx / total,
                )
            result = pipeline._ingest_file(file_path, store)
            if result == "ingested":
                ingested += 1
            elif result == "skipped":
                skipped += 1
            else:
                errors += 1

        if ctx:
            ctx.update(status="Ingestion complete", progress=1.0)
        return {
            "ingested": ingested,
            "skipped": skipped,
            "errors": errors,
            "corpus": store.collection,
        }

    def kb_remove(source: str, corpus: str | None = None) -> dict:
        """Remove all indexed chunks for *source* from a corpus."""
        try:
            pipeline.remove(source, corpus=corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        resolved = corpus if corpus is not None else pipeline.registry.default()
        return {"removed": source, "corpus": resolved}

    def kb_list_corpora() -> list[dict]:
        """List configured knowledge-base groups and their member corpora."""
        grouped = knowledge_registry.tables_by_group()
        return [
            {"group": group, "tables": grouped[group]}
            for group in knowledge_registry.groups()
        ]

    # ------------------------------------------------------------------
    # knowledge_ui support operations: configuration overview, per-corpus
    # schema, and single-chunk browsing/editing. All delegate entirely to
    # KnowledgeStoreRegistry / KnowledgeStore - no new LanceDB logic here.
    # ------------------------------------------------------------------

    def _fresh_settings():
        """Re-read the configuration file so edits show up without a restart.

        Falls back to the settings loaded at startup when the file cannot be
        parsed (e.g. gateway-style config or a half-edited file).
        """
        if config_path:
            try:
                from nxp.mcp.knowledge.config.loader import load_standalone_config

                return load_standalone_config(config_path).settings
            except Exception:  # noqa: BLE001
                pass
        return settings

    def _is_mutable() -> bool:
        """Effective read/write mode: the saved config value, else the startup value."""
        fresh = _fresh_settings()
        return bool(fresh.mutable) if fresh is not None else bool(mutable)

    def kb_list_instances() -> dict:
        """List MCP server instances (running / stale) sharing this configuration.

        Reads the instance files written by every server process (see
        ``nxp.mcp.knowledge.server.instances``). An instance whose loaded
        configuration hash differs from the file on disk needs a restart.
        """
        from nxp.mcp.knowledge.server.instances import instances_dir, list_instances

        cfg_path = config_path or (getattr(settings, "config_file_path", "") or None)
        db_path = getattr(settings, "db_path", None) or knowledge_registry.db_path
        return list_instances(instances_dir(cfg_path, db_path), cfg_path)

    def kb_show_instances() -> dict:
        """Open a native Tk file dialog on the instances folder (``*.json`` files).

        Same approach as ``kb_config_show_backups`` (tkinter in a subprocess).
        The user can select the leftover files of dead instances and delete
        them from the dialog's context menu. On Windows the OS refuses to
        delete the file of a running instance because it is held open.
        """
        import os
        import subprocess
        import sys

        from nxp.mcp.knowledge.server.instances import instances_dir, list_instances

        cfg_path = config_path or (getattr(settings, "config_file_path", "") or None)
        db_path = getattr(settings, "db_path", None) or knowledge_registry.db_path
        folder = instances_dir(cfg_path, db_path)
        if not folder or not os.path.isdir(folder):
            raise ValueError("No instances folder exists yet")
        script = (
            "import sys, tkinter as tk\n"
            "from tkinter import filedialog\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "filedialog.askopenfilenames(parent=r, initialdir=sys.argv[1], title=sys.argv[2],\n"
            "    filetypes=[('MCP instance files', '*.json')])\n"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script, folder, "MCP server instance files"],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Instances dialog timed out") from exc
        if proc.returncode != 0:
            raise ValueError(f"Could not open file dialog: {proc.stderr.strip()}")
        return {"directory": folder, "count": len(list_instances(folder, cfg_path)["instances"])}

    def kb_get_config() -> dict:
        """Return a UI-friendly snapshot of the knowledge-base configuration file."""
        settings_now = _fresh_settings()
        grouped = knowledge_registry.tables_by_group()
        corpora = []
        for name in knowledge_registry.names():
            store = knowledge_registry.get(name)
            stats = store.stats()
            fresh_corpus = next(
                (c for c in (settings_now.corpora if settings_now is not None else []) if c.name == name),
                None,
            )
            corpora.append(
                {
                    "name": name,
                    "group": (fresh_corpus.group if fresh_corpus and fresh_corpus.group else None) or store.group,
                    "row_count": stats["total_chunks"],
                    "ann_index": stats["ann_index"],
                    "dirs": list(fresh_corpus.dirs) if fresh_corpus else [],
                }
            )
        result = {
            "db_path": settings_now.db_path if settings_now is not None else knowledge_registry.db_path,
            "mutable_saved": settings_now.mutable if settings_now is not None else mutable,
            "embedding_dimension": knowledge_registry.embedder.dimension,
            "groups": grouped,
            "corpora": corpora,
            "corpus_count": len(corpora),
            "mutable": _is_mutable(),
            "config_file_path": config_path,
        }
        if settings_now is not None:
            emb, rr, srch, ann = settings_now.embedder, settings_now.reranker, settings_now.search, settings_now.ann
            result.update(
                {
                    "chunk_size": settings_now.chunk_size,
                    "chunk_overlap": settings_now.chunk_overlap,
                    "embedding_provider": emb.provider,
                    "embedding_model": emb.model,
                    "embedding_device": emb.device,
                    "embedding_cache": emb.cache,
                    "embedding_offline": emb.offline,
                    "search_max_workers": srch.max_workers,
                    "reranker_enabled": rr.enabled,
                    "reranker_provider": rr.provider,
                    "reranker_model": rr.model,
                    "reranker_device": rr.device,
                    "reranker_cache": rr.cache,
                    "reranker_offline": rr.offline,
                    "reranker_max_length": rr.max_length,
                    "reranker_candidates_multiplier": rr.candidates_multiplier,
                    "reranker_candidates_max": rr.candidates_max,
                    "reranker_rerank_budget": rr.rerank_budget,
                    "ann_enabled": ann.enabled,
                    "ann_min_rows_for_index": ann.min_rows_for_index,
                    "ann_num_partitions": ann.num_partitions,
                    "ann_num_sub_vectors": ann.num_sub_vectors,
                    "ann_nprobes": ann.nprobes,
                    "ann_rebuild_on_startup": ann.rebuild_on_startup,
                    "ui_server_enabled": settings_now.ui_server.enabled,
                    "ui_server_host": settings_now.ui_server.host,
                    "ui_server_port": settings_now.ui_server.port,
                }
            )
        return result

    def kb_list_tables() -> dict:
        """List DB tables split into configured ("defined") and undefined ones."""
        defined = []
        for name in knowledge_registry.names():
            store = knowledge_registry.get(name)
            defined.append(
                {
                    "name": name,
                    "group": store.group,
                    "row_count": store.stats()["total_chunks"],
                    "ann_index": store.ann_index_info(),
                }
            )
        undefined = [
            knowledge_registry.table_info(n) for n in knowledge_registry.undefined_table_names()
        ]
        return {"defined": defined, "undefined": undefined, "mutable": _is_mutable()}

    def kb_create_corpus(source_corpus: str, name: str) -> dict:
        """Create a new (empty) table using the schema of an existing table."""
        if not _is_mutable():
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        return knowledge_registry.create_table_like(source_corpus, (name or "").strip())

    def kb_delete_corpus(corpus: str) -> dict:
        """Permanently delete a table that is not defined in the configuration."""
        if not _is_mutable():
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        return knowledge_registry.drop_table((corpus or "").strip())

    def _require_config_path(allow_readonly: bool = True) -> str:
        # Configuration editing is independent of settings.mutable, which only
        # governs ingest/remove (content changes).
        del allow_readonly
        if not config_path:
            raise ValueError("No configuration file is associated with this server")
        return config_path

    def kb_config_add_corpus(
        corpus: str, group: str | None = None, dirs: list[str] | None = None
    ) -> dict:
        """Add an existing (undefined) table to settings.corpora of the YAML config."""
        from ..config_writer import ConfigWriteError, add_corpus

        path = _require_config_path()
        if corpus in knowledge_registry.names():
            raise ValueError(f"Corpus {corpus!r} is already in the configuration")
        if corpus not in knowledge_registry.db_table_names():
            raise ValueError(f"Unknown table {corpus!r}")
        group = (group or "").strip() or None
        try:
            add_corpus(path, corpus, group, [d.strip() for d in (dirs or []) if d and d.strip()])
        except ConfigWriteError as exc:
            raise ValueError(str(exc)) from exc
        knowledge_registry.add_configured(corpus, group)
        return {"corpus": corpus, "group": group or corpus, "config_file_path": path}

    # field -> (yaml key path under settings, type, is_path)
    _EDITABLE = {
        "db_path": (("db_path",), "str", True),
        "mutable_saved": (("mutable",), "bool", False),
        "chunk_size": (("chunk_size",), "int", False),
        "chunk_overlap": (("chunk_overlap",), "int", False),
        "embedding_provider": (("embedder", "provider"), "str", False),
        "embedding_model": (("embedder", "model"), "str", True),
        "embedding_dimension": (("embedder", "dimension"), "int", False),
        "embedding_device": (("embedder", "device"), "str", False),
        "embedding_cache": (("embedder", "cache"), "str", True),
        "embedding_offline": (("embedder", "offline"), "bool", False),
        "search_max_workers": (("search", "max_workers"), "int?", False),
        "reranker_enabled": (("reranker", "enabled"), "bool", False),
        "reranker_provider": (("reranker", "provider"), "str", False),
        "reranker_model": (("reranker", "model"), "str", True),
        "reranker_device": (("reranker", "device"), "str", False),
        "reranker_cache": (("reranker", "cache"), "str", True),
        "reranker_offline": (("reranker", "offline"), "bool", False),
        "reranker_max_length": (("reranker", "max_length"), "int", False),
        "reranker_candidates_multiplier": (("reranker", "candidates_multiplier"), "int", False),
        "reranker_candidates_max": (("reranker", "candidates_max"), "int", False),
        "reranker_rerank_budget": (("reranker", "rerank_budget"), "int", False),
        "ann_enabled": (("ann", "enabled"), "bool", False),
        "ann_min_rows_for_index": (("ann", "min_rows_for_index"), "int", False),
        "ann_num_partitions": (("ann", "num_partitions"), "int?", False),
        "ann_num_sub_vectors": (("ann", "num_sub_vectors"), "int?", False),
        "ann_nprobes": (("ann", "nprobes"), "int", False),
        "ann_rebuild_on_startup": (("ann", "rebuild_on_startup"), "bool", False),
        "ui_server_enabled": (("ui_server", "enabled"), "bool", False),
        "ui_server_host": (("ui_server", "host"), "str", False),
        "ui_server_port": (("ui_server", "port"), "int", False),
    }

    def _coerce(field: str, kind: str, value):
        if kind == "int?" and (value is None or str(value).strip() == ""):
            return None
        if kind in ("int", "int?"):
            if isinstance(value, bool):
                raise ValueError(f"{field}: expected an integer")
            try:
                return int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{field}: expected an integer") from exc
        if kind == "bool":
            if isinstance(value, bool):
                return value
            if str(value).lower() in ("true", "false"):
                return str(value).lower() == "true"
            raise ValueError(f"{field}: expected true/false")
        s = "" if value is None else str(value).strip()
        if not s:
            raise ValueError(f"{field}: must not be empty")
        return s

    def kb_config_update_settings(values: dict) -> dict:
        """Persist edited settings to the YAML config (restart required to apply).

        Path-like values inside the config folder are stored relative to it.
        """
        from ..config_writer import ConfigWriteError, to_config_path, update_setting

        # A read-only server may still flip the mode flag itself (applies after restart).
        path = _require_config_path(allow_readonly=set(values) == {"mutable_saved"})
        unknown = [k for k in values if k not in _EDITABLE]
        if unknown:
            raise ValueError(f"Unknown or non-editable setting(s): {', '.join(unknown)}")
        prepared = []
        for field, raw in values.items():
            keys, kind, is_path = _EDITABLE[field]
            val = _coerce(field, kind, raw)
            if is_path and val:
                val = to_config_path(path, val)
            prepared.append((field, keys, val))
        saved = {}
        try:
            for field, keys, val in prepared:
                update_setting(path, keys, val)
                saved[field] = val
        except ConfigWriteError as exc:
            raise ValueError(f"{exc} (saved before failure: {', '.join(saved) or 'nothing'})") from exc
        return {"saved": saved, "config_file_path": path, "restart_required": True}

    def kb_config_update_corpus(corpus: str, group: str | None = None, dirs: list[str] | None = None) -> dict:
        """Edit group and dirs of a corpus in the YAML config (restart required)."""
        from ..config_writer import ConfigWriteError, update_corpus

        path = _require_config_path()
        if corpus not in knowledge_registry.names():
            raise ValueError(f"Corpus {corpus!r} is not in the configuration")
        try:
            update_corpus(path, corpus, group, list(dirs or []))
        except ConfigWriteError as exc:
            raise ValueError(str(exc)) from exc
        return {"corpus": corpus, "config_file_path": path, "restart_required": True}

    def kb_config_remove_corpus(corpus: str) -> dict:
        """Remove a corpus from settings.corpora of the YAML config (table is kept)."""
        from ..config_writer import ConfigWriteError, remove_corpus

        path = _require_config_path()
        if corpus not in knowledge_registry.names():
            raise ValueError(f"Corpus {corpus!r} is not in the configuration")
        try:
            remove_corpus(path, corpus)
        except ConfigWriteError as exc:
            raise ValueError(str(exc)) from exc
        knowledge_registry.remove_configured(corpus)
        return {"corpus": corpus, "config_file_path": path}

    def kb_config_list_backups() -> dict:
        """List the backup files of the current YAML config."""
        from ..config_writer import list_backups

        path = _require_config_path()
        files = list_backups(path)
        return {"config_file_path": path, "count": len(files), "files": files}

    def kb_config_show_backups() -> dict:
        """Open a native Tk file dialog on the config folder, listing the backup files.

        Same approach as ``kb_pick_path`` (tkinter in a subprocess). The dialog
        starts in the config folder and shows only ``*.bak`` files; the user can
        select all (Ctrl+A) and delete them from the dialog's context menu.
        """
        import os
        import subprocess
        import sys

        from ..config_writer import list_backups

        path = _require_config_path()
        folder = os.path.dirname(os.path.abspath(path))
        script = (
            "import sys, tkinter as tk\n"
            "from tkinter import filedialog\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "filedialog.askopenfilenames(parent=r, initialdir=sys.argv[1], title=sys.argv[2],\n"
            "    filetypes=[('Configuration backups', '*.bak')])\n"
        )
        title = f"Backups of {os.path.basename(path)}"
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script, folder, title],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Backup dialog timed out") from exc
        if proc.returncode != 0:
            raise ValueError(f"Could not open file dialog: {proc.stderr.strip()}")
        return {"config_file_path": path, "count": len(list_backups(path))}

    def kb_corpus_schema(corpus: str) -> dict:
        """Return the column schema + row count for one corpus (LanceDB table)."""
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        return store.schema_info()

    def kb_list_chunks(
        corpus: str,
        filter_text: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> dict:
        """Return a page of chunks for *corpus*, optionally filtered by text/source."""
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        return store.list_chunks(filter_text=filter_text, offset=offset, limit=limit)

    def kb_list_sources(
        corpus: str,
        filter_text: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> dict:
        """Return a page of distinct sources (with chunk counts) of *corpus*."""
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        return store.list_sources_page(filter_text=filter_text, offset=offset, limit=limit)

    def kb_get_chunk(corpus: str, chunk_id: str) -> dict:
        """Return a single chunk's full record (without the raw vector)."""
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            raise ValueError(f"Unknown chunk id {chunk_id!r} in corpus {corpus!r}")
        return chunk

    def kb_update_chunk(corpus: str, chunk_id: str, text: str) -> dict:
        """Edit a chunk's text in place (re-embedding it) and persist to LanceDB."""
        if not _is_mutable():
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        try:
            return store.update_chunk_text(chunk_id, text, chunk_fn=pipeline.chunk)
        except (KeyError, ValueError) as exc:
            raise ValueError(str(exc)) from exc

    def kb_delete_chunk(corpus: str, chunk_id: str) -> dict:
        """Delete a single chunk by id from a corpus."""
        if not _is_mutable():
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        deleted = store.delete_chunk(chunk_id)
        if not deleted:
            raise ValueError(f"Unknown chunk id {chunk_id!r} in corpus {corpus!r}")
        return {"deleted": chunk_id, "corpus": corpus}

    def kb_delete_source(corpus: str, source: str) -> dict:
        """Delete all chunks of *source* from a corpus (KnowledgeStore.delete)."""
        if not _is_mutable():
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        store.delete(source)
        return {"deleted_source": source, "corpus": corpus}

    def kb_rebuild_ann_index(corpus: str) -> dict:
        """Rebuild (or build) the ANN index of a corpus; used by the Settings tab.

        Thin wrapper over :meth:`KnowledgeStore.ensure_ann_index` with
        ``force=True`` so the "Optimize" button in ``knowledge_ui`` always
        rebuilds the index, even if one is already present (e.g. after a
        batch of ingests/edits has changed the row count significantly).
        """
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        result = store.ensure_ann_index(force=True)
        result["corpus"] = corpus
        return result

    def kb_drop_ann_index(corpus: str) -> dict:
        """Drop the ANN index of a corpus, falling back to a linear scan."""
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc
        result = store.drop_ann_index()
        result["corpus"] = corpus
        return result

    def _count_files(table_dir: Path) -> dict:
        """Count the on-disk artifacts of a .lance table directory."""

        def _n(sub: str, pat: str) -> int:
            d = table_dir / sub
            return len(list(d.glob(pat))) if d.exists() else 0

        return {
            "data": _n("data", "*.lance"),
            "manifests": _n("_versions", "*.manifest"),
            "transactions": _n("_transactions", "*.txn"),
        }

    def _project_after(table_dir: Path, before: dict, rows: int, keep_days: int) -> dict:
        """Estimate artifact counts after optimize (dry-run projection).

        Versions (manifests) newer than ``keep_days`` plus the latest one are
        kept; transactions follow the kept versions. Data files are estimated
        as compacted only when no older version is retained.
        """
        import time

        vdir = table_dir / "_versions"
        manifests = list(vdir.glob("*.manifest")) if vdir.exists() else []
        kept_n = 0
        if manifests:
            cutoff = time.time() - keep_days * 86400
            latest = max(manifests, key=lambda p: p.name)
            kept_n = len([m for m in manifests if m == latest or m.stat().st_mtime >= cutoff])
        tx_after = min(before["transactions"], kept_n)
        data_after = before["data"]
        if kept_n <= 1 and rows > 0 and before["data"]:
            # Only the latest version survives: fragments compact to ~1 per 1M rows.
            data_after = min(before["data"], max(1, -(-rows // 1_048_576)))
        return {"data": data_after, "manifests": kept_n, "transactions": tx_after}

    def kb_optimize_corpus(
        corpus: str,
        keep_days: int | None = None,
        dry_run: bool = False,
        ctx: OperationContext | None = None,
    ) -> dict:
        """Compact fragments and prune old versions of a corpus table.

        Mirrors ``cmd_optimize`` of ``scripts/lancedb_proxy.py``: counts the
        on-disk artifacts before/after, runs ``table.optimize`` with
        ``cleanup_older_than`` (falling back to the lance Dataset API), and
        reports how many files were pruned.
        """
        from datetime import timedelta

        if not _is_mutable() and not dry_run:
            raise ValueError("Knowledge base is read-only (settings.mutable is false)")
        try:
            store = knowledge_registry.get_any(corpus)
        except UnknownCorpusError as exc:
            raise ValueError(str(exc)) from exc

        tbl = store._table
        table_dir = Path(knowledge_registry.db_path) / f"{store.collection}.lance"
        if ctx:
            ctx.update(status="Counting table files", progress=0.1)
        before = _count_files(table_dir)
        try:
            rows = int(tbl.count_rows())
        except Exception:  # noqa: BLE001
            rows = -1

        result: dict = {
            "corpus": corpus,
            "rows": rows,
            "dry_run": dry_run,
            "before": before,
        }
        if dry_run:
            if keep_days is not None and keep_days < 0:
                raise ValueError("keep_days must be >= 0")
            after_est = _project_after(table_dir, before, rows, keep_days or 0)
            result["after"] = after_est
            result["estimated"] = True
            result["pruned"] = {k: before[k] - after_est[k] for k in before}
            result["status"] = "dry-run"
            if ctx:
                ctx.set_progress(1.0)
            return result

        if keep_days is not None and keep_days < 0:
            raise ValueError("keep_days must be >= 0")
        older_than = timedelta(days=keep_days) if keep_days else timedelta(0)

        def _dataset_cleanup(compact: bool = False) -> None:
            ds = tbl.to_lance()
            if compact:
                try:
                    ds.optimize.compact_files()
                except Exception:  # noqa: BLE001
                    pass
            try:
                ds.cleanup_old_versions(older_than=older_than, delete_unverified=True)
            except TypeError:
                ds.cleanup_old_versions(older_than=older_than)

        if ctx:
            ctx.update(status="Compacting fragments and pruning old versions", progress=0.4)
        try:
            tbl.optimize(cleanup_older_than=older_than)
        except TypeError:
            tbl.optimize()
            _dataset_cleanup()
        except AttributeError:
            _dataset_cleanup(compact=True)

        after = _count_files(table_dir)
        result["after"] = after
        result["pruned"] = {k: before[k] - after[k] for k in before}
        result["status"] = "optimized"
        if ctx:
            ctx.update(status="Optimization complete", progress=1.0)
        return result

    registry.register("kb_search", kb_search, description="Semantic search across one or all corpora.")
    registry.register("kb_ingest", kb_ingest, description="Ingest a file or directory into a corpus.")
    registry.register(
        "kb_ingest_with_progress",
        kb_ingest_with_progress,
        description="Ingest a file or directory, reporting per-file progress via OperationContext.",
    )
    registry.register(
        "kb_pick_path",
        kb_pick_path,
        description="Open a native file/folder chooser on the server host and return the selected path.",
    )
    registry.register("kb_remove", kb_remove, description="Remove all indexed chunks for a source.")
    registry.register("kb_list_corpora", kb_list_corpora, description="List configured corpora/groups.")
    registry.register("kb_list_instances", kb_list_instances, description="List running and stale MCP server instances and those needing a restart.")
    registry.register("kb_show_instances", kb_show_instances, description="Open a native file dialog on the instances folder so leftover instance files can be deleted.")
    registry.register("kb_get_config", kb_get_config, description="Return the active knowledge-base configuration overview.")
    registry.register("kb_config_add_corpus", kb_config_add_corpus, description="Add a table to the corpora list of the configuration file.")
    registry.register("kb_config_remove_corpus", kb_config_remove_corpus, description="Remove a corpus from the corpora list of the configuration file.")
    registry.register("kb_config_update_settings", kb_config_update_settings, description="Edit settings in the configuration file (paths saved relative when possible).")
    registry.register("kb_config_update_corpus", kb_config_update_corpus, description="Edit group/dirs of a corpus in the configuration file.")
    registry.register("kb_config_list_backups", kb_config_list_backups, description="List the backup files of the configuration file.")
    registry.register("kb_config_show_backups", kb_config_show_backups, description="Open a native file dialog on the configuration folder showing the backup files.")
    registry.register("kb_corpus_schema", kb_corpus_schema, description="Return the column schema of a corpus.")
    registry.register("kb_list_chunks", kb_list_chunks, description="List (optionally filtered) chunks of a corpus.")
    registry.register("kb_list_sources", kb_list_sources, description="List distinct sources used by the chunks of a corpus.")
    registry.register("kb_get_chunk", kb_get_chunk, description="Fetch a single chunk by id.")
    registry.register("kb_update_chunk", kb_update_chunk, description="Edit a chunk's text in place.")
    registry.register("kb_delete_chunk", kb_delete_chunk, description="Delete a single chunk by id.")
    registry.register("kb_delete_source", kb_delete_source, description="Delete all chunks of a source from a corpus.")
    registry.register("kb_rebuild_ann_index", kb_rebuild_ann_index, description="Rebuild the ANN index of a corpus.")
    registry.register("kb_drop_ann_index", kb_drop_ann_index, description="Drop the ANN index of a corpus.")
    registry.register("kb_list_tables", kb_list_tables, description="List defined and undefined LanceDB tables.")
    registry.register("kb_create_corpus", kb_create_corpus, description="Create a new table with the schema of an existing table.")
    registry.register("kb_delete_corpus", kb_delete_corpus, description="Permanently delete a table that is not defined in the configuration.")
    registry.register(
        "kb_optimize_corpus",
        kb_optimize_corpus,
        description="Compact fragments and prune old versions of a corpus table.",
    )
