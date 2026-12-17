from hashlib import sha256
from time import time

from sqlalchemy import Engine, case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import AuthRateLimit
from .errors import AuthError

PEER_LIMITS = {"register": 12, "login": 60, "logout": 60}
ACCOUNT_LOGIN_LIMIT = 10


def enforce_rate_limit(engine: Engine, window: int, action: str, peer: str, *, email: str | None = None) -> None:
    limits = [("peer:" + peer, PEER_LIMITS[action])]
    if action == "login" and email is not None:
        limits.append(("account:" + email, ACCOUNT_LOGIN_LIMIT))
    enforce_limits(engine, window, action, limits)


def enforce_limits(engine: Engine, window: int, action: str, limits: list[tuple[str, int]]) -> None:
    now = int(time())
    expires = now - now % window + window
    blocked = False
    with Session(engine) as db, db.begin():
        for identity, limit in limits:
            key = sha256(f"{action}:{identity}".encode()).hexdigest()
            expired = AuthRateLimit.expires_at <= now
            statement = (
                insert(AuthRateLimit)
                .values(key=key, hits=1, expires_at=expires)
                .on_conflict_do_update(
                    index_elements=[AuthRateLimit.key],
                    set_={
                        "hits": case((expired, 1), else_=AuthRateLimit.hits + 1),
                        "expires_at": case((expired, expires), else_=AuthRateLimit.expires_at),
                    },
                    where=or_(expired, AuthRateLimit.hits < limit),
                )
                .returning(AuthRateLimit.key)
            )
            if db.execute(statement).scalar_one_or_none() is None:
                blocked = True
                break

        stale = (
            select(AuthRateLimit.key)
            .where(AuthRateLimit.expires_at <= now)
            .order_by(AuthRateLimit.expires_at)
            .limit(32)
            .with_for_update(skip_locked=True)
        )
        db.execute(delete(AuthRateLimit).where(AuthRateLimit.key.in_(stale)))

    if blocked:
        raise AuthError(429, "rate_limited", "Too many attempts. Try again later.", retry_after=expires - now)
