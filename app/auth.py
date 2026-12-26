import hashlib
import hmac
import secrets
from datetime import timedelta
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import get_db
from .models import Token, User, now

bearer = HTTPBearer(auto_error=False)


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def check_password(password, stored):
    salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User):
    token = secrets.token_urlsafe(32)
    db.add(Token(token_hash=_digest(token), user_id=user.id,
                 expires_at=now() + timedelta(days=30)))
    db.commit()
    return token


def revoke_token(db: Session, token: str):
    row = db.get(Token, _digest(token))
    if row:
        db.delete(row)
        db.commit()


def user_for_token(db: Session, token: str) -> User | None:
    """MCP will use this too."""
    q = select(User).join(Token, Token.user_id == User.id).where(
        Token.token_hash == _digest(token), Token.expires_at > now())
    return db.scalar(q)


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    user = user_for_token(db, cred.credentials) if cred else None
    if not user:
        raise HTTPException(401, "Missing or invalid token")
    return user
