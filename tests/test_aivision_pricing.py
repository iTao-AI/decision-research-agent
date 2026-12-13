"""The local rate snapshot values diagnostics only. It never selects an LLM."""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path

from agent.model_routing import resolve_model_route


def test_local_pricing_snapshot_is_scoped_to_the_observed_weekend():
    data = json.loads(Path("docs/evidence/ai-vision-local-rates.json").read_text())
    start = datetime.fromisoformat(data["effectiveFrom"])
    stop = datetime.fromisoformat(data["validBefore"])
    assert start.isoformat() == "2026-12-12T00:00:00+00:00"
    assert stop.isoformat() == "2026-12-14T00:00:00+00:00"
    assert data["currency"] == "USD" and data["unitTokens"] == 1_000_000
    rows = {row["model"]: row for row in data["rules"]}
    assert set(rows) == {
        "deepseek-flash", "deepseek-chat", "deepseek-reasoner",
        "deepseek-v4-flash", "deepseek-v4-pro", "qwen-max",
    }
    assert len(rows) == len(data["rules"])
    for name, row in rows.items():
        if name == "qwen-max":
            assert row["provider"] == "openai"  # DRA's compatible chat transport.
        else:
            assert row["provider"] == "deepseek"
            assert resolve_model_route(name, {}).model_name == "deepseek-flash"
        if name in ("deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash"):
            assert row["kind"] == ("alias" if name == "deepseek-v4-flash" else "reference")
            assert row["catalogModel"] == "deepseek-flash" and row["catalogProvider"] == "deepseek"
            assert "rates" not in row
        else:
            assert row["kind"] == "manual"
            assert all(Decimal(rate).is_finite() and Decimal(rate) > 0 for rate in row["rates"].values())
    flash = rows["deepseek-flash"]["rates"]
    assert flash == {"input": "0.15", "output": "0.60", "cacheReadInput": "0.003", "reasoning": "0.60"}
    # The offline five-call trace has 15 prompt and 10 completion tokens.
    assert (15 * Decimal(flash["input"]) + 10 * Decimal(flash["output"])) / data["unitTokens"] == Decimal("0.00000825")
