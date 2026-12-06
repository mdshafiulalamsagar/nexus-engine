cd ~/nexus-engine
cat > README.md << 'MDEND'
# NEXUS Engine

Universal self-hosted AI model deployment and inference platform.

**Philosophy:** Train your model. Deploy with one command. Get a secure API. No backend development required.

## Status

| Phase | Feature | Status |
|---|---|---|
| 1 | Foundation (config, logging, DB, health, CLI skeleton) | ✅ Done |
| 2A | Model Contract + ONNX Adapter | ✅ Done |
| 2B | Model Registry + Model Manager (DB persistence) | ✅ Done |
| 2C | Auto REST API + CLI commands | ✅ Done |
| 3A | API key auth, scopes, audit log, bootstrap admin key | ✅ Done |
| 3B | Request size limit, rate limiting, CORS, path traversal fix | ✅ Done |
| 3C | Multipart upload, model-level ACL, TLS docs | ✅ Done |
| 4 | Multi-model, versions, Alembic migrations | Planned |
| 5 | Hardware detection (CPU/GPU/NPU verified) | Planned |
| 6 | PyTorch + TensorFlow adapters | Planned |
| 7 | Monitoring (Prometheus metrics) | Planned |
| 8 | Dashboard (React) | Planned |
| 9 | Edge deployment (ARM64, Docker, RKNN) | Planned |
| 10 | Production hardening | Planned |

## Quick start

    python3.11 -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev,onnx]"

    # Verify
    nexus doctor
    pytest -q          # 55+ tests should pass

    # Run server (first run creates ~/.nexus/admin.key)
    uvicorn nexus.api.app:app --reload
    # Visit http://127.0.0.1:8000/docs

## Authentication

All `/api/v1/models/*` endpoints require a Bearer token:

    Authorization: Bearer nxk_<prefix>_<secret>

- **Bootstrap admin key** — auto-created at `~/.nexus/admin.key` on first server start
- **Create scoped keys** — `POST /api/v1/admin/keys` (admin scope required)
- **Scopes** — `admin`, `models:read`, `models:write`, `predict`

### Example: create a read-only key

    ADMIN=$(cat ~/.nexus/admin.key)

    curl -X POST http://127.0.0.1:8000/api/v1/admin/keys \
      -H "Authorization: Bearer $ADMIN" \
      -H "Content-Type: application/json" \
      -d '{"name":"frontend","scopes":["models:read","predict"]}'

## Example workflow

    # Register a model (copied into managed storage: ~/.nexus/models/)
    nexus model register ~/models/mnist.onnx --name mnist

    # Deploy it (server must be running)
    nexus deploy <model_id>

    # Predict (requires predict scope)
    curl -X POST http://127.0.0.1:8000/api/v1/models/<model_id>/predict \
      -H "Authorization: Bearer nxk_..." \
      -H "Content-Type: application/json" \
      -d '{"inputs": {"Input3": [[[[0.1, ...]]]]}}'

## Security features (Phase 3)

- **API key authentication** — SHA-256 + pepper hashed, constant-time compare
- **Scope-based authorization** — per-key granular permissions
- **Rate limiting** — token-bucket per key/IP, configurable via `NEXUS_RATE_LIMIT_*`
- **Request size limit** — default 50 MB, configurable via `NEXUS_MAX_REQUEST_SIZE_MB`
- **Path traversal protection** — model artifacts copied into managed storage (`~/.nexus/models/`)
- **Audit logging** — auth attempts + model operations written to `audit_logs` table
- **CORS** — configurable via `NEXUS_CORS_ORIGINS`

## Tech stack

- Python 3.11+
- FastAPI + SQLAlchemy (async) + ONNX Runtime
- SQLite for lightweight, PostgreSQL override via `NEXUS_DATABASE_URL`
- Typer CLI
- Pydantic v2 (settings, contracts)

## Project structure

    src/nexus/
      config/       settings and profiles
      common/       errors, logging
      db/           SQLAlchemy models (Model, ApiKey, AuditLog), session
      contracts/    ModelContract schema (YAML + Pydantic)
      adapters/     ONNX/PyTorch/TF adapter implementations
      registry/     ModelRegistry (DB CRUD)
      security/     API key hashing, auth dependencies, audit log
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

## License

TBD
MDEND