"""Auth BFF — единственный компонент, который видит токены Keycloak.

Браузер получает только непрозрачную сессионную cookie. Access- и refresh-токены
живут в Redis; обновление токена выполняет BFF, фронтенд о нём не знает.
"""

import base64
import hashlib
import logging
import time

import httpx
from fastapi import Cookie, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from urllib.parse import urlencode

from . import session
from .config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("auth-bff")

app = FastAPI(title="BionicPRO Auth BFF", version="1.0.0")

# SPA живёт на другом порту, поэтому нужен явный origin и credentials:
# без allow_credentials браузер не отправит сессионную cookie.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["X-CSRF-Token", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


def _pkce_pair() -> tuple[str, str]:
    verifier = session.new_id(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _set_cookie(response: Response, name: str, value: str, http_only: bool) -> None:
    response.set_cookie(
        key=name,
        value=value,
        max_age=settings.session_ttl,
        path="/",
        httponly=http_only,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _clear_cookies(response: Response) -> None:
    for name in (settings.cookie_session, settings.cookie_csrf):
        response.delete_cookie(name, path="/", secure=settings.cookie_secure,
                               samesite=settings.cookie_samesite)


@app.get("/healthz")
async def healthz():
    try:
        await session.ping()
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Redis недоступен: {exc}")
    return {"status": "ok"}


@app.get("/auth/login")
async def login():
    """Старт Authorization Code Flow с PKCE. Код вернётся на BFF, не на SPA."""
    verifier, challenge = _pkce_pair()
    state, nonce = session.new_id(), session.new_id()
    await session.save_login_state(state, {"verifier": verifier, "nonce": nonce})

    params = {
        "client_id": settings.client_id,
        "response_type": "code",
        "scope": settings.scope,
        "redirect_uri": settings.redirect_uri,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return RedirectResponse(f"{settings.authorize_endpoint}?{urlencode(params)}", status_code=302)


@app.get("/auth/callback")
async def callback(code: str | None = None, state: str | None = None,
                   error: str | None = None, error_description: str | None = None):
    if error:
        log.warning("Keycloak вернул ошибку: %s %s", error, error_description)
        return RedirectResponse(f"{settings.frontend_url}/?auth_error={error}", status_code=302)
    if not code or not state:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Отсутствует code или state")

    saved = await session.pop_login_state(state)
    if saved is None:
        # Неизвестный state — либо истёк, либо подделка. Код не обмениваем.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Неизвестный или истёкший state")

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            settings.token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.redirect_uri,
                "client_id": settings.client_id,
                "client_secret": settings.client_secret,
                "code_verifier": saved["verifier"],
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    if resp.status_code != 200:
        log.error("Обмен кода не удался: %s %s", resp.status_code, resp.text)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Не удалось обменять код на токен")

    tokens = resp.json()
    claims = _claims(tokens["access_token"])
    sid, csrf = session.new_id(), session.new_id()
    await session.save_session(sid, {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token", ""),
        "id_token": tokens.get("id_token", ""),
        "expires_at": time.time() + tokens.get("expires_in", 300) - 15,
        "username": claims.get("preferred_username", ""),
        "roles": (claims.get("realm_access") or {}).get("roles", []),
        "csrf": csrf,
    })

    response = RedirectResponse(settings.frontend_url, status_code=302)
    _set_cookie(response, settings.cookie_session, sid, http_only=True)
    _set_cookie(response, settings.cookie_csrf, csrf, http_only=False)
    log.info("Сессия открыта для %s", claims.get("preferred_username"))
    return response


def _claims(token: str) -> dict:
    """Разбор payload без проверки подписи: подпись проверяет reports-api.

    BFF получил токен напрямую от Keycloak по TLS-каналу back-channel,
    здесь нужны только имя пользователя и роли для отрисовки интерфейса.
    """
    import json

    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))


async def _require_session(sid: str | None) -> tuple[str, dict]:
    if not sid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Нет сессии")
    data = await session.load_session(sid)
    if data is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия истекла")
    return sid, data


async def _fresh_access_token(sid: str, data: dict) -> str:
    """Обновление access-токена по refresh-токену. Фронтенд в этом не участвует."""
    if data["expires_at"] > time.time():
        return data["access_token"]
    if not data.get("refresh_token"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия истекла")

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            settings.token_endpoint,
            data={
                "grant_type": "refresh_token",
                "refresh_token": data["refresh_token"],
                "client_id": settings.client_id,
                "client_secret": settings.client_secret,
            },
        )
    if resp.status_code != 200:
        await session.drop_session(sid)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Не удалось обновить сессию")

    tokens = resp.json()
    data["access_token"] = tokens["access_token"]
    data["refresh_token"] = tokens.get("refresh_token", data["refresh_token"])
    data["expires_at"] = time.time() + tokens.get("expires_in", 300) - 15
    await session.save_session(sid, data)
    log.info("Access-токен обновлён для %s", data.get("username"))
    return data["access_token"]


@app.get("/auth/session")
async def whoami(bp_session: str | None = Cookie(default=None, alias=settings.cookie_session)):
    if not bp_session:
        return JSONResponse({"authenticated": False})
    data = await session.load_session(bp_session)
    if data is None:
        return JSONResponse({"authenticated": False})
    # Ни access-, ни refresh-токен наружу не отдаются.
    return {"authenticated": True, "username": data["username"], "roles": data["roles"]}


@app.post("/auth/logout")
async def logout(bp_session: str | None = Cookie(default=None, alias=settings.cookie_session)):
    id_token = ""
    if bp_session:
        data = await session.load_session(bp_session)
        if data:
            id_token = data.get("id_token", "")
        await session.drop_session(bp_session)

    params = {"post_logout_redirect_uri": settings.frontend_url}
    if id_token:
        params["id_token_hint"] = id_token
    body = {"logout_url": f"{settings.logout_endpoint}?{urlencode(params)}"}
    response = JSONResponse(body)
    _clear_cookies(response)
    return response


@app.get("/api/reports")
async def proxy_report(
    request: Request,
    bp_session: str | None = Cookie(default=None, alias=settings.cookie_session),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
):
    """Проксирование в reports-api с подстановкой Bearer-токена."""
    sid, data = await _require_session(bp_session)
    if not x_csrf_token or x_csrf_token != data.get("csrf"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Неверный CSRF-токен")

    token = await _fresh_access_token(sid, data)
    params = dict(request.query_params)

    async with httpx.AsyncClient(timeout=30) as client:
        upstream = await client.get(
            f"{settings.reports_api_url}/reports",
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )

    passthrough = {
        k: v for k, v in upstream.headers.items()
        if k.lower() in ("content-type", "content-disposition")
    }
    return Response(content=upstream.content, status_code=upstream.status_code,
                    headers=passthrough)
