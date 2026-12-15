"""Real social-media senders for LinkedIn and Instagram.

Both senders read credentials from environment variables only — never from
model arguments, never from the browser.  They are injected into
``live_adapter`` by the server; the model and the guard never call them
directly.

LinkedIn
────────
Uses the LinkedIn REST API v2 (UGC Posts endpoint).
Requires:
  LINKEDIN_ACCESS_TOKEN   — OAuth 2.0 user token with w_member_social scope
  LINKEDIN_PERSON_URN     — urn:li:person:<id>  (from /v2/me after OAuth)

Instagram
─────────
Uses the Instagram Graph API (Meta).
Requires:
  INSTAGRAM_ACCESS_TOKEN          — long-lived user/page access token
  INSTAGRAM_BUSINESS_ACCOUNT_ID   — numeric Instagram Business account ID

Both platforms require a single-image post.  Carousel and video are
extensions (B22) and are not implemented here.
"""
from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Any, Mapping

from contentos.settings import env_str


# ---------------------------------------------------------------------------
# LinkedIn
# ---------------------------------------------------------------------------

LINKEDIN_API = "https://api.linkedin.com/v2"


def _linkedin_credentials() -> tuple[str, str]:
    token = env_str("LINKEDIN_ACCESS_TOKEN") or ""
    urn   = env_str("LINKEDIN_PERSON_URN") or ""
    if not token:
        raise RuntimeError(
            "LINKEDIN_ACCESS_TOKEN is not set. "
            "Complete the LinkedIn OAuth flow in Settings first."
        )
    if not urn:
        raise RuntimeError(
            "LINKEDIN_PERSON_URN is not set. "
            "Complete the LinkedIn OAuth flow in Settings first."
        )
    return token, urn


def _linkedin_upload_image(token: str, author_urn: str, image_path: str) -> str:
    """Upload an image to LinkedIn and return its asset URN."""
    import urllib.request

    # Step 1 — register the upload
    register_url = f"{LINKEDIN_API}/assets?action=registerUpload"
    register_body = json.dumps({
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
            "owner": author_urn,
            "serviceRelationships": [{
                "relationshipType": "OWNER",
                "identifier": "urn:li:userGeneratedContent",
            }],
        }
    }).encode("utf-8")
    req = urllib.request.Request(
        register_url,
        data=register_body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        reg_data = json.loads(resp.read().decode("utf-8"))

    upload_url   = reg_data["value"]["uploadMechanism"]["com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"]["uploadUrl"]
    asset_urn    = reg_data["value"]["asset"]

    # Step 2 — upload the bytes
    mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
    image_bytes = Path(image_path).read_bytes()
    upload_req = urllib.request.Request(
        upload_url,
        data=image_bytes,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": mime,
        },
        method="PUT",
    )
    with urllib.request.urlopen(upload_req, timeout=60):
        pass  # 201 Created — no body

    return asset_urn


