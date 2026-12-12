"""Load versioned platform profiles from ``profiles/*.yaml``.

Agents never hard-code 100-250 words or 1080x1350.  They receive a validated
:class:`~contentos.contracts.PlatformProfile`; changing a limit is a profile
version bump, not a prompt edit.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from contentos.contracts import PlatformId, PlatformProfile
from contentos.settings import PROJECT_ROOT

PROFILE_DIR = PROJECT_ROOT / "profiles"


class ProfileError(RuntimeError):
    """Raised when a profile is missing or does not match the contract."""


def _profile_path(platform: PlatformId, version: int) -> Path:
    if version == 1:
        return PROFILE_DIR / f"{platform}.yaml"
    return PROFILE_DIR / f"{platform}-v{version}.yaml"


@lru_cache(maxsize=16)
def load_profile(platform: PlatformId, version: int = 1) -> PlatformProfile:
    """Load and validate one profile.

    Version 1 is stored as ``profiles/<platform>.yaml``.  Future versions use
    ``profiles/<platform>-v<n>.yaml`` so older campaigns keep their rules.
    """
    path = _profile_path(platform, version)
    if not path.is_file():
        raise ProfileError(f"profile file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProfileError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ProfileError(f"{path} must contain a YAML mapping")
    try:
        profile = PlatformProfile.model_validate(raw)
    except Exception as exc:  # pydantic.ValidationError, but keep the API small
        raise ProfileError(f"invalid profile {path}: {exc}") from exc
    if profile.id != platform or profile.version != version:
        raise ProfileError(
            f"{path} declares {profile.profile_version}, expected "
            f"{platform}-v{version}"
        )
    return profile


def get_profile(profile_version: str) -> PlatformProfile:
    """Resolve ``"linkedin-v1"`` (or ``"instagram-v1"``) to a profile."""
    platform, _, version_text = profile_version.partition("-v")
    if platform not in {"linkedin", "instagram"} or not version_text.isdigit():
        raise ProfileError(
            f"invalid profile_version {profile_version!r}; expected "
            "'linkedin-v1' or 'instagram-v1'"
        )
    return load_profile(platform, int(version_text))  # type: ignore[arg-type]


def list_profiles() -> dict[str, PlatformProfile]:
    """Return every version-1 profile, keyed by profile_version."""
    return {
        profile.profile_version: profile
        for profile in (load_profile("linkedin", 1), load_profile("instagram", 1))
    }


def clear_profile_cache() -> None:
    """Test helper: forget cached profiles after editing a YAML file."""
    load_profile.cache_clear()
