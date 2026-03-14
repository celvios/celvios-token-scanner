"""
Pitch Generator — Uses Anthropic Claude to create personalized outreach.
"""
import logging
import re
from typing import Optional

from config import config
from database import get_session
from models import Protocol, ProtocolMetrics, OpportunityScore, OutreachQueue
from outreach.templates import (
    PITCH_ANGLES, PLATFORM_CONSTRAINTS, CELVIOS_CONTEXT, FOLLOW_UP_TEMPLATE
)

logger = logging.getLogger(__name__)

# Lazy import — only needed if ANTHROPIC_API_KEY is set
_anthropic_client = None


def _get_claude():
    global _anthropic_client
    if _anthropic_client is None:
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY not set — cannot generate outreach")
        import anthropic
        _anthropic_client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _anthropic_client


class PitchGenerator:
    """Generate personalized outreach messages using Claude."""

    async def generate_outreach(
        self,
        protocol_id: int,
        target_handle: str,
        platform: str,
    ) -> Optional[str]:
        """
        Generate a first-contact outreach message for a protocol.
        Uses real protocol metrics to make the pitch specific.
        """
        session = get_session()
        try:
            protocol = session.query(Protocol).get(protocol_id)
            metrics = (
                session.query(ProtocolMetrics)
                .filter_by(protocol_id=protocol_id)
                .order_by(ProtocolMetrics.recorded_at.desc())
                .first()
            )
            score = (
                session.query(OpportunityScore)
                .filter_by(protocol_id=protocol_id)
                .order_by(OpportunityScore.scored_at.desc())
                .first()
            )

            if not protocol or not metrics or not score:
                logger.warning("Missing data for outreach gen: protocol %d", protocol_id)
                return None

            # Build context
            context = self._build_context(protocol, metrics, score)
            platform_rules = PLATFORM_CONSTRAINTS.get(platform, PLATFORM_CONSTRAINTS["twitter"])

            prompt = f"""
You are writing an outreach message on behalf of Celvios — a DeFi
protocol studio that builds autonomous yield agents, prediction
markets, and on-chain infrastructure.

{CELVIOS_CONTEXT}

TONE: casual, builder-to-builder, no corporate speak
lowercase preferred, fragments ok, direct

TARGET PROTOCOL DATA:
{context}

PITCH ANGLE: {score.pitch_angle}

Pitch angle meanings:
yield_agent = their TVL is strong but token underperforms —
  a yield agent drives more capital in = token demand
tvl_recovery = TVL declining — autonomous optimization
  makes them most capital-efficient option in their category
competitive_edge = market moving to autonomous protocols —
  build it before competitors do
token_growth = solid protocol, weak token — growth infra needed

WRITE A {platform.upper()} MESSAGE THAT:
1. Opens with one specific data point proving you did research
   (use their actual TVL, price decline, or volume number)
2. Validates what they built — don't insult, acknowledge the work
3. Names the specific gap in one sentence
4. Asks ONE question about their situation — not a pitch,
   a genuine question they want to answer
5. Does NOT mention Celvios or services in first message
6. Max 4 sentences total
7. {'Emojis ok' if platform_rules.get('emoji_allowed') else 'No emojis'}
8. Sounds like a founder DM, not a sales pitch
9. Max {platform_rules.get('max_chars', 280)} characters

Return only the message text, nothing else.
"""

            message = self._call_claude(prompt, max_tokens=300)
            if message:
                message = self._validate_and_clean(message, platform, protocol, metrics)

            return message

        except Exception:
            logger.exception("Outreach generation failed for protocol %d", protocol_id)
            return None
        finally:
            session.close()

    async def generate_follow_up(
        self,
        protocol_id: int,
        initial_message: str,
        their_reply: Optional[str] = None,
    ) -> Optional[str]:
        """Generate a follow-up message — introduces Celvios naturally."""
        if their_reply:
            reply_context = f"They replied with: \"{their_reply}\"\nTailor your follow-up to their response."
        else:
            reply_context = "They haven't replied yet (5+ days). Send a softer second touch."

        prompt = FOLLOW_UP_TEMPLATE.format(
            initial_message=initial_message,
            reply_context=reply_context,
        )

        return self._call_claude(prompt, max_tokens=400)

    def _build_context(self, protocol, metrics, score) -> str:
        tvl = metrics.tvl_current or 0
        tvl_change = metrics.tvl_change_30d_pct or 0
        price_down = metrics.price_down_from_ath or 0
        vol_change = metrics.volume_change_pct or 0
        commits = metrics.github_commits_30d or 0
        proposals = metrics.snapshot_proposals_90d or 0

        return f"""
Protocol: {protocol.name}
Category: {protocol.category or 'DeFi'}
Current TVL: ${tvl:,.0f}
TVL change (30d): {tvl_change:.1f}%
Token down from 90d high: {price_down:.1f}%
Volume change vs 90d avg: {vol_change:.1f}%
GitHub commits (30d): {commits}
Governance active: {'Yes' if proposals > 0 else 'No'}
Pitch angle: {score.pitch_angle}
"""

    def _call_claude(self, prompt: str, max_tokens: int = 300) -> Optional[str]:
        try:
            client = _get_claude()
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            return text
        except Exception as exc:
            logger.error("Claude API call failed: %s", exc)
            return None

    def _validate_and_clean(
        self,
        message: str,
        platform: str,
        protocol,
        metrics,
    ) -> str:
        """Apply validation rules and clean up the message."""
        # Remove quotes if Claude wrapped the message
        message = message.strip('"').strip("'").strip()

        # Check: no Celvios mention
        if "celvios" in message.lower():
            # Try to remove it
            message = re.sub(r'\bcelvios\b', '', message, flags=re.IGNORECASE).strip()

        # Check: no exclamation marks
        message = message.replace("!", ".")

        # Platform character limit
        constraints = PLATFORM_CONSTRAINTS.get(platform, {})
        max_chars = constraints.get("max_chars", 280)
        if len(message) > max_chars:
            # Truncate to last sentence that fits
            sentences = message.split(". ")
            truncated = ""
            for s in sentences:
                if len(truncated + s + ". ") <= max_chars:
                    truncated += s + ". "
                else:
                    break
            message = truncated.rstrip(". ").strip()
            # Ensure it ends with a question if possible
            if not message.endswith("?"):
                message += "?"

        return message
