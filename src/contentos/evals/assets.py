"""Deterministic fixture images for the Designer evaluator.

The image checks open a real file: format, pixel size, byte size and SHA-256.
A test that only string-compares dimensions would miss a corrupt or mislabelled
asset, so the fixtures are actual JPEGs generated locally with Pillow.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from contentos.evals.datasets import DATASET_ROOT
from contentos.profiles import load_profile
from contentos.validators import image_metadata


def ensure_assets(root: Path = DATASET_ROOT) -> dict[str, dict]:
    """Create one exact-size JPEG per platform and return its metadata."""
    asset_dir = Path(root) / "fixtures" / "assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    assets: dict[str, dict] = {}
    for platform, colour in (("linkedin", (11, 61, 92)), ("instagram", (242, 193, 78))):
        profile = load_profile(platform)  # type: ignore[arg-type]
        path = asset_dir / f"{platform}-v1.jpg"
        if path.is_file():
            metadata = image_metadata(path)
            if (
                metadata["width"],
                metadata["height"],
            ) != (profile.image_width, profile.image_height):
                path.unlink()
        if not path.is_file():
            Image.new(
                "RGB", (profile.image_width, profile.image_height), colour
            ).save(path, format="JPEG", quality=90)
        metadata = image_metadata(path)
        metadata["asset_path"] = path.relative_to(Path(root)).as_posix()
        assets[platform] = metadata
    return assets
