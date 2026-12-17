from datetime import UTC, datetime, timedelta
from hashlib import sha256
import logging
import re
from secrets import token_urlsafe
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import User, UserSession
from .errors import AuthError
from .schemas import Credentials, Registration, SessionProfile

logger = logging.getLogger(__name__)
password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
dummy_password_hash = password_hasher.hash(token_urlsafe(32))
token_pattern = re.compile(r"[A-Za-z0-9_-]{43}")


def token_digest(token: str | None) -> str | None:
    if token is None or token_pattern.fullmatch(token) is None:
        return None
    return sha256(token.encode()).hexdigest()


def issue_session(
    db: Session, user_id: UUID, email: str, previous: str | None, lifetime: int,
) -> tuple[SessionProfile, str]:
    revoke_session(db, previous)
    token = token_urlsafe(32)
    digest = sha256(token.encode()).hexdigest()
    expiry = datetime.now(UTC) + timedelta(seconds=lifetime)
    db.add(UserSession(token_digest=digest, user_id=user_id, expires_at=expiry))
    return SessionProfile(id=user_id, email=email, expires_at=expiry), token


def register_user(
    engine: Engine, credentials: Registration, previous: str | None, lifetime: int,
) -> tuple[SessionProfile, str]:
    hashed = password_hasher.hash(credentials.password.get_secret_value())
    try:
        with Session(engine) as db, db.begin():
            user = User(email=credentials.email, password_hash=hashed)
            db.add(user)
            db.flush()
            return issue_session(db, user.id, user.email, previous, lifetime)
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_users_email":
            raise AuthError(409, "email_taken", "An account already exists for this email. Sign in instead.") from None
        raise


def login_user(
    engine: Engine, credentials: Credentials, previous: str | None, lifetime: int,
) -> tuple[SessionProfile, str]:
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == credentials.email))

    try:
        password_hasher.verify(user.password_hash if user else dummy_password_hash, credentials.password.get_secret_value())
    except VerifyMismatchError:
        raise AuthError(401, "invalid_credentials", "Email or password is incorrect.") from None
    except (InvalidHashError, VerificationError) as exc:
        logger.warning("password_verification_failed", extra={"error_type": type(exc).__name__})
        raise AuthError(503, "service_unavailable", "The service is temporarily unavailable. Try again shortly.") from None
    if user is None:
        raise AuthError(401, "invalid_credentials", "Email or password is incorrect.")

    with Session(engine) as db, db.begin():
        if password_hasher.check_needs_rehash(user.password_hash):
            reloaded = db.get(User, user.id, with_for_update=True)
            if reloaded and reloaded.password_hash == user.password_hash:
                reloaded.password_hash = password_hasher.hash(credentials.password.get_secret_value())
        return issue_session(db, user.id, user.email, previous, lifetime)


def current_profile(engine: Engine, token: str | None) -> SessionProfile:
    digest = token_digest(token)
    if digest:
        with Session(engine) as db:
            profile = db.execute(
                select(User.id, User.email, UserSession.expires_at)
                .join(UserSession, UserSession.user_id == User.id)
                .where(UserSession.token_digest == digest, UserSession.expires_at > func.now())
            ).one_or_none()
            if profile:
                return SessionProfile(id=profile.id, email=profile.email, expires_at=profile.expires_at.astimezone(UTC))
    raise AuthError(401, "session_required", "Sign in to continue.")


def revoke_session(db: Session, token: str | None) -> None:
    digest = token_digest(token)
    if digest:
        db.execute(delete(UserSession).where(UserSession.token_digest == digest))
