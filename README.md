# NEXUS Engine

Universal self-hosted AI model deployment and inference platform.

**Philosophy:** Train your model. Deploy with one command. Get a secure API. No backend development required.

## Status

| Phase | Feature | Status |
|---|---|---|
| 1 | Foundation (config, logging, DB, health, CLI) | Done |
| 2A | Model Contract + ONNX Adapter | Done |
| 2B | Model Registry + Model Manager (DB persistence) | Done |
| 2C | Auto REST API + CLI commands | Done |
| 3A | API key auth, scopes, audit log, bootstrap admin key | Done |
| 3B | Request size limit, rate limiting, CORS, path traversal fix | Done |
| 3C | Multipart upload, model-level ACL | Done |
| 4A | Alembic migrations, nexus db CLI, startup schema check | Done |
| 4B | Model versioning (same name multi-version, is_default, promote) | Done |
| 5 | Hardware detection (CPU/GPU/NPU verified providers) | Planned |
| 6 | PyTorch + TensorFlow adapters | Planned |
| 7 | Monitoring (Prometheus metrics) | Planned |
| 8 | Dashboard (React) | Planned |
| 9 | Edge deployment (ARM64, Docker, RKNN) | Planned |
| 10 | Production hardening | Planned |

**Current test coverage: 77 tests passing.**

## Quick start

    python3.11 -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev,onnx]"

    # Verify
    nexus doctor
    pytest -q          # 77 tests should pass

    # Apply DB migrations
    nexus db upgrade

    # Run server (first run creates ~/.nexus/admin.key)
    uvicorn nexus.api.app:app --reload
    # Visit http://127.0.0.1:8000/docs

## Authentication

All `/api/v1/models/*` endpoints require a Bearer token:

    Authorization: Bearer nxk_<prefix>_<secret>

- **Bootstrap admin key** — auto-created at `~/.nexus/admin.key` on first server start
- **Create scoped keys** — `POST /api/v1/admin/keys` (admin scope required)
- **Scopes** — `admin`, `models:read`, `models:write`, `predict`
- **Model ACL** — keys can be restricted to specific model IDs via `allowed_models`

### Example: create a scoped key

    ADMIN=$(cat ~/.nexus/admin.key)

    # Key that can only predict on a specific model
    curl -X POST http://127.0.0.1:8000/api/v1/admin/keys \
      -H "Authorization: Bearer $ADMIN" \
      -H "Content-Type: application/json" \
      -d '{"name":"app","scopes":["predict"],"allowed_models":["mdl_abc123"]}'

## Model versioning

Register multiple versions of the same model name:

    # v1.0.0 — first version, auto-default
    curl -X POST http://127.0.0.1:8000/api/v1/models \
      -H "Authorization: Bearer $ADMIN" \
      -H "Content-Type: application/json" \
      -d '{"name":"mnist","artifact":"/path/mnist.onnx","version":"1.0.0"}'

    # v2.0.0 — same name, not default
    curl -X POST http://127.0.0.1:8000/api/v1/models \
      -H "Authorization: Bearer $ADMIN" \
      -H "Content-Type: application/json" \
      -d '{"name":"mnist","artifact":"/path/mnist_v2.onnx","version":"2.0.0"}'

    # List versions
    curl http://127.0.0.1:8000/api/v1/models/by-name/mnist -H "Authorization: Bearer $ADMIN"

    # Promote v2 to default
    curl -X POST http://127.0.0.1:8000/api/v1/models/mdl_<v2_id>/promote \
      -H "Authorization: Bearer $ADMIN"

## Multipart upload

Upload a model file directly (no need to have it on the server filesystem):

    curl -X POST http://127.0.0.1:8000/api/v1/models/upload \
      -H "Authorization: Bearer $ADMIN" \
      -F "file=@~/models/mnist.onnx" \
      -F "name=mnist" \
      -F "runtime=onnx" \
      -F "version=1.0.0"

Files are copied into managed storage: `~/.nexus/models/{name}_{hash}.onnx`. Original paths are never stored.

## Example workflow

    # Register a local file (copied to managed storage)
    nexus model register ~/models/mnist.onnx --name mnist

    # Deploy it (server must be running)
    nexus deploy <model_id>

    # Predict
    curl -X POST http://127.0.0.1:8000/api/v1/models/<model_id>/predict \
      -H "Authorization: Bearer nxk_..." \
      -H "Content-Type: application/json" \
      -d '{"inputs": {"Input3": [[[[0.1, ...]]]]}}'

## Database migrations

Schema changes are managed by Alembic:

    nexus db upgrade                 # apply pending migrations
    nexus db current                 # show current revision
    nexus db history                 # show all migrations
    nexus db revision -m "message"   # autogenerate new migration
    nexus db stamp head              # mark existing DB as up-to-date

Migration files live in `alembic/versions/`. The engine startup warns if the DB revision is behind.

## Security features

- **API key authentication** — SHA-256 + pepper hashed, constant-time compare
- **Scope-based authorization** — `admin`, `models:read`, `models:write`, `predict`
- **Model-level ACL** — restrict a key to specific model IDs
- **Rate limiting** — token-bucket per key/IP
- **Request size limit** — default 50 MB
- **Path traversal protection** — artifacts copied into managed storage
- **Audit logging** — auth attempts + model operations in `audit_logs` table
- **CORS** — configurable via `NEXUS_CORS_ORIGINS`

## Tech stack

- Python 3.11+
- FastAPI + SQLAlchemy 2 (async) + ONNX Runtime
- SQLite for lightweight, PostgreSQL via `NEXUS_DATABASE_URL`
- Alembic migrations
- Typer CLI
- Pydantic v2 (settings, contracts)

## Project structure

    src/nexus/
      config/       settings and profiles
      common/       errors, logging
      db/           SQLAlchemy models, session, migrations helper
      contracts/    ModelContract schema (YAML + Pydantic)
      adapters/     ONNX/PyTorch/TF adapter implementations
      registry/     ModelRegistry (DB CRUD, versioning)
      security/     API key hashing, auth deps, audit
      hardware/     hardware detection (verified providers)
      core/         NexusEngine, ModelManager
      api/          FastAPI app + v1 routers + middleware
      cli/          Typer CLI

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `NEXUS_DATABASE_URL` | SQLite at `~/.nexus/nexus.db` | PostgreSQL for production |
| `NEXUS_SECRET_PEPPER` | dev default | **Change in production!** |
| `NEXUS_MAX_REQUEST_SIZE_MB` | 50 | Request body limit |
| `NEXUS_RATE_LIMIT_PER_MINUTE` | 120 | Rate limit |
| `NEXUS_RATE_LIMIT_BURST` | 30 | Token bucket burst |
| `NEXUS_CORS_ORIGINS` | `*` | Comma-separated allowed origins |
| `NEXUS_BOOTSTRAP_ADMIN_KEY` | none | Pre-seed admin key (tests/CI) |

## CLI reference

    nexus version
    nexus doctor
    nexus system-info
    nexus model register <artifact> --name <name>
    nexus model list
    nexus model inspect <id>
    nexus model remove <id>
    nexus model versions <name>
    nexus model promote <id>
    nexus model stop <id>
    nexus model restart <id>
    nexus deploy <id>
    nexus db upgrade
    nexus db current
    nexus db history
    nexus db revision -m "message"
    nexus db stamp head

## License

TBD
