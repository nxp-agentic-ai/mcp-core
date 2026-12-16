# mcp_knowledge API server (FastAPI HTTP/RPC layer)

A local FastAPI-based HTTP/RPC layer over the existing LanceDB-backed
knowledge-base operations (`kb_search`, `kb_ingest`, `kb_remove`,
`kb_list_corpora`, and a progress-reporting variant `kb_ingest_with_progress`).

This layer does **not** reimplement any vector-search, embedding, or
LanceDB logic. It calls the exact same `KnowledgeStoreRegistry` /
`IngestionPipeline` objects used by the FastMCP tools in
`nxp.mcp.knowledge.tools` - see `operations/builtin.py`.

## Architecture at a glance

```
HTTP request
   |
   v
routers/operations.py  --(uses)-->  OperationRegistry  (name -> function)
   |                                       |
   |                                       v
   |                              OperationSpec (sync def or async def)
   v
OperationRunner  --(creates/updates)-->  OperationStore  (InMemoryOperationStore)
   |
   v
OperationContext (optional "ctx" param) --> set_status / set_progress / is_cancelled
```

* **Sync mode** (`POST /api/operations/{name}/sync`): the operation runs and
  the HTTP response only returns once it finishes, carrying the result or
  a structured error inline.
* **Async mode** (`POST /api/operations/{name}/async`): the operation is
  scheduled as a background task; the response returns immediately with an
  `operation_id`. Poll `GET /api/operations/{operation_id}` for progress and
  the eventual result.
* Both modes resolve and execute the **same** registered Python callable -
  there is only one implementation per operation name.
* A plain `def` operation always runs off the event loop (via
  `anyio.to_thread.run_sync`), so it never blocks other requests even if it
  does slow, blocking LanceDB/embedding work. An `async def` operation is
  awaited directly on the event loop.
* Cancellation is **cooperative only**: `POST /api/operations/{operation_id}/cancel`
  flags the operation; the running function must itself call
  `ctx.is_cancelled()` periodically and raise `OperationCancelledError` (or
  otherwise stop) - no Python thread is ever force-killed.

## Registered operations

| name                     | description                                                            |
|--------------------------|--------------------------------------------------------------------------|
| `kb_search`              | Semantic search across one or all configured corpora.                   |
| `kb_ingest`              | Ingest a file or directory into a corpus (no progress reporting).       |
| `kb_ingest_with_progress`| Same as `kb_ingest`, but reports per-file progress via `OperationContext`.|
| `kb_remove`              | Remove all indexed chunks for a source path from a corpus.              |
| `kb_list_corpora`        | List configured groups and their member corpora.                       |

## Startup instructions

`fastapi`, `uvicorn`, `anyio`, and `httpx` are base dependencies of
`nxp-mcp-knowledge` (declared in `packages/mcp_knowledge/pyproject.toml`),
so no optional extra is needed - a normal editable install is enough:

```bash
pip install -e packages/mcp_knowledge
```

Run with the bundled launcher (uses the knowledge server's embedded default
config - no corpora - unless you pass `--config`):

```bash
python -m nxp.mcp.knowledge.api_server.main --host 127.0.0.1 --port 8000
```

Or point it at a real knowledge server YAML config (same format as
`configs/knowledge.standalone.yaml`):

```bash
python -m nxp.mcp.knowledge.api_server.main --config configs/knowledge.standalone.yaml
```

Or via the installed console script:

```bash
nxp-mcp-knowledge-api --config configs/knowledge.standalone.yaml --cors-origin http://localhost:5173
```

Environment variables (used when no matching CLI flag is given):

| Variable                     | Default       | Meaning                                     |
|-------------------------------|---------------|----------------------------------------------|
| `KNOWLEDGE_API_HOST`          | `127.0.0.1`   | Bind host                                    |
| `KNOWLEDGE_API_PORT`          | `8000`        | Bind port                                    |
| `KNOWLEDGE_API_CORS_ORIGINS`  | *(empty)*     | Comma-separated allow-list of browser origins|
| `KNOWLEDGE_CONFIG_PATH`       | *(unset)*     | Path to a knowledge server YAML config       |

### CORS

CORS is **opt-in**. With no configured origins, no
`Access-Control-Allow-Origin` header is ever sent - the server never falls
back to `*`. To allow a local browser app (e.g. a Vite dev server) to call
this API, pass one or more explicit origins:

```bash
python -m nxp.mcp.knowledge.api_server.main --cors-origin http://localhost:5173
# or
set KNOWLEDGE_API_CORS_ORIGINS=http://localhost:5173,http://localhost:3000
```

### In-memory operation store - limitations

By default, operations are tracked in an `InMemoryOperationStore`
(`operations/store.py`). This is intentionally simple for a first
implementation, but has two consequences you should design around:

1. **No persistence.** Restarting the process loses every in-flight and
   completed operation record. There is no recovery of async operations
   that were running at the time of a restart.
2. **No sharing across worker processes.** If you run uvicorn/gunicorn with
   more than one worker, a client polling `GET /api/operations/{id}` may be
   routed to a different worker than the one that started/owns that
   operation, and will get a `404`. **Run with a single worker process**
   (the default when invoking `uvicorn.run(app, ...)` without `--workers`).

To scale beyond a single process, implement a new class that satisfies the
`OperationStore` abstract interface (`operations/store.py`) backed by a
shared store (Redis, a database table, ...) and pass an instance of it to
`create_app(operation_store=...)`. No other code needs to change - routers,
the runner, and `OperationContext` only ever talk to the `OperationStore`
interface.

