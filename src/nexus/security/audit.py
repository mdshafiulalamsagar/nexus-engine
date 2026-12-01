"""Best-effort audit log write. Never blocks the request on failure."""

from __future__ import annotations

import logging

from nexus.db.models.audit_log import AuditLog
from nexus.db.session import session_scope

logger = logging.getLogger(__name__)


async def audit(
    *,
    actor: str | None,
    action: str,
    target: str | None = None,
    result: str,
    ip: str | None = None,
) -> None:
    try:
        async with session_scope() as s:
            s.add(
                AuditLog(
                    actor=actor, action=action, target=target, result=result, ip=ip
                )
            )
    except Exception:
        logger.exception(
            "audit.write_failed",
            extra={"action": action, "actor": actor},
        )
