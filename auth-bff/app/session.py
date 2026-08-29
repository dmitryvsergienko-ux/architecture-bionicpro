"""Серверные сессии в Redis.

Здесь и только здесь лежат токены, полученные от Keycloak. В браузер уходит
непрозрачный идентификатор сессии, по которому токен восстановить нельзя.
"""

import json
import secrets

import redis.asyncio as aioredis

from .config import settings

_redis = aioredis.from_url(settings.redis_url, decode_responses=True)

SESSION_PREFIX = "sess:"
LOGIN_PREFIX = "login:"


def new_id(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


async def ping() -> None:
    await _redis.ping()


async def save_login_state(state: str, payload: dict) -> None:
    await _redis.setex(LOGIN_PREFIX + state, settings.login_ttl, json.dumps(payload))


async def pop_login_state(state: str) -> dict | None:
    key = LOGIN_PREFIX + state
    raw = await _redis.get(key)
    if raw is None:
        return None
    # Состояние одноразовое: повторный обмен того же кода недопустим.
    await _redis.delete(key)
    return json.loads(raw)


async def save_session(sid: str, payload: dict) -> None:
    await _redis.setex(SESSION_PREFIX + sid, settings.session_ttl, json.dumps(payload))


async def load_session(sid: str) -> dict | None:
    raw = await _redis.get(SESSION_PREFIX + sid)
    return json.loads(raw) if raw else None


async def drop_session(sid: str) -> None:
    await _redis.delete(SESSION_PREFIX + sid)
