"""GitHub OAuth login and signed, short-lived API sessions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.core.config import settings

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
ACCESS_COOKIE = "devpilot_access"
STATE_COOKIE = "devpilot_oauth_state"
VERIFIER_COOKIE = "devpilot_oauth_verifier"
CSRF_COOKIE = "devpilot_csrf"


def verify_access_token(token: str) -> dict:
    if not settings.auth_jwt_secret:
        raise ValueError("API authentication is not configured")
    return jwt.decode(
        token,
        settings.auth_jwt_secret,
        algorithms=["HS256"],
        issuer=settings.auth_jwt_issuer,
        audience=settings.auth_jwt_audience,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


def token_from_request(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return request.cookies.get(ACCESS_COOKIE)


def _cookie_options() -> dict:
    return {
        "httponly": True,
        "secure": settings.auth_cookie_secure,
        "samesite": "lax",
        "path": "/",
    }


@router.get("/github/start")
def github_login_start():
    if not settings.github_oauth_client_id:
        raise HTTPException(status_code=503, detail="GitHub OAuth client is not configured")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    params = urlencode({
        "client_id": settings.github_oauth_client_id,
        "redirect_uri": settings.github_oauth_callback_url,
        "scope": "read:user user:email",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    response = RedirectResponse(f"https://github.com/login/oauth/authorize?{params}", status_code=302)
    response.set_cookie(STATE_COOKIE, state, max_age=600, **_cookie_options())
    response.set_cookie(VERIFIER_COOKIE, verifier, max_age=600, **_cookie_options())
    return response


@router.get("/github/callback")
def github_login_callback(request: Request, code: str, state: str):
    state_cookie = request.cookies.get(STATE_COOKIE, "")
    verifier = request.cookies.get(VERIFIER_COOKIE, "")
    if not state_cookie or not verifier or not hmac.compare_digest(state_cookie, state):
        raise HTTPException(status_code=400, detail="OAuth state validation failed")
    if not settings.github_oauth_client_id or not settings.github_oauth_client_secret:
        raise HTTPException(status_code=503, detail="GitHub OAuth client is not configured")

    try:
        with httpx.Client(timeout=httpx.Timeout(15), follow_redirects=False) as client:
            token_response = client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                json={
                    "client_id": settings.github_oauth_client_id,
                    "client_secret": settings.github_oauth_client_secret,
                    "code": code,
                    "redirect_uri": settings.github_oauth_callback_url,
                    "code_verifier": verifier,
                },
            )
            token_response.raise_for_status()
            provider_token = token_response.json().get("access_token")
            if not provider_token:
                raise ValueError("GitHub OAuth did not return an access token")
            profile_response = client.get(
                "https://api.github.com/user",
                headers={"Authorization": f"Bearer {provider_token}", "Accept": "application/vnd.github+json"},
            )
            profile_response.raise_for_status()
            profile = profile_response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="GitHub OAuth exchange failed") from exc

    now = int(time.time())
    claims = {
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
        "sub": str(profile["id"]),
        "login": profile.get("login", ""),
        "email": profile.get("email"),
        "iat": now,
        "exp": now + 3600,
    }
    session_token = jwt.encode(claims, settings.auth_jwt_secret, algorithm="HS256")
    csrf_token = secrets.token_urlsafe(32)
    response = RedirectResponse(f"{settings.frontend_url.rstrip('/')}/auth/callback", status_code=303)
    response.set_cookie(ACCESS_COOKIE, session_token, max_age=3600, **_cookie_options())
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=3600,
        httponly=False,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    response.delete_cookie(STATE_COOKIE, path="/")
    response.delete_cookie(VERIFIER_COOKIE, path="/")
    return response


@router.get("/me")
def current_identity(request: Request):
    token = token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = verify_access_token(token)
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session") from exc
    return {
        "id": claims["sub"],
        "login": claims.get("login"),
        "email": claims.get("email"),
        "expires_at": claims["exp"],
    }


@router.post("/logout")
def logout():
    response = RedirectResponse(f"{settings.frontend_url.rstrip('/')}/", status_code=303)
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response
