# Backend-Published Document Catalog Design

## Goal

After document ingestion or knowledge metadata changes, the Backend builds a complete metadata-only catalog from the entire knowledge corpus in one SQL query, publishes a validated snapshot to the AI Service, and makes the latest successful snapshot available as dynamic system context for every later Agent request. Chat requests never query the catalog database.

## Runtime audit

- The Backend uses NestJS + TypeORM, not Prisma.
- `DocumentsService.processDocumentAsync()` parses/chunks files, stores raw chunks, triggers `POST /api/v1/ingest/trigger`, and receives the completion SSE event in `consumeAiProgressStream()`.
- `ProductsService` owns product create/update/delete and currently has no catalog side effect.
- There is no queue/Bull/Schedule job mechanism. Existing asynchronous work is an in-process `void processDocumentAsync()` task and the AI ingestion worker.
- Internal service authentication already exists through `TICKET_DISPATCH_SECRET` and `matches_bearer()` on the AI side.
- The AI Agent builds its system message in `ai-service/app/services/agents/graph/workflow.py`, then runs the inner graph through `HAgentService`.
- Existing AI retrieval reads the shared PostgreSQL database. Catalog SQL will not be added to that chat path.
- Current `hybrid_search.py` filters on non-null embeddings but does not require `knowledge_documents.status = 'completed'`; the implementation will add that readiness gate so stale failed/processing vectors cannot be used as evidence.
- There is no deleted document status. Backend deletion removes the document and chunks, so deleted documents disappear from subsequent snapshots.

## Architecture

```text
Backend ingestion/metadata event
  -> serialized/debounced in-process catalog refresh job
  -> one TypeORM raw SQL aggregate over knowledge_documents/products/document_chunks
  -> build + validate complete DocumentCatalogSnapshot
  -> authenticated PUT /api/v1/internal/document-catalog
  -> AI validates and atomically replaces in-memory snapshot
  -> next chat reads the cached snapshot only
  -> Agent receives bounded dynamic catalog context
  -> MCP metadata discovery and evidence retrieval remain separate
```

The Backend is authoritative for querying, aggregation, versioning, refresh lifecycle, and publication. The AI Service is authoritative for validating, caching, exposing, and injecting the most recent accepted snapshot.

## Snapshot schema

The shared payload is represented in TypeScript and Pydantic with the same field names:

- Snapshot: `version`, `generated_at`, `total_documents`, `retrieval_ready_count`, `operational_counts`, `entries`.
- Entry: `document_id`, `file_name`, `normalized_file_name`, `doc_type`, `manufacturer`, `brand`, `product_model`, `category`, `section_titles`, `total_chunks`, `indexed_chunks`, `status`, `retrieval_ready`.

`retrieval_ready` is true only when:

```text
status == completed
AND total_chunks > 0
AND indexed_chunks == total_chunks
```

`indexed_chunks` counts only `embedding IS NOT NULL`. The current vector column enforces dimension 768. Failed, pending, processing, zero-chunk, or partially embedded documents remain operational metadata with `retrieval_ready = false`; they are never returned as available sources. Deleted records are absent.

Product fields are authoritative for linked product model/manufacturer/category. Chunk metadata may supply a value only when it contains one unambiguous explicit value; filenames are never used to infer manufacturer or model.

## Backend refresh lifecycle

`DocumentCatalogService` owns the raw aggregate repository, snapshot construction/validation, refresh scheduling, delivery, and refresh status. `DocumentCatalogRefreshScheduler` behavior is implemented in the service rather than adding a new dependency:

- `requestRefresh(reason)` increments a pending generation and schedules one background run.
- Concurrent event bursts coalesce into a later run; only one refresh executes at a time.
- A refresh captures the complete query result, validates every entry and aggregate count, and only then attempts publication.
- The service uses a bounded retry policy for transient AI HTTP failures.
- Failed delivery never clears the Backend's last successful status and never replaces the AI cache.
- A later refresh may publish a newer snapshot; an older delivery cannot overwrite a newer AI snapshot because the AI compares `generated_at` and `version`.
- Refresh requests are issued after successful ingestion completion, ingestion failure, document delete, re-ingest, and product metadata changes.

No schema migration is required. Refresh status is operational in memory; the AI cache remains the last successful snapshot if the Backend or AI delivery is temporarily unavailable.

## Internal API

AI Service exposes an authenticated, OpenAPI-hidden endpoint:

```text
PUT /api/v1/internal/document-catalog
Authorization: Bearer <TICKET_DISPATCH_SECRET>
```

The endpoint validates the complete Pydantic snapshot. It returns success only after atomic cache replacement. Older/equal snapshots are rejected with a conflict response. No payload or secret is logged.

## AI cache and dynamic context

`DocumentCatalogCache` stores the latest accepted Pydantic snapshot behind an async lock. The cache distinguishes:

- unavailable: no valid snapshot has ever been accepted;
- available but empty: a valid snapshot exists with zero entries;
- available and populated.

The Agent service reads the cache once per chat request and passes a bounded context object into the graph metadata. `_prepare_context_node` creates a separate trusted `SystemMessage` block after static instructions and before history/current message. The static instruction remains independently maintained.

For small catalogs, all entries fit within configured entry/character limits. For large catalogs, the context contains version, counts, and a bounded relevant subset; the complete snapshot remains available to `search_knowledge_sources`. The dynamic block explicitly states that metadata is not evidence, not citation, and cannot authorize a technical/policy answer without retrieval.

