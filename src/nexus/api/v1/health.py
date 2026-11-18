import time

from fastapi import APIRouter
from sqlalchemy import text

from nexus.core.engine import EngineState, get_engine_instance
from nexus.db.session import session_scope

router = APIRouter(tags=["health"])
_START_TS = time.time()


@router.get("/health")
async def health():
    return {
        "status": "ok",
        "state": get_engine_instance().state.value,
        "uptime_s": round(time.time() - _START_TS, 1),
    }


@router.get("/ready")
async def ready():
    try:
        async with session_scope() as s:
            await s.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    ready_state = get_engine_instance().state == EngineState.READY
    return {"ready": ready_state and db_ok, "db": db_ok}