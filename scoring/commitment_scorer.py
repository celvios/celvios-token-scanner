"""
Commitment Scorer — Measures team investment level (0-100).
Higher score = more committed team.
"""
import logging
from typing import Dict

logger = logging.getLogger(__name__)


def calculate_commitment_score(protocol_data: Dict) -> Dict:
    """
    Score how committed the team is based on:
      - Development activity (0-35 pts)
      - Team wallet holding (0-30 pts)
      - Governance activity (0-20 pts)
      - Treasury health (0-15 pts)
    Returns: {'score': int, 'breakdown': dict}
    """
    breakdown = {}

    # ── Development activity (0-35 pts) ────────────────────
    commits = protocol_data.get("github_commits_30d") or 0
    if commits >= 50:
        dev_score = 35
    elif commits >= 20:
        dev_score = 28
    elif commits >= 5:
        dev_score = 20
    elif commits >= 1:
        dev_score = 10
    else:
        dev_score = 0
    breakdown["development"] = dev_score

    # ── Team wallet holding (0-30 pts) ─────────────────────
    sell_pressure = protocol_data.get("avg_sell_pressure") or 50
    if sell_pressure < 10:
        hold_score = 30
    elif sell_pressure < 30:
        hold_score = 20
    elif sell_pressure < 60:
        hold_score = 10
    else:
        hold_score = 0
    breakdown["team_holding"] = hold_score

    # ── Governance activity (0-20 pts) ─────────────────────
    proposals_90d = protocol_data.get("snapshot_proposals_90d") or 0
    if proposals_90d >= 3:
        gov_score = 20
    elif proposals_90d >= 1:
        gov_score = 12
    else:
        gov_score = 0
    breakdown["governance"] = gov_score

    # ── Treasury health (0-15 pts) ─────────────────────────
    treasury_usd = protocol_data.get("treasury_usd") or 0
    # If no treasury data, use TVL as a proxy (protocol has capital)
    if treasury_usd == 0:
        treasury_usd = protocol_data.get("tvl_current") or 0
    if treasury_usd >= 500_000:
        tres_score = 15
    elif treasury_usd >= 100_000:
        tres_score = 10
    elif treasury_usd >= 50_000:
        tres_score = 5
    else:
        tres_score = 0
    breakdown["treasury"] = tres_score

    total = sum(breakdown.values())

    return {
        "score": total,
        "breakdown": breakdown,
    }
