"""Social media OAuth and credentials management endpoints.

LinkedIn OAuth 2.0 flow:
  1. GET  /api/social/linkedin/connect  → redirects to LinkedIn auth page
  2. GET  /api/social/linkedin/callback → exchanges code for token, saves to .env

Instagram (Meta) OAuth 2.0 flow:
  1. GET  /api/social/instagram/connect  → redirects to Meta auth page
  2. GET  /api/social/instagram/callback → exchanges code for token, saves to .env

Manual credential entry (no OAuth):
  POST /api/social/credentials  → save token + URN/account-id directly

GET  /api/social/status  → which platforms are connected
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, JSONResponse
from pydantic import BaseModel

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
_SRC  = os.path.join(_ROOT, "src")
for _p in (_ROOT, _SRC):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from contentos.settings import env_str, PROJECT_ROOT

router = APIRouter(prefix="/api/social", tags=["social"])

ENV_PATH = PROJECT_ROOT / ".env"
FRONTEND_ORIGIN = "http://localhost:5173"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _read_env() -> dict[str, str]:
    """Read the .env file as a plain dict."""
    if not ENV_PATH.is_file():
        return {}
    result = {}
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        result[key.strip()] = val.strip()
    return result


def _write_env_key(key: str, value: str) -> None:
    """Update or append a single key in the .env file."""
    if not ENV_PATH.is_file():
        ENV_PATH.write_text(f"{key}={value}\n", encoding="utf-8")
        return
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines(keepends=True)
    found = False
    new_lines = []
    for line in lines:
        if line.startswith(f"{key}=") or line.startswith(f"{key} ="):
            new_lines.append(f"{key}={value}\n")
            found = True
        else:
            new_lines.append(line)
    if not found:
        new_lines.append(f"{key}={value}\n")
    ENV_PATH.write_text("".join(new_lines), encoding="utf-8")
    # Reload into the current process
    os.environ[key] = value


def _get(key: str) -> str:
    return os.environ.get(key) or env_str(key) or ""


# ---------------------------------------------------------------------------
# Status endpoint
# ---------------------------------------------------------------------------

@router.get("/status")
async def social_status():
    """Return which platforms have credentials and are ready to post."""
    from contentos.publishing.social import credentials_status
    publish_mode = _get("PUBLISH_MODE") or "mock"
    status = credentials_status()
    return {
        "publish_mode": publish_mode,
        "linkedin":  status["linkedin"],
        "instagram": status["instagram"],
        "note": (
            "Set PUBLISH_MODE=live in .env to enable real posting after connecting."
            if publish_mode != "live"
            else "Live publishing is active."
        ),
    }


# ---------------------------------------------------------------------------
# Manual credential entry (token paste — fastest for a demo)
# ---------------------------------------------------------------------------

class CredentialInput(BaseModel):
    platform: str            # "linkedin" | "instagram"
    access_token: str
    person_urn: str = ""     # LinkedIn only: urn:li:person:XXXX
    account_id: str = ""     # Instagram only: numeric business account id
    enable_live: bool = False


@router.post("/credentials")
async def save_credentials(creds: CredentialInput):
    """Save social credentials directly to .env and optionally enable live mode."""
    platform = creds.platform.lower()
    if platform not in {"linkedin", "instagram"}:
        raise HTTPException(400, "platform must be linkedin or instagram")
    if not creds.access_token.strip():
        raise HTTPException(400, "access_token is required")

    if platform == "linkedin":
        if not creds.person_urn.strip():
            raise HTTPException(400, "person_urn is required for LinkedIn (urn:li:person:XXXX)")
        _write_env_key("LINKEDIN_ACCESS_TOKEN", creds.access_token.strip())
        _write_env_key("LINKEDIN_PERSON_URN", creds.person_urn.strip())

    elif platform == "instagram":
        if not creds.account_id.strip():
            raise HTTPException(400, "account_id (Instagram Business Account ID) is required")
        _write_env_key("INSTAGRAM_ACCESS_TOKEN", creds.access_token.strip())
        _write_env_key("INSTAGRAM_BUSINESS_ACCOUNT_ID", creds.account_id.strip())

    if creds.enable_live:
        _write_env_key("PUBLISH_MODE", "live")

    from contentos.publishing.social import credentials_status
    return {
        "ok": True,
        "platform": platform,
        "status": credentials_status()[platform],
        "publish_mode": _get("PUBLISH_MODE") or "mock",
    }


# ---------------------------------------------------------------------------
# LinkedIn OAuth 2.0
# ---------------------------------------------------------------------------

LI_AUTH_URL   = "https://www.linkedin.com/oauth/v2/authorization"
LI_TOKEN_URL  = "https://www.linkedin.com/oauth/v2/accessToken"
LI_ME_URL     = "https://api.linkedin.com/v2/me"
LI_REDIRECT   = "http://localhost:8000/api/social/linkedin/callback"


@router.get("/linkedin/connect")
async def linkedin_connect():
    """Redirect the browser to LinkedIn's OAuth authorization page."""
    client_id = _get("LINKEDIN_CLIENT_ID")
    if not client_id:
        raise HTTPException(
            400,
            "LINKEDIN_CLIENT_ID is not set in .env. "
            "Create a LinkedIn Developer app at https://developer.linkedin.com "
            "and add the client ID and secret to .env."
        )
    params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": LI_REDIRECT,
        "scope": "openid profile w_member_social",
        "state": "contentos-linkedin",
    })
    return RedirectResponse(f"{LI_AUTH_URL}?{params}")


