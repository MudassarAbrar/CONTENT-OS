"""Process-wide singletons. Initialised on first import."""
from __future__ import annotations
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from contentos.graph.campaign import build_campaign_graph, production_runners
from contentos.memory.checkpoints import sqlite_checkpointer
from contentos.publishing.ledger import PublishLedger

_graph = None
_ledger = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_campaign_graph(
            runners=production_runners(),
            recursion_limit=80,
        )
    return _graph


def get_ledger():
    global _ledger
    if _ledger is None:
        _ledger = PublishLedger()
    return _ledger
