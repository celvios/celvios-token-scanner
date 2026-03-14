"""
Opportunity Scorer — Combines commitment + pain into a final score.
Grades leads as HOT / WARM / QUALIFIED / COLD and selects pitch angle.
"""
import logging
from typing import Dict

logger = logging.getLogger(__name__)


def calculate_opportunity_score(
    commitment: Dict,
    pain: Dict,
    protocol_data: Dict,
) -> Dict:
    """
    Combined opportunity score:
      commitment (50%) + pain (50%) + bonus modifiers.
    Returns full scoring breakdown with grade and pitch angle.
    """
    opportunity_score = (
        commitment["score"] * 0.5 +
        pain["score"] * 0.5
    )

    # ── Bonus modifiers ────────────────────────────────────
    # Protocol has raised funding → +10 (has budget)
    has_funding = protocol_data.get("has_funding_rounds", False)
    if has_funding:
        opportunity_score += 10

    # Team identity resolvable → +5 (can actually reach them)
    has_twitter = bool(protocol_data.get("twitter_handle"))
    has_farcaster = protocol_data.get("has_farcaster", False)
    if has_twitter or has_farcaster:
        opportunity_score += 5

    # Cap at 100
    opportunity_score = min(100, round(opportunity_score))

    # ── Grade assignment ───────────────────────────────────
    if opportunity_score >= 75:
        grade = "HOT"
    elif opportunity_score >= 55:
        grade = "WARM"
    elif opportunity_score >= 35:
        grade = "QUALIFIED"
    else:
        grade = "COLD"

    # ── Pitch angle ────────────────────────────────────────
    pitch_angle = determine_pitch_angle(commitment, pain, protocol_data)

    return {
        "opportunity_score": opportunity_score,
        "grade": grade,
        "commitment_score": commitment["score"],
        "pain_score": pain["score"],
        "commitment_breakdown": commitment["breakdown"],
        "pain_breakdown": pain["breakdown"],
        "pitch_angle": pitch_angle,
    }


def determine_pitch_angle(
    commitment: Dict,
    pain: Dict,
    protocol_data: Dict,
) -> str:
    """
    Determine the most compelling pitch angle based on what hurts most.

    Angles:
      yield_agent     — TVL strong, token doesn't reflect it
      token_growth    — strong protocol, weak token
      tvl_recovery    — TVL declining
      competitive_edge — market moving to autonomous protocols
    """
    pain_breakdown = pain.get("breakdown", {})
    price_pain = pain_breakdown.get("price_decline", 0)
    tvl_pain = pain_breakdown.get("tvl_trend", 0)
    category = (protocol_data.get("category") or "").lower()

    if price_pain > tvl_pain:
        if category in ("yield", "lending", "liquid staking"):
            return "yield_agent"
        else:
            return "token_growth"
    elif tvl_pain > 15:
        return "tvl_recovery"
    else:
        return "competitive_edge"
