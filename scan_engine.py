"""
Scan Engine — Master orchestrator for full protocol scans.
Coordinates all scanners, scorers, resolvers, and outreach generation.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from database import get_session
from models import (
    Protocol, ProtocolMetrics, TeamWallet, OpportunityScore,
    OutreachQueue, ScanRun, json_loads, json_dumps, _now_iso,
)
from scanners.defillama_scanner import DeFiLlamaScanner
from scanners.dexscreener_scanner import DexScreenerScanner
from scanners.github_scanner import GitHubScanner
from scanners.snapshot_scanner import SnapshotScanner
from scanners.wallet_scanner import WalletScanner
from scoring.commitment_scorer import calculate_commitment_score
from scoring.pain_scorer import calculate_pain_score
from scoring.opportunity_scorer import calculate_opportunity_score
from resolvers.team_resolver import TeamResolver
from outreach.pitch_generator import PitchGenerator

logger = logging.getLogger(__name__)


class ScanEngine:
    """Orchestrate a full protocol scan across all data sources."""

    SCAN_FILTERS = {
        "min_tvl": 500_000,
        "max_tvl": 500_000_000,
        "min_price_decline": 40,
        "max_sell_pressure": 40,
        "min_commits_30d": 1,
        "exclude_categories": ["CEX", "NFT", "RWA", "Bridge"],
    }

    def __init__(self):
        self.defillama = DeFiLlamaScanner()
        self.dexscreener = DexScreenerScanner()
        self.github = GitHubScanner()
        self.snapshot = SnapshotScanner()
        self.wallet = WalletScanner()
        self.team_resolver = TeamResolver()
        self.pitch_generator = PitchGenerator()

        self._running = False
        self._current_scan_id: Optional[int] = None
        self._progress = {"phase": "", "detail": "", "pct": 0}

    @property
    def is_running(self):
        return self._running

    @property
    def progress(self):
        return self._progress

    async def close(self):
        await self.defillama.close()
        await self.dexscreener.close()
        await self.github.close()
        await self.snapshot.close()
        await self.wallet.close()
        await self.team_resolver.close()

    # ── Main scan ──────────────────────────────────────────

    async def run_full_scan(self) -> dict:
        """Execute a full 6-phase scan."""
        if self._running:
            return {"error": "Scan already running"}

        self._running = True
        session = get_session()

        # Create scan run record
        scan_run = ScanRun(scan_type="full", status="running")
        session.add(scan_run)
        session.commit()
        self._current_scan_id = scan_run.id

        def log(msg):
            logger.info(msg)
            try:
                s = get_session()
                run = s.query(ScanRun).get(self._current_scan_id)
                if run:
                    run.add_log(msg)
                    s.commit()
                s.close()
            except Exception:
                pass

        try:
            # ═══ Phase 1: Seed / refresh protocol list ═════
            self._progress = {"phase": "Phase 1/6: Fetching protocols", "detail": "Querying DeFiLlama...", "pct": 5}
            log("Phase 1: Fetching protocols from DeFiLlama")
            count = await self.defillama.seed_database(log_callback=log)
            log(f"Phase 1 complete: {count} protocols seeded")

            # ═══ Phase 2: Fetch detailed metrics ═══════════
            self._progress = {"phase": "Phase 2/6: Gathering metrics", "detail": "Token + TVL data...", "pct": 15}
            log("Phase 2: Fetching detailed metrics")

            protocols = session.query(Protocol).all()
            total = len(protocols)

            for idx, proto in enumerate(protocols):
                if idx % 20 == 0:
                    pct = 15 + int((idx / max(total, 1)) * 35)
                    self._progress = {
                        "phase": "Phase 2/6: Gathering metrics",
                        "detail": f"Processing {proto.name} ({idx+1}/{total})",
                        "pct": min(pct, 50),
                    }

                try:
                    await self._fetch_protocol_metrics(proto, session, log)
                except Exception as exc:
                    log(f"Error scanning {proto.name}: {exc}")
                    continue

                # Commit periodically
                if idx % 10 == 0:
                    session.commit()

            session.commit()
            log(f"Phase 2 complete: metrics updated for {total} protocols")

            # ═══ Phase 3: Score all protocols ══════════════
            self._progress = {"phase": "Phase 3/6: Scoring opportunities", "detail": "Calculating scores...", "pct": 55}
            log("Phase 3: Scoring all protocols")
            scored = await self._score_all_protocols(session, log)
            log(f"Phase 3 complete: scored {scored} protocols")

            # ═══ Phase 4: Resolve team identities ══════════
            self._progress = {"phase": "Phase 4/6: Resolving identities", "detail": "Finding team contacts...", "pct": 70}
            log("Phase 4: Resolving team identities for hot/warm leads")

            hot_warm = (
                session.query(OpportunityScore)
                .filter(OpportunityScore.grade.in_(["HOT", "WARM"]))
                .all()
            )
            for hw in hot_warm:
                try:
                    await self.team_resolver.resolve_protocol_team(hw.protocol_id, log_callback=log)
                except Exception as exc:
                    log(f"Identity resolution error: {exc}")
            log(f"Phase 4 complete: resolved identities for {len(hot_warm)} leads")

            # ═══ Phase 5: Generate outreach ════════════════
            self._progress = {"phase": "Phase 5/6: Generating outreach", "detail": "Writing pitches...", "pct": 85}
            log("Phase 5: Generating outreach messages")
            outreach_count = await self._generate_outreach_messages(session, log)
            log(f"Phase 5 complete: {outreach_count} messages generated")

            # ═══ Phase 6: Finalize ═════════════════════════
            self._progress = {"phase": "Phase 6/6: Finalizing", "detail": "Computing stats...", "pct": 95}

            # Count results
            hot_count = session.query(OpportunityScore).filter_by(grade="HOT").count()
            warm_count = session.query(OpportunityScore).filter_by(grade="WARM").count()

            scan_run = session.query(ScanRun).get(self._current_scan_id)
            scan_run.protocols_scanned = total
            scan_run.hot_leads = hot_count
            scan_run.warm_leads = warm_count
            scan_run.new_opportunities = hot_count + warm_count
            scan_run.status = "completed"
            scan_run.completed_at = _now_iso()
            session.commit()

            self._progress = {"phase": "Complete", "detail": f"Found {hot_count} HOT, {warm_count} WARM leads", "pct": 100}
            log(f"Scan complete: {hot_count} HOT, {warm_count} WARM leads from {total} protocols")

            return {
                "protocols_scanned": total,
                "hot_leads": hot_count,
                "warm_leads": warm_count,
                "outreach_generated": outreach_count,
            }

        except Exception as exc:
            logger.exception("Full scan failed")
            log(f"SCAN FAILED: {exc}")
            try:
                scan_run = session.query(ScanRun).get(self._current_scan_id)
                if scan_run:
                    scan_run.status = "failed"
                    scan_run.completed_at = _now_iso()
                    session.commit()
            except Exception:
                pass
            return {"error": str(exc)}

        finally:
            self._running = False
            session.close()
            await self.close()

    # ── Phase 2 helper ─────────────────────────────────────

    async def _fetch_protocol_metrics(self, proto, session, log):
        """Fetch all metrics for a single protocol."""
        # TVL data from DeFiLlama
        tvl_data = await self.defillama.update_protocol_metrics(proto) or {}

        # Token price + volume from DexScreener
        token_data = await self.dexscreener.get_token_data(
            token_address=proto.token_address,
            token_symbol=proto.token_symbol,
        )

        # Historical price for 90d high
        price_history = await self.defillama.get_price_history(proto.coingecko_id)

        # Calculate price metrics
        price_metrics = {}
        if token_data:
            price_metrics = self.dexscreener.calculate_price_metrics(token_data, price_history)

        # GitHub activity
        github_urls = json_loads(proto.github_urls)
        github_data = await self.github.scan_protocol_github(github_urls)

        # Snapshot governance
        if not proto.snapshot_space:
            space_id = await self.snapshot.find_space(proto.name, proto.twitter_handle)
            if space_id:
                proto.snapshot_space = space_id
        snapshot_data = await self.snapshot.get_governance_activity(proto.snapshot_space)

        # Wallet analysis (if treasury addresses available)
        wallet_data = {}
        treasury_addrs = tvl_data.get("treasury_addresses", [])
        if treasury_addrs:
            proto.treasury_addresses = json_dumps(treasury_addrs)
            wallet_data = await self.wallet.scan_protocol_wallets(
                {"treasury_addresses": treasury_addrs, "token_address": proto.token_address},
                token_address=proto.token_address,
            )
            # Store wallet details
            for wd in wallet_data.get("wallet_details", []):
                existing = (
                    session.query(TeamWallet)
                    .filter_by(protocol_id=proto.id, wallet_address=wd["wallet_address"])
                    .first()
                )
                if existing:
                    wallet = existing
                else:
                    wallet = TeamWallet(protocol_id=proto.id, wallet_address=wd["wallet_address"])
                    session.add(wallet)
                wallet.wallet_type = wd.get("wallet_type", "unknown")
                wallet.token_balance = wd.get("token_balance", 0)
                wallet.token_balance_usd = wd.get("token_balance_usd", 0)
                wallet.sell_pressure_score = wd.get("sell_pressure_score", 50)
                wallet.last_sell_date = wd.get("last_sell_date")

        # Calculate volume change percentage
        volume_change_pct = 0
        volume_90d_avg = 0
        volume_24h = price_metrics.get("volume_24h", 0)
        if price_history and volume_24h:
            # Estimate: use volume_24h and assume historical was similar
            # In reality we'd need historical volume data
            volume_90d_avg = volume_24h  # placeholder — DexScreener only gives current
            volume_change_pct = 0

        # Store metrics
        pm = ProtocolMetrics(
            protocol_id=proto.id,
            tvl_current=tvl_data.get("tvl_current"),
            tvl_7d_ago=tvl_data.get("tvl_7d_ago"),
            tvl_30d_ago=tvl_data.get("tvl_30d_ago"),
            tvl_60d_ago=tvl_data.get("tvl_60d_ago"),
            tvl_change_7d_pct=tvl_data.get("tvl_change_7d_pct"),
            tvl_change_30d_pct=tvl_data.get("tvl_change_30d_pct"),
            price_current=price_metrics.get("price_current"),
            price_90d_high=price_metrics.get("price_90d_high"),
            price_30d_high=price_metrics.get("price_30d_high"),
            price_change_24h_pct=price_metrics.get("price_change_24h_pct"),
            price_down_from_ath=price_metrics.get("price_down_from_ath"),
            volume_24h=volume_24h,
            volume_7d_avg=volume_24h,  # approximation
            volume_90d_avg=volume_90d_avg,
            volume_change_pct=volume_change_pct,
            liquidity_usd=price_metrics.get("liquidity_usd"),
            github_commits_30d=github_data.get("github_commits_30d"),
            github_last_push=github_data.get("github_last_push"),
            github_stars=github_data.get("github_stars"),
            snapshot_proposals_90d=snapshot_data.get("snapshot_proposals_90d"),
            snapshot_last_vote=snapshot_data.get("snapshot_last_vote"),
            snapshot_active_voters=snapshot_data.get("snapshot_active_voters"),
        )
        session.add(pm)

        # Update protocol last_scanned
        proto.last_scanned = _now_iso()

    # ── Phase 3 helper ─────────────────────────────────────

    async def _score_all_protocols(self, session, log) -> int:
        """Score every protocol that has metrics."""
        protocols = session.query(Protocol).all()
        scored = 0

        for proto in protocols:
            metrics = (
                session.query(ProtocolMetrics)
                .filter_by(protocol_id=proto.id)
                .order_by(ProtocolMetrics.recorded_at.desc())
                .first()
            )
            if not metrics:
                continue

            # Get wallet data
            wallets = session.query(TeamWallet).filter_by(protocol_id=proto.id).all()
            avg_sell_pressure = 50
            if wallets:
                pressures = [w.sell_pressure_score or 50 for w in wallets]
                avg_sell_pressure = sum(pressures) / len(pressures)

            # Build protocol data dict for scorers
            protocol_data = {
                "github_commits_30d": metrics.github_commits_30d or 0,
                "avg_sell_pressure": avg_sell_pressure,
                "snapshot_proposals_90d": metrics.snapshot_proposals_90d or 0,
                "treasury_usd": 0,  # Would come from wallet scanner
                "tvl_current": metrics.tvl_current or 0,
                "price_down_from_ath": metrics.price_down_from_ath or 0,
                "tvl_change_30d_pct": metrics.tvl_change_30d_pct or 0,
                "volume_change_pct": metrics.volume_change_pct or 0,
                "has_funding_rounds": False,  # Would come from DeFiLlama raises
                "twitter_handle": proto.twitter_handle,
                "has_farcaster": False,
                "category": proto.category,
            }

            commitment = calculate_commitment_score(protocol_data)
            pain = calculate_pain_score(protocol_data)
            opportunity = calculate_opportunity_score(commitment, pain, protocol_data)

            # Clear old scores
            session.query(OpportunityScore).filter_by(protocol_id=proto.id).delete()

            score = OpportunityScore(
                protocol_id=proto.id,
                commitment_score=commitment["score"],
                pain_score=pain["score"],
                opportunity_score=opportunity["opportunity_score"],
                grade=opportunity["grade"],
                score_breakdown=json_dumps({
                    "commitment": commitment["breakdown"],
                    "pain": pain["breakdown"],
                }),
                pitch_angle=opportunity["pitch_angle"],
            )
            session.add(score)
            scored += 1

        session.commit()
        return scored

    # ── Phase 5 helper ─────────────────────────────────────

    async def _generate_outreach_messages(self, session, log) -> int:
        """Generate outreach for HOT leads with resolved contacts."""
        from models import TeamIdentity

        hot_scores = session.query(OpportunityScore).filter_by(grade="HOT").all()
        count = 0

        for score in hot_scores:
            # Check if outreach already exists
            existing = session.query(OutreachQueue).filter_by(protocol_id=score.protocol_id).first()
            if existing:
                continue

            # Find best contact
            identity = (
                session.query(TeamIdentity)
                .filter_by(protocol_id=score.protocol_id)
                .filter(TeamIdentity.platform.in_(["twitter", "farcaster"]))
                .order_by(TeamIdentity.followers.desc())
                .first()
            )

            if not identity:
                # Fall back to protocol twitter
                proto = session.query(Protocol).get(score.protocol_id)
                if proto and proto.twitter_handle:
                    handle = proto.twitter_handle
                    platform = "twitter"
                else:
                    continue
            else:
                handle = identity.handle
                platform = identity.platform

            try:
                message = await self.pitch_generator.generate_outreach(
                    score.protocol_id, handle, platform
                )
                if message:
                    oq = OutreachQueue(
                        protocol_id=score.protocol_id,
                        target_handle=handle,
                        target_platform=platform,
                        outreach_message=message,
                        status="pending",
                    )
                    session.add(oq)
                    count += 1
                    log(f"Generated outreach for protocol {score.protocol_id} → @{handle}")
            except Exception as exc:
                log(f"Outreach gen failed for protocol {score.protocol_id}: {exc}")

        session.commit()
        return count


# Singleton for use by Flask app
scan_engine = ScanEngine()