def linkedin_sender(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Post a single-image LinkedIn update and return the receipt."""
    import urllib.request

    token, author_urn = _linkedin_credentials()
    platform  = str(payload.get("platform") or "linkedin")
    body      = str(payload.get("body") or "")
    cta       = str(payload.get("cta") or "")
    hashtags  = [str(h) for h in (payload.get("hashtags") or [])]
    alt_text  = str(payload.get("alt_text") or "")
    asset_path = str(payload.get("asset_path") or "")

    # Compose the full post text
    text_parts = [body]
    if cta:
        text_parts.append(cta)
    if hashtags:
        text_parts.append(" ".join(hashtags))
    full_text = "\n\n".join(p for p in text_parts if p)

    # Build the post body — image or text-only
    if asset_path and Path(asset_path).is_file():
        asset_urn = _linkedin_upload_image(token, author_urn, asset_path)
        post_body: dict = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": full_text},
                    "shareMediaCategory": "IMAGE",
                    "media": [{
                        "status": "READY",
                        "description": {"text": alt_text or "Content image"},
                        "media": asset_urn,
                        "title": {"text": ""},
                    }],
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            },
        }
    else:
        post_body = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": full_text},
                    "shareMediaCategory": "NONE",
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            },
        }

    req = urllib.request.Request(
        f"{LINKEDIN_API}/ugcPosts",
        data=json.dumps(post_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        post_id = resp.headers.get("x-restli-id") or resp.headers.get("X-RestLi-Id") or ""
        return {
            "status": "published",
            "receipt": f"linkedin:{post_id}",
            "error": None,
        }


# ---------------------------------------------------------------------------
# Instagram (Meta Graph API)
# ---------------------------------------------------------------------------

INSTAGRAM_API = "https://graph.facebook.com/v19.0"


def _instagram_credentials() -> tuple[str, str]:
    token      = env_str("INSTAGRAM_ACCESS_TOKEN") or ""
    account_id = env_str("INSTAGRAM_BUSINESS_ACCOUNT_ID") or ""
    if not token:
        raise RuntimeError(
            "INSTAGRAM_ACCESS_TOKEN is not set. "
            "Complete the Instagram OAuth flow in Settings first."
        )
    if not account_id:
        raise RuntimeError(
            "INSTAGRAM_BUSINESS_ACCOUNT_ID is not set. "
            "Complete the Instagram OAuth flow in Settings first."
        )
    return token, account_id


def instagram_sender(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Post a single-image Instagram feed post and return the receipt.

    Instagram Graph API requires the image to be publicly accessible via URL.
    If the asset is a local file, we use a local HTTP trick: the server must
    be accessible from Meta's crawler, or the user must provide a public URL.

    For the semester demo, the asset_path is used directly if it starts with
    http, otherwise we raise a clear error asking for a public URL.
    """
    import urllib.request
    import urllib.parse

    token, account_id = _instagram_credentials()

    body     = str(payload.get("body") or "")
    cta      = str(payload.get("cta") or "")
    hashtags = [str(h) for h in (payload.get("hashtags") or [])]
    asset_path = str(payload.get("asset_path") or "")

    # Caption
    text_parts = [body]
    if cta:
        text_parts.append(cta)
    if hashtags:
        text_parts.append(" ".join(hashtags))
    caption = "\n\n".join(p for p in text_parts if p)

    # Instagram requires a public image URL
    image_url = str(payload.get("image_url") or asset_path)
    if not image_url.startswith("http"):
        raise RuntimeError(
            "Instagram requires a publicly accessible image URL. "
            "Set image_url in the payload or host the asset at a public URL "
            "(e.g. ngrok tunnel or cloud storage) and set INSTAGRAM_IMAGE_URL."
        )

    # Step 1 — create the media container
    create_params = urllib.parse.urlencode({
        "image_url": image_url,
        "caption": caption,
        "access_token": token,
    })
    create_req = urllib.request.Request(
        f"{INSTAGRAM_API}/{account_id}/media",
        data=create_params.encode("utf-8"),
        method="POST",
    )
    with urllib.request.urlopen(create_req, timeout=30) as resp:
        container = json.loads(resp.read().decode("utf-8"))
    container_id = container.get("id")
    if not container_id:
        raise RuntimeError(f"Instagram media container creation failed: {container}")

    # Step 2 — publish the container
    publish_params = urllib.parse.urlencode({
        "creation_id": container_id,
        "access_token": token,
    })
    publish_req = urllib.request.Request(
        f"{INSTAGRAM_API}/{account_id}/media_publish",
        data=publish_params.encode("utf-8"),
        method="POST",
    )
    with urllib.request.urlopen(publish_req, timeout=30) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    post_id = result.get("id", "")
    return {
        "status": "published",
        "receipt": f"instagram:{post_id}",
        "error": None,
    }


# ---------------------------------------------------------------------------
# Factory — build the right sender from env
# ---------------------------------------------------------------------------

def build_live_sender(platform: str) -> Any:
    """Return the sender function for the given platform.

    Called by the server when PUBLISH_MODE=live and credentials are present.
    Raises RuntimeError with a human-readable message if credentials are missing.
    """
    p = platform.lower()
    if p == "linkedin":
        # Validate that credentials are present before returning
        _linkedin_credentials()
        return linkedin_sender
    if p == "instagram":
        _instagram_credentials()
        return instagram_sender
    raise RuntimeError(
        f"No live sender configured for platform {platform!r}. "
        "Supported: linkedin, instagram"
    )


def credentials_status() -> dict[str, dict]:
    """Return which platforms have credentials configured."""
    li_token = bool(env_str("LINKEDIN_ACCESS_TOKEN"))
    li_urn   = bool(env_str("LINKEDIN_PERSON_URN"))
    ig_token = bool(env_str("INSTAGRAM_ACCESS_TOKEN"))
    ig_id    = bool(env_str("INSTAGRAM_BUSINESS_ACCOUNT_ID"))
    return {
        "linkedin": {
            "ready":   li_token and li_urn,
            "token":   li_token,
            "urn":     li_urn,
            "missing": [k for k, v in {"LINKEDIN_ACCESS_TOKEN": li_token, "LINKEDIN_PERSON_URN": li_urn}.items() if not v],
        },
        "instagram": {
            "ready":   ig_token and ig_id,
            "token":   ig_token,
            "account": ig_id,
            "missing": [k for k, v in {"INSTAGRAM_ACCESS_TOKEN": ig_token, "INSTAGRAM_BUSINESS_ACCOUNT_ID": ig_id}.items() if not v],
        },
    }


__all__ = [
    "build_live_sender",
    "credentials_status",
    "instagram_sender",
    "linkedin_sender",
]
