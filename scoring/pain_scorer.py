"""
Pain Scorer — Measures token underperformance (0-100).
Higher score = more pain = more motivated to find solutions.
"""
import logging
from typing import Dict

logger = logging.getLogger(__name__)


def calculate_pain_score(metrics_data: Dict) -> Dict:
    """
    Score how badly the token is underperforming:
      - Price decline from 90d high (0-40 pts)
      - TVL decline (0-30 pts)
      - Volume collapse (0-30 pts)
    Returns: {'score': int, 'breakdown': dict}
    """
    breakdown = {}

    # ── Price decline from 90d high (0-40 pts) ─────────────
    price_down = metrics_data.get("price_down_from_ath") or 0
    if price_down >= 70:
        price_pain = 40   # devastating
    elif price_down >= 50:
        price_pain = 30   # severe
    elif price_down >= 40:
        price_pain = 20   # significant
    elif price_down >= 20:
        price_pain = 10   # moderate
    else:
        price_pain = 0    # not underperforming
    breakdown["price_decline"] = price_pain

    # ── TVL decline (0-30 pts) ─────────────────────────────
    tvl_change = metrics_data.get("tvl_change_30d_pct") or 0
    if tvl_change <= -30:
        tvl_pain = 30
    elif tvl_change <= -15:
        tvl_pain = 20
    elif tvl_change <= -5:
        tvl_pain = 10
    elif abs(tvl_change) < 5:
        tvl_pain = 8    # flat = stuck
    else:
        tvl_pain = 0    # growing, no pain
    breakdown["tvl_trend"] = tvl_pain

    # ── Volume collapse (0-30 pts) ─────────────────────────
    vol_change = metrics_data.get("volume_change_pct") or 0
    if vol_change <= -70:
        vol_pain = 30
    elif vol_change <= -50:
        vol_pain = 20
    elif vol_change <= -30:
        vol_pain = 10
    else:
        vol_pain = 0
    breakdown["volume_decline"] = vol_pain

    total = sum(breakdown.values())

    return {
        "score": total,
        "breakdown": breakdown,
    }
