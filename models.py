"""
Celvios Token Intelligence Scanner — SQLAlchemy ORM Models
"""
import json
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, Text, Float, ForeignKey, Index
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ── Helpers for JSON columns ──────────────────────────────

def json_loads(val):
    if val is None:
        return []
    if isinstance(val, list):
        return val
    try:
        return json.loads(val)
    except (json.JSONDecodeError, TypeError):
        return []


def json_dumps(val):
    if val is None:
        return "[]"
    if isinstance(val, str):
        return val
    return json.dumps(val)


# ══════════════════════════════════════════════════════════
# Protocol — master record from DeFiLlama
# ══════════════════════════════════════════════════════════

class Protocol(Base):
    __tablename__ = "protocols"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False)
    slug = Column(Text, unique=True, index=True)
    category = Column(Text)
    chains = Column(Text, default="[]")  # JSON array
    description = Column(Text)
    website_url = Column(Text)
    twitter_handle = Column(Text)
    github_urls = Column(Text, default="[]")  # JSON array
    snapshot_space = Column(Text)
    logo_url = Column(Text)
    token_address = Column(Text)
    token_symbol = Column(Text)
    coingecko_id = Column(Text)
    treasury_addresses = Column(Text, default="[]")  # JSON array
    first_seen = Column(Text, default=_now_iso)
    last_scanned = Column(Text)
    created_at = Column(Text, default=_now_iso)

    # relationships
    metrics = relationship("ProtocolMetrics", back_populates="protocol", cascade="all,delete-orphan")
    wallets = relationship("TeamWallet", back_populates="protocol", cascade="all,delete-orphan")
    identities = relationship("TeamIdentity", back_populates="protocol", cascade="all,delete-orphan")
    scores = relationship("OpportunityScore", back_populates="protocol", cascade="all,delete-orphan")
    outreach = relationship("OutreachQueue", back_populates="protocol", cascade="all,delete-orphan")

    # JSON helpers
    @property
    def chains_list(self):
        return json_loads(self.chains)

    @chains_list.setter
    def chains_list(self, val):
        self.chains = json_dumps(val)

    @property
    def github_urls_list(self):
        return json_loads(self.github_urls)

    @github_urls_list.setter
    def github_urls_list(self, val):
        self.github_urls = json_dumps(val)

    @property
    def treasury_addresses_list(self):
        return json_loads(self.treasury_addresses)

    @treasury_addresses_list.setter
    def treasury_addresses_list(self, val):
        self.treasury_addresses = json_dumps(val)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "category": self.category,
            "chains": self.chains_list,
            "description": self.description,
            "website_url": self.website_url,
            "twitter_handle": self.twitter_handle,
            "github_urls": self.github_urls_list,
            "snapshot_space": self.snapshot_space,
            "logo_url": self.logo_url,
            "token_address": self.token_address,
            "token_symbol": self.token_symbol,
            "coingecko_id": self.coingecko_id,
            "treasury_addresses": self.treasury_addresses_list,
            "last_scanned": self.last_scanned,
        }


# ══════════════════════════════════════════════════════════
# ProtocolMetrics — point-in-time metrics snapshot
# ══════════════════════════════════════════════════════════

class ProtocolMetrics(Base):
    __tablename__ = "protocol_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    protocol_id = Column(Integer, ForeignKey("protocols.id"), nullable=False, index=True)
    scan_date = Column(Text, default=_now_iso)

    # TVL
    tvl_current = Column(Float)
    tvl_7d_ago = Column(Float)
    tvl_30d_ago = Column(Float)
    tvl_60d_ago = Column(Float)
    tvl_change_7d_pct = Column(Float)
    tvl_change_30d_pct = Column(Float)

    # Token price
    price_current = Column(Float)
    price_90d_high = Column(Float)
    price_30d_high = Column(Float)
    price_change_24h_pct = Column(Float)
    price_down_from_ath = Column(Float)

    # Volume
    volume_24h = Column(Float)
    volume_7d_avg = Column(Float)
    volume_90d_avg = Column(Float)
    volume_change_pct = Column(Float)

    # Liquidity
    liquidity_usd = Column(Float)

    # Dev activity
    github_commits_30d = Column(Integer)
    github_last_push = Column(Text)
    github_stars = Column(Integer)

    # Governance
    snapshot_proposals_90d = Column(Integer)
    snapshot_last_vote = Column(Text)
    snapshot_active_voters = Column(Integer)

    recorded_at = Column(Text, default=_now_iso)

    protocol = relationship("Protocol", back_populates="metrics")

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


