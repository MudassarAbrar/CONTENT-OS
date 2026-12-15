"""Process-wide singletons. Initialised on first import."""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
_SRC = os.path.join(_PROJECT_ROOT, "src")
for _p in (_PROJECT_ROOT, _SRC):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from contentos.graph.campaign import build_campaign_graph, production_runners, CampaignRunners
from contentos.publishing.ledger import PublishLedger

_graph = None
_ledger = None


def _build_adapter(platform: str):
    """Return the right adapter based on PUBLISH_MODE and available credentials."""
    from contentos.settings import env_str
    mode = (env_str("PUBLISH_MODE") or "mock").lower()

    if mode == "live":
        try:
            from contentos.publishing.social import build_live_sender
            from contentos.publishing.adapters import live_adapter
            sender = build_live_sender(platform)
            return live_adapter(platform, confirmed=True, sender=sender)
        except Exception as exc:
            # Credentials not ready — fall back to mock and log the reason
            import sys
            print(f"[social] live adapter not ready for {platform}: {exc}", file=sys.stderr)
            from contentos.publishing.adapters import mock_adapter
            return mock_adapter

    if mode == "export":
        from contentos.publishing.adapters import export_adapter
        return export_adapter()

    # default: mock
    from contentos.publishing.adapters import mock_adapter
    return mock_adapter


def get_graph():
    global _graph
    if _graph is None:
        runners = production_runners()
        _graph = build_campaign_graph(
            runners=runners,
            recursion_limit=80,
        )
    return _graph


def get_ledger():
    global _ledger
    if _ledger is None:
        _ledger = PublishLedger()
    return _ledger
