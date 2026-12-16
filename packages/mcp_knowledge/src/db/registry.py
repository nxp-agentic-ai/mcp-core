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

"""Per-corpus :class:`KnowledgeStore` registry.

Holds a single shared LanceDB connection and a single shared embedder, and
opens/creates one :class:`KnowledgeStore` per named corpus on demand. All
tables for the registered corpora live in the same ``db_path`` directory.

Every corpus may also declare a ``group``. Corpora sharing the same group
value are combined together at search time; see :meth:`get_by_group`.
"""
from __future__ import annotations

import logging
from pathlib import Path
from collections.abc import Iterable

from .store import KnowledgeStore, READ_CONSISTENCY_INTERVAL
from nxp.mcp.knowledge.embeddings.base import EmbedderProvider
from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME

logger = logging.getLogger(MCP_SERVER_NAME)


class UnknownCorpusError(KeyError):
    """Raised when a corpus name is requested that was not registered."""


class UnknownGroupError(KeyError):
    """Raised when a group name is requested that was not registered."""


class KnowledgeStoreRegistry:
    """Multi-corpus front-end over a single LanceDB directory.

    Args:
        db_path:  Directory where LanceDB stores its data files (one folder,
                  one table per registered corpus).
        embedder: :class:`EmbedderProvider` instance shared by every store.
        corpora:  Iterable of ``(name, group)`` pairs to pre-register. When a
                  group is falsy (None or empty), it defaults to the corpus
                  name so that an ungrouped corpus forms a group of one.
                  Stores are still created lazily on first :meth:`get` call.
    """

    def __init__(
        self,
        db_path: str,
        embedder: EmbedderProvider,
        corpora: Iterable[tuple[str, str | None]] = (),
    ) -> None:
        import lancedb  # lazy import - only needed at runtime

        self._db_path = db_path
        self._embedder = embedder
        Path(db_path).mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(db_path, read_consistency_interval=READ_CONSISTENCY_INTERVAL)

        self._stores: dict[str, KnowledgeStore] = {}
        # Track configured corpus names (in registration order) and the group
        # each one belongs to, even before their store is materialized so
        # tools can discover valid targets without forcing table creation.
        self._configured: list[str] = []
        self._group_of: dict[str, str] = {}
        seen: set[str] = set()
        for entry in corpora:
            # Accept both a plain corpus name and a (name, group) pair.
            # A bare string keeps backward compatibility with callers that
            # only know corpus names; its group then defaults to the name.
            if isinstance(entry, str):
                name, group = entry, None
            else:
                name, group = entry
            if name in seen:
                raise ValueError(f"Duplicate corpus name in registry: {name!r}")
            seen.add(name)
            self._configured.append(name)
            # Fall back to the corpus name when no group is supplied.
            self._group_of[name] = group if group else name

    # ------------------------------------------------------------------
    # Inspection
    # ------------------------------------------------------------------

    @property
    def db_path(self) -> str:
        return self._db_path

    @property
    def embedder(self) -> EmbedderProvider:
        return self._embedder

    def names(self) -> list[str]:
        """Return the configured corpus names in registration order."""
        return list(self._configured)

    def groups(self) -> list[str]:
        """Return the configured group names in first-seen order."""
        out: list[str] = []
        for name in self._configured:
            grp = self._group_of[name]
            if grp not in out:
                out.append(grp)
        return out

    def tables_by_group(self) -> dict[str, list[str]]:
        """Map each group to its member corpus names, in registration order.

        Groups appear in first-seen order (matching :meth:`groups`) and the
        corpora within each group keep their configuration order. A corpus
        without an explicit group forms a single-member group named after
        itself. This is the discovery counterpart to :meth:`groups`: it also
        exposes the individual table (corpus) names that ``kb_ingest`` and
        ``kb_remove`` operate on, whereas ``kb_search`` targets a whole group.
        """
        out: dict[str, list[str]] = {}
        for name in self._configured:
            out.setdefault(self._group_of[name], []).append(name)
        return out

    def default(self) -> str | None:
        """Return the sole configured corpus name, or ``None`` if not exactly one."""
        return self._configured[0] if len(self._configured) == 1 else None

    def db_table_names(self) -> list[str]:
        """Return every table physically present in the LanceDB directory."""
        return sorted(self._db.table_names(limit=100_000))

    def undefined_table_names(self) -> list[str]:
        """Return DB tables that are not declared in the configuration."""
        configured = set(self._configured)
        return [n for n in self.db_table_names() if n not in configured]

    def table_info(self, name: str) -> dict:
        """Return ``{name, row_count}`` for any physical table (defined or not)."""
        try:
            rows = int(self._db.open_table(name).count_rows())
        except Exception:  # noqa: BLE001
            rows = 0
        return {"name": name, "row_count": rows}

    def create_table_like(self, source: str, new_name: str) -> dict:
        """Create an empty table *new_name* with the schema of table *source*.

        *source* may be any physical table. The new table is NOT added to the
        configured corpora (it remains "not defined in configuration").

        Raises:
            ValueError: invalid name, name already exists, or unknown source.
        """
        import re

        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-]{0,127}", new_name or ""):
            raise ValueError(
                "Invalid table name: use letters, digits, '_', '-', '.' (max 128 chars)"
            )
        existing = set(self.db_table_names())
        if new_name in existing:
            raise ValueError(f"Table {new_name!r} already exists")
        if source not in existing:
            raise ValueError(f"Unknown source table {source!r}")
        schema = self._db.open_table(source).schema
        self._db.create_table(new_name, schema=schema)
        return {"name": new_name, "source": source}

    def drop_table(self, name: str) -> dict:
        """Physically delete table *name* from the database.

        Only tables that are NOT declared in the configuration may be dropped.

        Raises:
            ValueError: table is configured, or does not exist.
        """
        if name in self._configured:
            raise ValueError(
                f"Table {name!r} is defined in the configuration; remove it from the configuration first"
            )
        if name not in self.db_table_names():
            raise ValueError(f"Unknown table {name!r}")
        self._db.drop_table(name)
        self._stores.pop(name, None)
        return {"name": name}


    def add_configured(self, name: str, group: str | None = None) -> None:
        """Declare an existing table as a configured corpus (runtime only)."""
        if name in self._configured:
            raise ValueError(f"Corpus {name!r} is already configured")
        self._configured.append(name)
        self._group_of[name] = group if group else name
        self._stores.pop(name, None)  # re-materialize with the new group

    def remove_configured(self, name: str) -> None:
        """Undeclare a corpus (runtime only); the table itself is untouched."""
        if name not in self._configured:
            raise UnknownCorpusError(f"Unknown corpus {name!r}")
        self._configured.remove(name)
        self._group_of.pop(name, None)
        self._stores.pop(name, None)

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------

    def get(self, name: str) -> KnowledgeStore:
        """Return the :class:`KnowledgeStore` for *name*, creating it on first use.

        Raises:
            UnknownCorpusError: if *name* is not a registered corpus.
        """
        if name not in self._configured:
            raise UnknownCorpusError(
                f"Unknown corpus {name!r}. Configured: {self._configured}"
            )
        store = self._stores.get(name)
        if store is None:
            group = self._group_of[name]
            store = KnowledgeStore(
                collection=name,
                embedder=self._embedder,
                connection=self._db,
                group=group,
            )
            self._stores[name] = store
            logger.debug(
                "Materialized KnowledgeStore for corpus %r with group %r", name, group
            )
        return store

    def get_any(self, name: str) -> KnowledgeStore:
        """Like :meth:`get`, but also accepts tables present in the DB that are
        not declared in the configuration ("undefined" tables).

        Undefined tables are materialized with ``group == name`` and are NOT
        added to the configured corpora. The table must carry the knowledge
        schema (``source_hash`` and ``vector`` columns); otherwise it is
        refused so that :class:`KnowledgeStore` never drops a foreign table.
        """
        if name in self._configured:
            return self.get(name)
        store = self._stores.get(name)
        if store is not None:
            return store
        if name not in self.db_table_names():
            raise UnknownCorpusError(f"Unknown table {name!r}")
        cols = set(self._db.open_table(name).schema.names)
        missing = {"id", "source", "chunk_index", "text", "vector", "source_hash"} - cols
        if missing:
            raise UnknownCorpusError(
                f"Table {name!r} is not a knowledge table (missing columns: {sorted(missing)})"
            )
        store = KnowledgeStore(
            collection=name, embedder=self._embedder, connection=self._db, group=name
        )
        self._stores[name] = store
        return store

    def get_by_group(self, group: str) -> list[KnowledgeStore]:
        """Return the list of :class:`KnowledgeStore` belonging to *group*.

        Every corpus configured with the given group value is materialized
        (created on first use) and returned in registration order. Because a
        corpus without an explicit group defaults to its own name, passing a
        plain corpus name here returns a single-element list for that corpus.

        Raises:
            UnknownGroupError: if no configured corpus belongs to *group*.
        """
        members = [name for name in self._configured if self._group_of[name] == group]
        if not members:
            raise UnknownGroupError(
                f"Unknown group {group!r}. Configured groups: {self.groups()}"
            )
        logger.debug("get_by_group %r, found: %r", group, members)
        return [self.get(name) for name in members]

    def resolve(self, name: str | None) -> KnowledgeStore:
        """Resolve *name* to a store, falling back to the default corpus.

        - If *name* is given, behaves like :meth:`get`.
        - If *name* is ``None`` and exactly one corpus is configured, returns
          that one.
        - Otherwise raises :class:`UnknownCorpusError`.
        """
        if name is not None:
            return self.get_any(name)
        default = self.default()
        if default is None:
            raise UnknownCorpusError(
                "No corpus specified and no unique default available; "
                f"configured corpora: {self._configured}"
            )
        return self.get(default)

    def items(self) -> list[tuple[str, KnowledgeStore]]:
        """Return ``(name, store)`` pairs for every configured corpus.

        This forces materialization of every store; use sparingly.
        """
        return [(name, self.get(name)) for name in self._configured]

    # ------------------------------------------------------------------
    # Chunk browsing/editing pass-throughs (knowledge_ui support)
    # ------------------------------------------------------------------
    #
    # These resolve *corpus* via :meth:`get` (raising UnknownCorpusError on
    # an unconfigured name) and delegate to the matching KnowledgeStore
    # method. They exist purely for symmetry/convenience so callers that
    # only hold a registry (not an already-resolved store) have a direct
    # one-call path, mirroring how kb_search already resolves through the
    # registry rather than requiring callers to call .get() themselves.

    def list_chunks(
        self,
        corpus: str,
        filter_text: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> dict:
        """Return a page of chunks for *corpus*. See :meth:`KnowledgeStore.list_chunks`.

        Raises:
            UnknownCorpusError: if *corpus* is not a registered corpus.
        """
        store = self.get(corpus)
        return store.list_chunks(filter_text=filter_text, offset=offset, limit=limit)

    def get_chunk(self, corpus: str, chunk_id: str) -> dict | None:
        """Return a single chunk from *corpus*. See :meth:`KnowledgeStore.get_chunk`.

        Raises:
            UnknownCorpusError: if *corpus* is not a registered corpus.
        """
        store = self.get(corpus)
        return store.get_chunk(chunk_id)

    def update_chunk_text(self, corpus: str, chunk_id: str, text: str, chunk_fn=None) -> dict:
        """Update a chunk's text in *corpus*. See :meth:`KnowledgeStore.update_chunk_text`.

        *chunk_fn* is forwarded unchanged (e.g. ``IngestionPipeline.chunk``) so
        callers get the same single-chunk size check as the HTTP operation.

        Raises:
            UnknownCorpusError: if *corpus* is not a registered corpus.
            KeyError: if *chunk_id* does not exist in *corpus*.
            ValueError: if *chunk_fn* is given and *text* needs more than one chunk.
        """
        store = self.get(corpus)
        return store.update_chunk_text(chunk_id, text, chunk_fn=chunk_fn)

    def delete_chunk(self, corpus: str, chunk_id: str) -> bool:
        """Delete a chunk from *corpus*. See :meth:`KnowledgeStore.delete_chunk`.

        Raises:
            UnknownCorpusError: if *corpus* is not a registered corpus.
        """
        store = self.get(corpus)
        return store.delete_chunk(chunk_id)

    def corpus_schema(self, corpus: str) -> dict:
        """Return the schema/row-count snapshot for *corpus*. See :meth:`KnowledgeStore.schema_info`.

        Raises:
            UnknownCorpusError: if *corpus* is not a registered corpus.
        """
        store = self.get(corpus)
        return store.schema_info()