If the cache is unavailable, the Agent sees an explicit unavailable state rather than an empty source list. Technical and policy responses still require existing evidence MCP tools.

## MCP source discovery

`search_knowledge_sources` searches the AI cache only and returns metadata, document IDs, scores/matched fields, and candidate/clarification information. It supports filename, brand/manufacturer, exact model, doc type, category, and section title.

- Existing controlled brand aliases are reused (`philip -> Philips`).
- Filename/brand fuzzy matching can return suggestions and multiple candidates.
- Product model matching is exact only; no fuzzy model selection is performed.
- Ambiguous candidates are returned together and the Agent is instructed to ask for clarification.
- The tool never returns content, snippets, citations, or evidence.

## Retrieval safety and preserved contracts

Hybrid retrieval will join `knowledge_documents` and require `status = 'completed'` in addition to `embedding IS NOT NULL`. Existing brand isolation, exact model filters, warranty separation, citation schema, safety handling, ticket proposal-only behavior, MCP permissions, persistence, and SSE event names remain unchanged.

## Reliability and consistency decisions

### SQL aggregate correctness

The aggregate query groups chunk metadata before joining it to products/documents. It uses `COUNT(document_chunks.id)` for `total_chunks` and `COUNT(document_chunks.id) FILTER (WHERE document_chunks.embedding IS NOT NULL)` for `indexed_chunks`. A `LEFT JOIN` with no chunks therefore produces `0/0`, never a false positive. Section titles are aggregated from JSONB with `DISTINCT`, null/blank values removed, and deterministic ordering. Product-linked model/manufacturer/category values are preferred; a chunk metadata fallback is used only when exactly one explicit non-blank value exists. Conflicting values become null/unknown rather than guessed. A database error aborts the refresh and cannot become a valid empty snapshot; a successful query returning no rows is the only valid empty snapshot.

### Version ordering and publisher topology

The current Docker topology runs one Backend container and one AI `uvicorn` worker (`uvicorn app.main:app` without `--workers`). Multiple AI workers/instances are not supported by this in-memory-cache phase; deployment documentation will require one AI worker unless a shared cache/fan-out mechanism is added. Backend publishers are nevertheless coordinated through PostgreSQL: each refresh obtains a transaction-scoped advisory lock and allocates its version from `txid_current()` after the lock. The version is represented as `txid:<integer>`, which remains comparable across Backend restarts and is shared by all compliant Backend instances. An older snapshot delivered after a newer one is rejected by AI.

### Refresh lifecycle and restart recovery

Refresh is requested only after the relevant TypeORM save/delete transaction has resolved successfully. The scheduler is serialized and coalesces bursts; fire-and-forget promises always attach a rejection handler. Backend `OnApplicationBootstrap` requests a full reconciliation refresh, recovering events lost during process termination. The Backend retains the last successful snapshot/status in memory for the current process and exposes it through an authenticated internal GET endpoint. AI startup performs bounded authenticated synchronization from that endpoint, so an AI restart can restore the latest complete snapshot even when Backend does not emit a new ingestion event. If neither service has a valid snapshot, AI remains explicitly unavailable.

### AI cache states and idempotent publication

The accepted cache has four observable states: `unavailable`, `empty`, `fresh`, and `stale`. Freshness is calculated from `generated_at` and a configured age threshold; version, generated time, counts, and freshness are included in safe diagnostics/context. Cache replacement is atomic under an async lock. A newer valid version replaces the cache. An equal version with byte-equivalent canonical content returns `already_applied` without replacing it. An equal version with different content is rejected as a collision. An older version is rejected as stale. Invalid payloads never change the cache. Backend retrying after a lost response is therefore safe: an already accepted equal snapshot returns success.

### Publication limits and retry policy

Backend publication has a bounded HTTP timeout and maximum serialized payload size. Network errors, timeouts, 408, 429, and 5xx responses receive bounded exponential backoff retries. Authentication errors, schema validation errors, payload-size errors, and stale-version conflicts are not retried indefinitely; stale means a newer snapshot already won. A failed delivery retains the last successful AI snapshot and reports refresh failure/freshness without publishing partial data.

### Deployment/cache consistency

The supported deployment is one Backend publisher and one AI worker, as verified from the current Compose/Dockerfile topology. The internal PUT endpoint is authenticated and hidden from public OpenAPI. If deployment later enables multiple AI workers, this phase must not be considered supported without either publishing the snapshot to every worker or introducing a shared snapshot cache; a Python process singleton is not treated as cross-worker state.

## Testing and observability

Backend tests cover one-query aggregation, LEFT JOIN zero chunks, duplicate-producing joins, null/duplicate/ambiguous JSONB metadata, readiness, full-corpus snapshots, background/coalesced refresh, retry classification, restart reconciliation, PostgreSQL version ordering, concurrent refreshes, out-of-order delivery, delete/re-ingest/product events, database failure versus valid empty result, and no incomplete publication. AI tests cover schema/authentication, atomic replacement, equal-content idempotency, invalid/stale/collision rejection, unavailable/empty/fresh/stale states, startup restoration, bounded small/large rendering, metadata/evidence separation, and MCP fuzzy candidate behavior. Integration tests exercise completion -> Backend refresh -> authenticated AI publish -> AI restart restore -> chat context -> metadata discovery -> evidence retrieval.

Logs contain event names, document IDs, versions, generated time, freshness, counts, attempt numbers, and error classes only; they do not contain secrets, full payloads, chunk content, or PII.