## curl examples

> **Windows `cmd.exe` note:** `cmd.exe` does not treat single quotes (`'...'`)
> as a string delimiter - they are passed through literally to curl, which
> breaks JSON bodies like `-d '{"params": ...}'` (you'll see a
> `"JSON decode error"` / `"Expecting value"` response). On `cmd.exe`, either
> use double quotes for the JSON and escape the inner double quotes with `\`,
> or use `curl.exe` from PowerShell / Git Bash / WSL where single quotes work
> as expected. The examples below show both forms.

Synchronous search (bash / PowerShell / WSL - single quotes):

```bash
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_search/sync \
  -H "Content-Type: application/json" \
  -d '{"params": {"query": "how to configure clocks", "top_k": 3}}'
```

Synchronous search (Windows `cmd.exe` - escaped double quotes):

```bat
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_search/sync -H "Content-Type: application/json" -d "{\"params\": {\"query\": \"how to configure clocks\", \"top_k\": 3}}"
```

Synchronous ingest:

```bash
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_ingest/sync \
  -H "Content-Type: application/json" \
  -d '{"params": {"path": "/abs/path/to/docs", "corpus": "my_corpus"}}'
```

```bat
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_ingest/sync -H "Content-Type: application/json" -d "{\"params\": {\"path\": \"/abs/path/to/docs\", \"corpus\": \"my_corpus\"}}"
```

Asynchronous ingest with progress reporting - start:

```bash
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_ingest_with_progress/async \
  -H "Content-Type: application/json" \
  -d '{"params": {"path": "/abs/path/to/docs", "corpus": "my_corpus"}}'
# => {"operation_id": "…", "operation_name": "kb_ingest_with_progress", "state": "PENDING"}
```

```bat
curl -s -X POST http://127.0.0.1:8000/api/operations/kb_ingest_with_progress/async -H "Content-Type: application/json" -d "{\"params\": {\"path\": \"/abs/path/to/docs\", \"corpus\": \"my_corpus\"}}"
```

Poll for status/progress/result:

```bash
curl -s http://127.0.0.1:8000/api/operations/<operation_id>
```

Example response while running:

```json
{
  "operation_id": "a1b2c3...",
  "operation_name": "kb_ingest_with_progress",
  "state": "RUNNING",
  "status_message": "Processing document 25 of 100",
  "progress": 0.25,
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:03Z",
  "result": null,
  "error": null
}
```

Cancel a running operation:

```bash
curl -s -X POST http://127.0.0.1:8000/api/operations/<operation_id>/cancel
```

## JavaScript `fetch()` polling example

```html
<script>
async function runIngestWithProgress(path, corpus) {
  // 1. Start the async operation.
  const startResp = await fetch("http://127.0.0.1:8000/api/operations/kb_ingest_with_progress/async", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ params: { path, corpus } }),
  });
  const { operation_id } = await startResp.json();

  // 2. Poll every 500-1000 ms until a terminal state is reached.
  const TERMINAL_STATES = new Set(["SUCCEEDED", "FAILED", "CANCELLED"]);
  while (true) {
    await new Promise((resolve) => setTimeout(resolve, 750));

    const pollResp = await fetch(`http://127.0.0.1:8000/api/operations/${operation_id}`);
    if (!pollResp.ok) throw new Error(`Poll failed: ${pollResp.status}`);
    const record = await pollResp.json();

    console.log(`[${record.state}] ${record.status_message ?? ""} ` +
                `(${record.progress != null ? Math.round(record.progress * 100) + "%" : "n/a"})`);

    if (TERMINAL_STATES.has(record.state)) {
      if (record.state === "SUCCEEDED") {
        console.log("Done:", record.result);
      } else if (record.state === "FAILED") {
        console.error("Failed:", record.error);
      } else {
        console.warn("Cancelled");
      }
      return record;
    }
  }
}

// To cancel mid-flight from a UI button handler:
async function cancelOperation(operationId) {
  const resp = await fetch(`http://127.0.0.1:8000/api/operations/${operationId}/cancel`, {
    method: "POST",
  });
  return resp.json();
}

runIngestWithProgress("/abs/path/to/docs", "my_corpus");
</script>
```

Remember the server must be started with an explicit `--cors-origin` (or
`KNOWLEDGE_API_CORS_ORIGINS`) matching the page's origin for a browser to be
allowed to call it cross-origin (see the CORS section above).

## Testing

```bash
pip install -e packages/mcp_knowledge
python -m pytest tests/unit/test_knowledge_api_server.py tests/unit/test_knowledge_api_server_app.py -v
```

## Adding a new operation

```python
from nxp.mcp.knowledge.api_server.operations.context import OperationContext

def my_long_task(x: int, ctx: OperationContext | None = None) -> dict:
    if ctx:
        ctx.set_status("Starting")
    for i in range(x):
        if ctx and ctx.is_cancelled():
            from nxp.mcp.knowledge.api_server.operations.context import OperationCancelledError
            raise OperationCancelledError()
        if ctx:
            ctx.update(status=f"Step {i + 1} of {x}", progress=(i + 1) / x)
    return {"done": x}
```

Register it alongside the built-ins (e.g. in `operations/builtin.py`, or in
your own module called from `app.create_app`):

```python
op_registry.register("my_long_task", my_long_task)
```

It is immediately available at both
`POST /api/operations/my_long_task/sync` and
`POST /api/operations/my_long_task/async` - no separate wiring needed.
