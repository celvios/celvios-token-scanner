"""
Outreach Templates — Base pitch templates by angle and platform.
"""


PITCH_ANGLES = {
    "yield_agent": {
        "description": "TVL strong but token doesn't reflect it — yield agent drives token demand",
        "key_value_prop": "autonomous yield optimization that drives capital in = token demand",
    },
    "tvl_recovery": {
        "description": "TVL declining — autonomous yield makes protocol most capital-efficient option",
        "key_value_prop": "automated strategy layer that makes your protocol the best risk-adjusted return",
    },
    "token_growth": {
        "description": "Strong protocol, weak token — growth infrastructure needed",
        "key_value_prop": "growth engine that connects protocol fundamentals to token performance",
    },
    "competitive_edge": {
        "description": "Market moving to autonomous protocols — build before competitors",
        "key_value_prop": "autonomous agents that put you ahead of every protocol still doing things manually",
    },
}

PLATFORM_CONSTRAINTS = {
    "twitter": {
        "max_chars": 280,
        "emoji_allowed": True,
        "tone": "concise, punchy, lowercase",
    },
    "farcaster": {
        "max_chars": 1024,
        "emoji_allowed": False,
        "tone": "builder-to-builder, casual, direct",
    },
    "telegram": {
        "max_chars": 4096,
        "emoji_allowed": False,
        "tone": "casual, direct, no corporate speak",
    },
}

CELVIOS_CONTEXT = """
Celvios is a DeFi protocol studio that builds autonomous yield agents,
prediction markets, and on-chain infrastructure.

PROOF OF WORK:
- Built a Polymarket-style prediction market (live on mainnet)
- Built an autonomous yield engine that rebalances across
  Aave, Compound, Morpho without human intervention

POSITIONING: builder, not a consultant. ship code, not decks.
"""

FOLLOW_UP_TEMPLATE = """
CONTEXT: You previously sent a first message to this protocol's team.
The first message was: {initial_message}

{reply_context}

Now write a follow-up that:
1. References the first message naturally
2. Introduces Celvios briefly — "we build autonomous yield agents"
3. Mentions ONE specific thing Celvios has shipped as proof
4. Suggests a 15-minute call or async chat
5. Still casual, builder-to-builder tone
6. Max 4 sentences
"""

VALIDATION_RULES = [
    ("no_celvios_mention", "Must not mention Celvios or services in first message"),
    ("has_data_point", "Must contain at least one specific data point from protocol metrics"),
    ("ends_with_question", "Must end with a question (?)"),
    ("no_exclamation", "Must not contain exclamation marks"),
    ("lowercase_preferred", "Prefer lowercase tone"),
]
