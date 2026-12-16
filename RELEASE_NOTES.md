## Overview

MCP Core is the shared foundation of the NXP MCP server suite - the infrastructure every NXP MCP tool server is built on:

- Root gateway that dynamically discovers and mounts installed MCP servers behind a single MCP connection
- Shared search-and-execute action framework with a standardized response/error model
- LanceDB-backed knowledge base for offline semantic search over NXP tool documentation

---
## v2.1.0 (16.12.2026)

### Added

- Knowledge base web UI: configuration overview, per-corpus chunk browsing and editing, and ANN index maintenance. The UI ships prebuilt inside the `nxp-mcp-knowledge` wheel and is enabled with `settings.ui_server.enabled: true`. Over stdio it is served on `ui_server.host`/`ui_server.port` (`http://127.0.0.1:8080/ui/` in the shipped `gateway.stdio.yaml`). When the gateway runs over HTTP, it is served on the MCP HTTP host/port under `/ui/`.
- `kb_open_database_configuration` tool: opens the knowledge UI in the default browser. It is registered only when the UI is enabled and does not start the UI server.
- Local HTTP/RPC API over the knowledge base operations (`nxp.mcp.knowledge.api_server`, `nxp-mcp-knowledge-api` entry point), with synchronous and asynchronous operations, progress reporting and cooperative cancellation. New dependencies: `fastapi`, `uvicorn`, `anyio`, `httpx`.
- Running knowledge server instances are tracked in an `.instances` directory next to the configuration file.
- Tool provisioning: InstallAnywhere, NSIS and optional standalone install providers, an install coordinator and an install status action (`nxp.mcp.shared.install`).
- Telemetry: request/response payload sizes are recorded on the tool-call span (`record_current_span_payload_sizes`); `kb_search` and `kb_list_corpora` report them.
- `RpcTimeoutError` in `nxp.mcp.shared.rpc` for JSON-RPC calls that time out.
- Goose agent registration: the extension name now matches its ID.

### Changed

- `nxp.mcp.shared.install` reorganized into subpackages (`models`, `provider`, `installer`, `routing`, `source`). Package-level imports are kept for compatibility, except `build_install_from_artifact_action`, `register_install_provider`, `InstalledSnapshot`, `installer_suffix` and `package_manager_url`, which were removed or are no longer re-exported from `nxp.mcp.shared.install`.
- LICENSE_ADDENDUM: wording correction in "Liability and Indemnification".

---

## v2.0.0 (05.11.2026)

### Changed

- MCP Core (`nxp-mcp-shared`, `nxp-mcp-gateway`, `nxp-mcp-knowledge`) is now released from its own repository, [nxp-agentic-ai/mcp-core](https://github.com/nxp-agentic-ai/mcp-core). In v1.0.0 these packages were released as part of S32 Design Studio AI Support. Tool servers are released from their own repositories and depend on the `nxp-mcp-shared` wheel attached to each mcp-core release.
- FastMCP updated to 4.1.0.
- Dependencies use version ranges instead of exact pins. Supported Python versions: 3.11 - 3.14.
- The self-installing package (`mcp-core-installer-<version>.pyz`) now installs only the Core packages, configs, `run-mcp` launchers and the updater.
- Knowledge base: falls back to CPU when CUDA is configured but not available.

### Added

- Shared tool detection and provisioning framework (`nxp.mcp.shared.detect`, `nxp.mcp.shared.install`): tool servers register detectors and install providers to locate, report and install the NXP products they drive.
- OpenTelemetry tracing: the shared action framework emits a span per tool call; `run-mcp --telemetry` exports them over OTLP.
- Manifest-driven GitHub release updater (`scripts/github_update_toolkit.py`): every release carries a `release-manifest.json`; `--repo` selects the repository and `update --with-deps` also fetches the NXP dependencies a release needs.

---

## v1.0.0 (28.09.2026)

Initial release of the Core packages, as part of S32 Design Studio AI Support v1.0.0.

### Key Features

- Gateway composition with dynamic server discovery via the `nxp.mcp.servers` entry-points, `nxp_<name>` namespacing and `disabled: true` opt-out
- Shared search-and-execute action framework: `search_actions` (BM25 and regex strategies) and `execute_action` with schema-validated dispatch returning a structured `ActionOutcome`
- Standardized response envelope and canonical error-code registry (`standardize_tool_response`, `install_envelope_middleware`)
- OpenRPC synthesis and a generic JSON-RPC client (`RpcClient`) for tool backends that advertise `rpc.discover`
- Knowledge base: LanceDB semantic search with local `bge-base-en-v1.5` embeddings, optional cross-encoder reranking and opt-in ANN (IVF_PQ) acceleration
- Self-installing `.pyz` installer with automatic agent registration

---

## Known Limitations

- Tool servers are not bundled: the gateway only exposes servers that are installed separately and registered under the `nxp.mcp.servers` entry-point group.
- Releases are published to GitHub only (no package index); cross-repo dependency wheels must be fetched alongside with `github_update_toolkit.py update --with-deps` (see `scripts/README.md`).
- The knowledge base ships without a prebuilt index; a LanceDB index must be provided or an ingestion run performed before semantic search returns results.

## Licensing

This release is distributed under the **LA_OPT_Online Code Hosting NXP_Software_License - v1.4 May 2025**, together with the **AI Addendum**.
