"""
Team Resolver — Orchestrates identity resolution across all sub-resolvers.
Finds who to contact for each protocol.
"""
import logging
from typing import List, Optional

from database import get_session
from models import Protocol, TeamWallet, TeamIdentity, json_loads
from resolvers.ens_resolver import ENSResolver
from resolvers.farcaster_resolver import FarcasterResolver
from resolvers.github_resolver import GitHubResolver

logger = logging.getLogger(__name__)


class TeamResolver:
    """
    Multi-source team identity resolution.
    Priority: verified cross-references > personal handles > official accounts.
    """

    def __init__(self):
        self.ens = ENSResolver()
        self.farcaster = FarcasterResolver()
        self.github = GitHubResolver()

    async def close(self):
        await self.ens.close()
        await self.farcaster.close()
        await self.github.close()

    async def resolve_protocol_team(
        self,
        protocol_id: int,
        log_callback=None,
    ) -> List[dict]:
        """
        Full identity resolution pipeline for a protocol.
        Stores results in team_identities table.
        Returns sorted list of contacts.
        """
        session = get_session()
        try:
            protocol = session.query(Protocol).get(protocol_id)
            if not protocol:
                return []

            identities = []

            # ── Step 1: Direct Twitter from DeFiLlama ──────
            if protocol.twitter_handle:
                identities.append({
                    "protocol_id": protocol_id,
                    "wallet_address": None,
                    "platform": "twitter",
                    "handle": protocol.twitter_handle,
                    "display_name": protocol.name,
                    "followers": 0,
                    "bio": protocol.description or "",
                    "profile_url": f"https://twitter.com/{protocol.twitter_handle}",
                    "match_confidence": "MEDIUM",
                })

            # ── Step 2: GitHub org → team members ──────────
            github_urls = json_loads(protocol.github_urls)
            if github_urls:
                msg = f"Resolving GitHub team for {protocol.name}"
                logger.info(msg)
                if log_callback:
                    log_callback(msg)
                github_identities = await self.github.resolve_team_from_github(github_urls)
                for gi in github_identities:
                    gi["protocol_id"] = protocol_id
                    gi["wallet_address"] = None
                identities.extend(github_identities)

            # ── Step 3: ENS resolution for team wallets ────
            wallets = session.query(TeamWallet).filter_by(protocol_id=protocol_id).all()
            wallet_addresses = [w.wallet_address for w in wallets if w.wallet_address]

            for addr in wallet_addresses:
                ens_name = await self.ens.resolve(addr)
                if ens_name:
                    identities.append({
                        "protocol_id": protocol_id,
                        "wallet_address": addr,
                        "platform": "ens",
                        "handle": ens_name,
                        "display_name": ens_name,
                        "followers": 0,
                        "bio": "",
                        "profile_url": f"https://app.ens.domains/name/{ens_name}",
                        "match_confidence": "HIGH",
                    })

            # ── Step 4: Farcaster resolution ───────────────
            for addr in wallet_addresses:
                fc_profile = await self.farcaster.resolve(addr)
                if fc_profile:
                    identities.append({
                        "protocol_id": protocol_id,
                        "wallet_address": addr,
                        "platform": "farcaster",
                        "handle": fc_profile["username"],
                        "display_name": fc_profile.get("display_name", ""),
                        "followers": fc_profile.get("follower_count", 0),
                        "bio": fc_profile.get("bio", ""),
                        "profile_url": fc_profile.get("profile_url", ""),
                        "match_confidence": "HIGH",
                    })

            # ── Step 5: Cross-reference + upgrade to VERIFIED ─
            identities = _cross_reference(identities)

            # ── Store in database ──────────────────────────
            # Clear old identities for this protocol
            session.query(TeamIdentity).filter_by(protocol_id=protocol_id).delete()

            for ident in identities:
                ti = TeamIdentity(
                    protocol_id=ident["protocol_id"],
                    wallet_address=ident.get("wallet_address"),
                    platform=ident["platform"],
                    handle=ident["handle"],
                    display_name=ident.get("display_name", ""),
                    followers=ident.get("followers", 0),
                    bio=ident.get("bio", ""),
                    profile_url=ident.get("profile_url", ""),
                    match_confidence=ident.get("match_confidence", "LOW"),
                )
                session.add(ti)

            session.commit()

            msg = f"Resolved {len(identities)} identities for {protocol.name}"
            logger.info(msg)
            if log_callback:
                log_callback(msg)

            # Sort: VERIFIED first, then personal, then by followers
            identities.sort(key=_identity_sort_key, reverse=True)
            return identities

        except Exception:
            session.rollback()
            logger.exception("Team resolution failed for protocol %d", protocol_id)
            return []
        finally:
            session.close()


def _cross_reference(identities: List[dict]) -> List[dict]:
    """
    If the same username appears on multiple platforms,
    upgrade confidence to VERIFIED.
    """
    handles = {}
    for ident in identities:
        handle = (ident.get("handle") or "").lower()
        if handle:
            handles.setdefault(handle, []).append(ident)

    for handle, idents in handles.items():
        if len(idents) > 1:
            platforms = {i["platform"] for i in idents}
            if len(platforms) > 1:
                for i in idents:
                    i["match_confidence"] = "VERIFIED"

    return identities


def _identity_sort_key(ident: dict) -> tuple:
    """Sort key: confidence tier → personal → followers."""
    confidence_order = {"VERIFIED": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
    conf = confidence_order.get(ident.get("match_confidence", "LOW"), 0)
    # Personal accounts (not official) are more valuable
    is_personal = 1 if ident.get("source") in ("github_profile_twitter", "github_org_member") else 0
    followers = ident.get("followers", 0)
    return (conf, is_personal, followers)
