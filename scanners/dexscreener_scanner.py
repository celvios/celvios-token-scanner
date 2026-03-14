"""
DexScreener Scanner — Free API, no key required (300 req/min).
Token price, volume, liquidity, and trading activity.
"""
import asyncio
import logging
from typing import Dict, List, Optional

import httpx

from config import config

logger = logging.getLogger(__name__)


class DexScreenerScanner:
    """Interact with the DexScreener API for token market data."""

    BASE_URL = config.DEXSCREENER_BASE_URL

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(
                timeout=config.HTTP_TIMEOUT,
                headers={"Accept": "application/json"},
            )

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    async def _get(self, url: str, retries: int = 0) -> Optional[Dict]:
        await self._ensure_client()
        try:
            resp = await self.client.get(url)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if retries < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_RETRY_DELAYS[retries]
                logger.warning("DexScreener retry in %ds: %s", delay, exc)
                await asyncio.sleep(delay)
                return await self._get(url, retries + 1)
            logger.error("DexScreener request failed: %s — %s", url, exc)
            return None

    # ── Token data ─────────────────────────────────────────

    async def get_token_data(
        self,
        token_address: Optional[str] = None,
        token_symbol: Optional[str] = None,
        chain: Optional[str] = None,
    ) -> Optional[Dict]:
        """
        Fetch token market data. Prefers address lookup; falls back to search.
        Returns best-liquidity pair data.
        """
        await asyncio.sleep(config.RATE_LIMIT_DEXSCREENER)

        pairs = []

        if token_address and token_address != "null":
            data = await self._get(f"{self.BASE_URL}/latest/dex/tokens/{token_address}")
            if data:
                pairs = data.get("pairs") or []
        
        # Fallback: search by symbol
        if not pairs and token_symbol:
            data = await self._get(f"{self.BASE_URL}/latest/dex/search?q={token_symbol}")
            if data:
                pairs = data.get("pairs") or []

        if not pairs:
            return None

        # Filter by chain if provided
        if chain:
            chain_lower = chain.lower()
            chain_pairs = [p for p in pairs if (p.get("chainId") or "").lower() == chain_lower]
            if chain_pairs:
                pairs = chain_pairs

        # Pick highest-liquidity pair
        best_pair = max(pairs, key=lambda p: (p.get("liquidity") or {}).get("usd") or 0)

        price_change = best_pair.get("priceChange") or {}
        txns = best_pair.get("txns") or {}
        h24_txns = txns.get("h24") or {}
        liquidity = best_pair.get("liquidity") or {}

        return {
            "price_usd": _safe_float(best_pair.get("priceUsd")),
            "price_change_5m": _safe_float(price_change.get("m5")),
            "price_change_1h": _safe_float(price_change.get("h1")),
            "price_change_6h": _safe_float(price_change.get("h6")),
            "price_change_24h": _safe_float(price_change.get("h24")),
            "volume_24h": _safe_float(best_pair.get("volume", {}).get("h24")),
            "liquidity_usd": _safe_float(liquidity.get("usd")),
            "buys_24h": h24_txns.get("buys", 0),
            "sells_24h": h24_txns.get("sells", 0),
            "pair_address": best_pair.get("pairAddress"),
            "dex_id": best_pair.get("dexId"),
            "chain_id": best_pair.get("chainId"),
            "fdv": _safe_float(best_pair.get("fdv")),
            "pair_created_at": best_pair.get("pairCreatedAt"),
            "base_token_name": (best_pair.get("baseToken") or {}).get("name"),
            "base_token_symbol": (best_pair.get("baseToken") or {}).get("symbol"),
        }

    # ── Price metrics ──────────────────────────────────────

    def calculate_price_metrics(
        self,
        current_data: Dict,
        price_history: List[Dict],
    ) -> Dict:
        """
        Calculate price decline from 90d high and volume metrics.
        price_history comes from DeFiLlama coins API:
            [{timestamp, price}, ...]
        current_data comes from get_token_data().
        """
        price_current = current_data.get("price_usd") or 0

        # 90d high from DeFiLlama price history
        price_90d_high = 0
        price_30d_high = 0

        if price_history:
            # Each entry: {timestamp: unix, price: float}
            prices = [entry.get("price", 0) for entry in price_history if entry.get("price")]
            if prices:
                price_90d_high = max(prices)
                # Last 30 entries for 30d high
                price_30d_high = max(prices[-30:]) if len(prices) >= 30 else max(prices)

        price_down_from_ath = 0
        if price_90d_high > 0 and price_current > 0:
            price_down_from_ath = round(
                ((price_90d_high - price_current) / price_90d_high) * 100, 2
            )

        return {
            "price_current": price_current,
            "price_90d_high": price_90d_high,
            "price_30d_high": price_30d_high,
            "price_change_24h_pct": current_data.get("price_change_24h") or 0,
            "price_down_from_ath": max(0, price_down_from_ath),
            "volume_24h": current_data.get("volume_24h") or 0,
            "liquidity_usd": current_data.get("liquidity_usd") or 0,
        }

    def is_token_underperforming(self, metrics: Dict) -> bool:
        """Check if token meets underperformance criteria."""
        price_down = metrics.get("price_down_from_ath", 0)
        volume_drop = metrics.get("volume_change_pct", 0)
        liquidity = metrics.get("liquidity_usd", 0)

        return price_down > 40 and (volume_drop < -50 or liquidity < 100000)


def _safe_float(val) -> float:
    """Safely convert a value to float."""
    if val is None:
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0
