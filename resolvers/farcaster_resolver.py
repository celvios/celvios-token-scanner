"""
Farcaster Resolver — Wallet → Farcaster identity via Neynar.
"""
import asyncio
import logging
from typing import Dict, Optional

import httpx

from config import config

logger = logging.getLogger(__name__)


class FarcasterResolver:
    """Resolve wallet addresses to Farcaster identities using Neynar."""

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(
                timeout=config.HTTP_TIMEOUT,
                headers={
                    "Accept": "application/json",
                    "api_key": config.NEYNAR_API_KEY,
                },
            )

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    async def resolve(self, wallet_address: str) -> Optional[Dict]:
        """
        Look up a Farcaster user by their verified Ethereum address.
        Returns user profile data or None.
        """
        if not config.NEYNAR_API_KEY:
            return None

        await self._ensure_client()
        await asyncio.sleep(config.RATE_LIMIT_NEYNAR)

        url = f"{config.NEYNAR_BASE_URL}/farcaster/user/by-verification"
        params = {"address": wallet_address}

        try:
            resp = await self.client.get(url, params=params)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            data = resp.json()

            user = data.get("user")
            if not user:
                return None

            profile = {
                "username": user.get("username"),
                "display_name": user.get("display_name"),
                "fid": user.get("fid"),
                "follower_count": user.get("follower_count", 0),
                "pfp_url": user.get("pfp_url"),
                "bio": (user.get("profile", {}).get("bio", {}).get("text", "")),
                "verified_addresses": user.get("verified_addresses", {}).get("eth_addresses", []),
                "profile_url": f"https://warpcast.com/{user.get('username', '')}",
            }

            logger.info(
                "Farcaster resolved: %s → @%s (%d followers)",
                wallet_address,
                profile["username"],
                profile["follower_count"],
            )
            return profile

        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                logger.warning("Neynar API error for %s: %s", wallet_address, exc)
            return None
        except Exception as exc:
            logger.warning("Farcaster resolution failed for %s: %s", wallet_address, exc)
            return None

    async def batch_resolve(self, addresses: list) -> Dict[str, Optional[Dict]]:
        """Resolve multiple addresses to Farcaster profiles."""
        results = {}
        for addr in addresses:
            results[addr] = await self.resolve(addr)
        return results
