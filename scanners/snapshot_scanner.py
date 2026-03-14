"""
Snapshot Scanner — Free GraphQL API.
Checks DAO governance activity via Snapshot proposals.
"""
import asyncio
import logging
import time
from typing import Dict, List, Optional

import httpx

from config import config

logger = logging.getLogger(__name__)


class SnapshotScanner:
    """Query Snapshot governance data via GraphQL."""

    GRAPHQL_URL = config.SNAPSHOT_GRAPHQL_URL

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(
                timeout=config.HTTP_TIMEOUT,
                headers={"Content-Type": "application/json"},
            )

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    async def _query(self, query: str, retries: int = 0) -> Optional[Dict]:
        """Execute a GraphQL query against Snapshot hub."""
        await self._ensure_client()
        try:
            resp = await self.client.post(
                self.GRAPHQL_URL,
                json={"query": query},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("data")
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if retries < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_RETRY_DELAYS[retries]
                logger.warning("Snapshot retry in %ds: %s", delay, exc)
                await asyncio.sleep(delay)
                return await self._query(query, retries + 1)
            logger.error("Snapshot query failed: %s", exc)
            return None

    # ── Find space ─────────────────────────────────────────

    async def find_space(
        self,
        protocol_name: str,
        twitter: Optional[str] = None,
    ) -> Optional[str]:
        """
        Search for a Snapshot space by protocol name or twitter handle.
        Returns the space ID or None.
        """
        search_terms = [protocol_name.lower().replace(" ", "")]
        if twitter:
            clean = twitter.lstrip("@").lower()
            if clean and clean not in search_terms:
                search_terms.append(clean)

        for term in search_terms:
            query = """
            {
              spaces(
                first: 5,
                where: { id_contains: "%s" }
              ) {
                id
                name
                proposalsCount
                followersCount
              }
            }
            """ % term

            data = await self._query(query)
            if data and data.get("spaces"):
                spaces = data["spaces"]
                # Return best match — highest proposal count
                best = max(spaces, key=lambda s: s.get("proposalsCount", 0))
                logger.info("Snapshot: found space '%s' for term '%s'", best["id"], term)
                return best["id"]

            await asyncio.sleep(0.5)

        return None

    # ── Governance activity ────────────────────────────────

    async def get_governance_activity(self, space_id: Optional[str]) -> Dict:
        """
        Fetch governance activity for a Snapshot space.
        Returns proposal count, recency, and voter engagement.
        """
        default = {
            "snapshot_proposals_90d": 0,
            "snapshot_last_vote": None,
            "snapshot_active_voters": 0,
            "governance_active": False,
            "snapshot_space": space_id,
        }

        if not space_id:
            return default

        query = """
        {
          proposals(
            first: 10,
            where: { space: "%s" },
            orderBy: "created",
            orderDirection: desc
          ) {
            id
            title
            created
            end
            votes
            state
          }
        }
        """ % space_id

        data = await self._query(query)
        if not data or not data.get("proposals"):
            return default

        proposals = data["proposals"]
        now_ts = int(time.time())
        ninety_days_ago = now_ts - (90 * 86400)

        # Count proposals in last 90 days
        recent = [p for p in proposals if (p.get("created") or 0) >= ninety_days_ago]
        proposals_90d = len(recent)

        # Last proposal date
        last_vote = None
        if proposals:
            last_created = proposals[0].get("created", 0)
            if last_created:
                from datetime import datetime, timezone
                last_vote = datetime.fromtimestamp(last_created, tz=timezone.utc).isoformat()

        # Average votes
        vote_counts = [p.get("votes", 0) for p in recent if p.get("votes")]
        avg_votes = int(sum(vote_counts) / len(vote_counts)) if vote_counts else 0

        is_active = proposals_90d > 0 and avg_votes > 10

        return {
            "snapshot_proposals_90d": proposals_90d,
            "snapshot_last_vote": last_vote,
            "snapshot_active_voters": avg_votes,
            "governance_active": is_active,
            "snapshot_space": space_id,
        }
