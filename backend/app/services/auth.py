import os
import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import load_config
from app.models.db import User, get_session

SETTINGS = load_config("demo")
ALGORITHM = "HS256"
bearer = HTTPBearer(auto_error=False)
Database = Annotated[Session, Depends(get_session, scope="function")]


def secret_key():
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode()) < SETTINGS["minimum_secret_bytes"]:
        raise HTTPException(503, "JWT_SECRET must be configured for authentication")
    return secret


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    encoded = password.encode()
    if len(encoded) > 72:
        return False
    try:
        return bcrypt.checkpw(encoded, password_hash.encode())
    except ValueError:
        return False


DUMMY_HASH = hash_password("invalid-demo-login-placeholder")


def unauthorized():
    return HTTPException(401, "Invalid credentials or access token",
                         headers={"WWW-Authenticate": "Bearer"})


def issue_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    secret = secret_key()
    return jwt.encode({"sub": user.email, "iat": now,
                       "credential": credential_version(user, secret),
                       "exp": now + timedelta(hours=SETTINGS["token_hours"])},
                      secret, algorithm=ALGORITHM)


def credential_version(user: User, secret: str) -> str:
    return hmac.digest(secret.encode(), user.password_hash.encode(), "sha256").hex()


def current_user(database: Database, credentials: Annotated[
    HTTPAuthorizationCredentials | None, Depends(bearer)
]) -> User:
    if credentials is None:
        raise unauthorized()
    secret = secret_key()
    try:
        claims = jwt.decode(credentials.credentials, secret, algorithms=[ALGORITHM],
                            options={"require": ["sub", "iat", "exp", "credential"]})
    except jwt.InvalidTokenError:
        raise unauthorized()
    user = database.scalar(select(User).where(User.email == claims["sub"]))
    if (user is None or not isinstance(claims["credential"], str)
            or not hmac.compare_digest(claims["credential"], credential_version(user, secret))):
        raise unauthorized()
    return user


Actor = Annotated[User, Depends(current_user)]