@router.get("/linkedin/callback")
async def linkedin_callback(code: str = "", error: str = "", state: str = ""):
    """Exchange the LinkedIn auth code for an access token and save to .env."""
    if error:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=linkedin_{error}")
    if not code:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=linkedin_no_code")

    client_id     = _get("LINKEDIN_CLIENT_ID")
    client_secret = _get("LINKEDIN_CLIENT_SECRET")
    if not client_id or not client_secret:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=linkedin_no_app_credentials")

    # Exchange code for token
    token_data = urllib.parse.urlencode({
        "grant_type":    "authorization_code",
        "code":          code,
        "redirect_uri":  LI_REDIRECT,
        "client_id":     client_id,
        "client_secret": client_secret,
    }).encode("utf-8")
    req = urllib.request.Request(LI_TOKEN_URL, data=token_data, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        token_json = json.loads(resp.read().decode("utf-8"))

    access_token = token_json.get("access_token", "")
    if not access_token:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=linkedin_no_token")

    # Fetch the person URN
    me_req = urllib.request.Request(
        LI_ME_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "X-Restli-Protocol-Version": "2.0.0",
        },
    )
    with urllib.request.urlopen(me_req, timeout=20) as resp:
        me_json = json.loads(resp.read().decode("utf-8"))

    person_id  = me_json.get("id", "")
    person_urn = f"urn:li:person:{person_id}" if person_id else ""

    _write_env_key("LINKEDIN_ACCESS_TOKEN", access_token)
    if person_urn:
        _write_env_key("LINKEDIN_PERSON_URN", person_urn)

    return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?connected=linkedin")


# ---------------------------------------------------------------------------
# Instagram OAuth 2.0 (Meta)
# ---------------------------------------------------------------------------

META_AUTH_URL   = "https://www.facebook.com/v19.0/dialog/oauth"
META_TOKEN_URL  = "https://graph.facebook.com/v19.0/oauth/access_token"
META_ME_URL     = "https://graph.facebook.com/v19.0/me/accounts"
IG_REDIRECT     = "http://localhost:8000/api/social/instagram/callback"


@router.get("/instagram/connect")
async def instagram_connect():
    """Redirect to Meta's OAuth authorization page."""
    app_id = _get("META_APP_ID")
    if not app_id:
        raise HTTPException(
            400,
            "META_APP_ID is not set in .env. "
            "Create a Meta Developer app at https://developers.facebook.com "
            "and add META_APP_ID and META_APP_SECRET to .env."
        )
    params = urllib.parse.urlencode({
        "client_id":     app_id,
        "redirect_uri":  IG_REDIRECT,
        "scope":         "instagram_basic,instagram_content_publish,pages_read_engagement",
        "response_type": "code",
        "state":         "contentos-instagram",
    })
    return RedirectResponse(f"{META_AUTH_URL}?{params}")


@router.get("/instagram/callback")
async def instagram_callback(code: str = "", error: str = "", state: str = ""):
    """Exchange the Meta auth code for a token and save Instagram credentials."""
    if error:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=instagram_{error}")
    if not code:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=instagram_no_code")

    app_id     = _get("META_APP_ID")
    app_secret = _get("META_APP_SECRET")

    # Exchange code for short-lived token
    params = urllib.parse.urlencode({
        "client_id":     app_id,
        "client_secret": app_secret,
        "redirect_uri":  IG_REDIRECT,
        "code":          code,
    })
    req = urllib.request.Request(f"{META_TOKEN_URL}?{params}", method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        token_json = json.loads(resp.read().decode("utf-8"))

    short_token = token_json.get("access_token", "")
    if not short_token:
        return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?error=instagram_no_token")

    # Exchange for long-lived token
    ll_params = urllib.parse.urlencode({
        "grant_type":        "fb_exchange_token",
        "client_id":         app_id,
        "client_secret":     app_secret,
        "fb_exchange_token": short_token,
    })
    ll_req = urllib.request.Request(f"{META_TOKEN_URL}?{ll_params}", method="GET")
    with urllib.request.urlopen(ll_req, timeout=20) as resp:
        ll_json = json.loads(resp.read().decode("utf-8"))
    long_token = ll_json.get("access_token", short_token)

    # Get the Instagram Business Account ID
    me_req = urllib.request.Request(
        f"{META_ME_URL}?access_token={long_token}&fields=instagram_business_account",
        method="GET",
    )
    with urllib.request.urlopen(me_req, timeout=20) as resp:
        pages = json.loads(resp.read().decode("utf-8"))

    ig_account_id = ""
    for page in (pages.get("data") or []):
        ig_account_id = (page.get("instagram_business_account") or {}).get("id", "")
        if ig_account_id:
            break

    _write_env_key("INSTAGRAM_ACCESS_TOKEN", long_token)
    if ig_account_id:
        _write_env_key("INSTAGRAM_BUSINESS_ACCOUNT_ID", ig_account_id)

    return RedirectResponse(f"{FRONTEND_ORIGIN}/settings?connected=instagram")


# ---------------------------------------------------------------------------
# Enable / disable live mode
# ---------------------------------------------------------------------------

class ModeInput(BaseModel):
    mode: str  # "mock" | "live" | "export"


@router.post("/mode")
async def set_publish_mode(body: ModeInput):
    """Switch PUBLISH_MODE in .env."""
    if body.mode not in {"mock", "live", "export"}:
        raise HTTPException(400, "mode must be mock, live, or export")
    _write_env_key("PUBLISH_MODE", body.mode)
    return {"ok": True, "publish_mode": body.mode}
