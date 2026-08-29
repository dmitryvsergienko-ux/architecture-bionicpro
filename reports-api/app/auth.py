"""Проверка access-токена Keycloak и извлечение личности пользователя.

Личность берётся ТОЛЬКО из подписанного токена. Ни один параметр запроса
не может повлиять на то, чьи данные будут отданы.
"""

import logging

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from .config import settings

log = logging.getLogger(__name__)

bearer = HTTPBearer(auto_error=False)
_jwks_client = PyJWKClient(settings.jwks_url, cache_keys=True, lifespan=600)


class Principal:
    def __init__(self, claims: dict):
        self.claims = claims
        self.username: str = claims.get("preferred_username", "")
        self.subject: str = claims.get("sub", "")
        self.roles: list[str] = (claims.get("realm_access") or {}).get("roles", [])
        self.region: str = claims.get("region", "")
        self.prosthetic_ids: list[str] = claims.get("prosthetic_ids") or []

    def has_role(self, role: str) -> bool:
        return role in self.roles


def _decode(token: str) -> dict:
    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.audience,
            issuer=settings.issuer,
            options={"require": ["exp", "iat", "iss", "sub"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Токен истёк")
    except jwt.InvalidAudienceError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Токен выпущен для другого получателя")
    except jwt.InvalidIssuerError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неизвестный издатель токена")
    except jwt.PyJWTError as exc:
        log.warning("Отклонён токен: %s", exc)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Некорректный токен")


async def current_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Требуется access-токен",
            headers={"WWW-Authenticate": "Bearer"},
        )
    principal = Principal(_decode(creds.credentials))
    if not principal.username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "В токене нет preferred_username")
    request.state.username = principal.username
    return principal


async def report_reader(principal: Principal = Depends(current_principal)) -> Principal:
    """RBAC: отчёты доступны только носителям роли prothetic_user."""
    if not principal.has_role(settings.required_role):
        log.warning("Отказ по роли: %s, роли %s", principal.username, principal.roles)
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Требуется роль {settings.required_role}",
        )
    return principal
