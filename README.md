# NEXUS Engine

Universal self-hosted AI model deployment and inference platform.

**Philosophy:** Train your model. Deploy with one command. Get a secure API. No backend development required.

## Status

| Phase | Feature | Status |
|---|---|---|
| 1 | Foundation (config, logging, DB, health, CLI skeleton) | Done |
| 2A | Model Contract + ONNX Adapter | Done |
| 2B | Model Registry + Model Manager (DB persistence) | Done |
| 2C | Auto REST API + CLI commands | Done |
| 3 | Security (auth, rate limit, audit) | Planned |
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
    pytest -v           # 40 tests should pass

    # Run server
    uvicorn nexus.api.app:app --reload
    # Visit http://127.0.0.1:8000/docs

## Example workflow

    # Register a model
    nexus model register ~/models/mnist.onnx --name mnist

    # Deploy it (server must be running)
    nexus deploy <model_id>

    # Predict
    curl -X POST http://127.0.0.1:8000/api/v1/models/<model_id>/predict \
      -H "Content-Type: application/json" \
      -d '{"inputs": {"Input3": [[[[0.1, ...]]]]}}'

## Tech stack

- Python 3.11+
- FastAPI + SQLAlchemy (async) + ONNX Runtime
- SQLite for lightweight, PostgreSQL override via `NEXUS_DATABASE_URL`
- Typer CLI

## Project structure

    src/nexus/
      config/       settings and profiles
      common/       errors, logging
      db/           SQLAlchemy models, session
      contracts/    ModelContract schema
      adapters/     ONNX/PyTorch/TF adapter implementations
      registry/     ModelRegistry (DB CRUD)
      core/         NexusEngine, ModelManager
      api/          FastAPI app + v1 routers
      cli/          Typer CLI

## License

TBD