# ══════════════════════════════════════════════════════════
# TeamWallet — tracked team/treasury wallets
# ══════════════════════════════════════════════════════════

class TeamWallet(Base):
    __tablename__ = "team_wallets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    protocol_id = Column(Integer, ForeignKey("protocols.id"), nullable=False, index=True)
    wallet_address = Column(Text, nullable=False)
    wallet_type = Column(Text)  # founder / treasury / team / investor
    ens_name = Column(Text)
    token_balance = Column(Float)
    token_balance_usd = Column(Float)
    last_sell_date = Column(Text)
    sell_pressure_score = Column(Integer)
    last_checked = Column(Text, default=_now_iso)

    protocol = relationship("Protocol", back_populates="wallets")

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


# ══════════════════════════════════════════════════════════
# TeamIdentity — resolved contact identities
# ══════════════════════════════════════════════════════════

class TeamIdentity(Base):
    __tablename__ = "team_identities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    protocol_id = Column(Integer, ForeignKey("protocols.id"), nullable=False, index=True)
    wallet_address = Column(Text)
    platform = Column(Text)  # twitter / farcaster / github / linkedin
    handle = Column(Text)
    display_name = Column(Text)
    followers = Column(Integer)
    bio = Column(Text)
    profile_url = Column(Text)
    match_confidence = Column(Text)  # HIGH / MEDIUM / LOW / VERIFIED
    found_at = Column(Text, default=_now_iso)

    protocol = relationship("Protocol", back_populates="identities")

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


# ══════════════════════════════════════════════════════════
# OpportunityScore — scored opportunity
# ══════════════════════════════════════════════════════════

class OpportunityScore(Base):
    __tablename__ = "opportunity_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    protocol_id = Column(Integer, ForeignKey("protocols.id"), nullable=False, index=True)
    commitment_score = Column(Integer)
    pain_score = Column(Integer)
    opportunity_score = Column(Integer)
    grade = Column(Text)  # HOT / WARM / QUALIFIED / COLD
    score_breakdown = Column(Text, default="{}")  # JSON
    pitch_angle = Column(Text)
    scored_at = Column(Text, default=_now_iso)

    protocol = relationship("Protocol", back_populates="scores")

    @property
    def breakdown(self):
        return json_loads(self.score_breakdown) if self.score_breakdown else {}

    @breakdown.setter
    def breakdown(self, val):
        self.score_breakdown = json.dumps(val) if val else "{}"

    def to_dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        d["score_breakdown"] = self.breakdown
        return d


# ══════════════════════════════════════════════════════════
# OutreachQueue — generated outreach messages
# ══════════════════════════════════════════════════════════

class OutreachQueue(Base):
    __tablename__ = "outreach_queue"

    id = Column(Integer, primary_key=True, autoincrement=True)
    protocol_id = Column(Integer, ForeignKey("protocols.id"), nullable=False, index=True)
    target_handle = Column(Text)
    target_platform = Column(Text)
    outreach_message = Column(Text)
    message_version = Column(Integer, default=1)
    status = Column(Text, default="pending")  # pending / sent / replied / closed
    sent_at = Column(Text)
    reply_received = Column(Text)
    notes = Column(Text)
    created_at = Column(Text, default=_now_iso)

    protocol = relationship("Protocol", back_populates="outreach")

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


# ══════════════════════════════════════════════════════════
# ScanRun — scan execution log
# ══════════════════════════════════════════════════════════

class ScanRun(Base):
    __tablename__ = "scan_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    scan_type = Column(Text)  # full / quick / targeted
    protocols_scanned = Column(Integer, default=0)
    new_opportunities = Column(Integer, default=0)
    hot_leads = Column(Integer, default=0)
    warm_leads = Column(Integer, default=0)
    started_at = Column(Text, default=_now_iso)
    completed_at = Column(Text)
    status = Column(Text, default="running")  # running / completed / failed
    log_messages = Column(Text, default="[]")  # JSON array of log lines

    def add_log(self, message):
        logs = json_loads(self.log_messages)
        logs.append(f"[{_now_iso()}] {message}")
        self.log_messages = json_dumps(logs)

    def to_dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        d["log_messages"] = json_loads(self.log_messages)
        return d


# Indexes
Index("ix_metrics_protocol_date", ProtocolMetrics.protocol_id, ProtocolMetrics.scan_date)
Index("ix_scores_grade", OpportunityScore.grade)
Index("ix_outreach_status", OutreachQueue.status)
