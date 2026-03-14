"""
DeFiLlama Scanner — Free API, no key required.
Fetches all protocols, TVL data, historical prices.
"""
import asyncio
import logging
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

import httpx

from config import config
from database import get_session
from models import Protocol, ProtocolMetrics, json_dumps

logger = logging.getLogger(__name__)


class DeFiLlamaScanner:
    """Interact with the DeFiLlama API for protocol and TVL data."""

    BASE_URL = config.DEFILLAMA_BASE_URL
    COINS_URL = config.DEFILLAMA_COINS_URL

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
        """GET with retries and exponential backoff."""
        await self._ensure_client()
        try:
            resp = await self.client.get(url)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if retries < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_RETRY_DELAYS[retries]
                logger.warning("DeFiLlama request failed (%s), retry in %ds: %s", exc, delay, url)
                await asyncio.sleep(delay)
                return await self._get(url, retries + 1)
            logger.error("DeFiLlama request failed after retries: %s — %s", url, exc)
            return None

    # ── Protocol list ──────────────────────────────────────

    async def fetch_all_protocols(self) -> List[Dict]:
        """Fetch and filter all protocols from /protocols endpoint."""
        data = await self._get(f"{self.BASE_URL}/protocols")
        if not data:
            return []

        filtered = []
        for p in data:
            tvl = p.get("tvl") or 0
            category = p.get("category", "") or ""
            twitter = p.get("twitter", "") or ""
            github = p.get("github") or []
            name = p.get("name", "")

            # Apply filters
            if tvl < config.MIN_TVL or tvl > config.MAX_TVL:
                continue
            if category in config.EXCLUDE_CATEGORIES:
                continue
            if not twitter and not github:
                continue

            filtered.append(p)

        logger.info("DeFiLlama: fetched %d protocols, %d after filtering", len(data), len(filtered))
        return filtered

    # ── Protocol detail ────────────────────────────────────

    async def fetch_protocol_detail(self, slug: str) -> Optional[Dict]:
        """Fetch detailed protocol data including TVL history."""
        await asyncio.sleep(config.RATE_LIMIT_DEFILLAMA)
        data = await self._get(f"{self.BASE_URL}/protocol/{slug}")
        return data

    # ── TVL trend ──────────────────────────────────────────

    def calculate_tvl_trend(self, tvl_history: List[Dict]) -> Dict:
        """Calculate TVL trends from historical array [{date, totalLiquidityUSD}]."""
        if not tvl_history:
            return {
                "tvl_current": 0, "tvl_7d_ago": 0, "tvl_30d_ago": 0, "tvl_60d_ago": 0,
                "tvl_change_7d_pct": 0, "tvl_change_30d_pct": 0,
            }

        now_ts = time.time()

        def find_closest(target_ts):
            closest = min(tvl_history, key=lambda x: abs(x.get("date", 0) - target_ts))
            return closest.get("totalLiquidityUSD", 0)

        tvl_current = tvl_history[-1].get("totalLiquidityUSD", 0) if tvl_history else 0
        tvl_7d = find_closest(now_ts - 7 * 86400)
        tvl_30d = find_closest(now_ts - 30 * 86400)
        tvl_60d = find_closest(now_ts - 60 * 86400)

        def pct_change(old, new):
            if not old or old == 0:
                return 0
            return round(((new - old) / old) * 100, 2)

        return {
            "tvl_current": round(tvl_current, 2),
            "tvl_7d_ago": round(tvl_7d, 2),
            "tvl_30d_ago": round(tvl_30d, 2),
            "tvl_60d_ago": round(tvl_60d, 2),
            "tvl_change_7d_pct": pct_change(tvl_7d, tvl_current),
            "tvl_change_30d_pct": pct_change(tvl_30d, tvl_current),
        }

    # ── Price history ──────────────────────────────────────

    async def get_price_history(self, coingecko_id: str, days: int = 90) -> List[Dict]:
        """Fetch historical prices via DeFiLlama coins API."""
        if not coingecko_id:
            return []
        await asyncio.sleep(config.RATE_LIMIT_DEFILLAMA)
        start = int(time.time()) - (days * 86400)
        url = f"{self.COINS_URL}/chart/coingecko:{coingecko_id}?start={start}&span={days}&period=1d"
        data = await self._get(url)
        if data and "coins" in data:
            key = f"coingecko:{coingecko_id}"
            return data["coins"].get(key, {}).get("prices", [])
        return []

    async def get_current_price(self, coingecko_id: str) -> Optional[float]:
        """Fetch current price for a token by its CoinGecko ID."""
        if not coingecko_id:
            return None
        url = f"{self.COINS_URL}/prices/current/coingecko:{coingecko_id}"
        data = await self._get(url)
        if data and "coins" in data:
            key = f"coingecko:{coingecko_id}"
            return data["coins"].get(key, {}).get("price")
        return None

    # ── Database seeding ───────────────────────────────────

    async def seed_database(self, log_callback=None) -> int:
        """Seed/refresh all protocols from DeFiLlama into the database."""
        protocols = await self.fetch_all_protocols()
        if not protocols:
            logger.warning("No protocols fetched from DeFiLlama")
            return 0

        session = get_session()
        count = 0

        try:
            for p in protocols:
                slug = p.get("slug", "")
                if not slug:
                    continue

                # Upsert protocol
                existing = session.query(Protocol).filter_by(slug=slug).first()
                if existing:
                    proto = existing
                else:
                    proto = Protocol(slug=slug)
                    session.add(proto)

                proto.name = p.get("name", "")
                proto.category = p.get("category", "")
                proto.chains = json_dumps(p.get("chains", []))
                proto.description = p.get("description", "")
                proto.website_url = p.get("url", "")
                proto.twitter_handle = (p.get("twitter") or "").replace("https://twitter.com/", "").strip("/")
                proto.github_urls = json_dumps(p.get("github") or [])
                proto.logo_url = p.get("logo", "")
                proto.token_symbol = p.get("symbol", "")
                proto.coingecko_id = p.get("gecko_id", "")
                proto.token_address = p.get("address", "")

                session.flush()
                count += 1

                if count % 50 == 0:
                    msg = f"Seeded {count}/{len(protocols)} protocols"
                    logger.info(msg)
                    if log_callback:
                        log_callback(msg)

            session.commit()
            msg = f"DeFiLlama: seeded {count} protocols"
            logger.info(msg)
            if log_callback:
                log_callback(msg)

        except Exception:
            session.rollback()
            logger.exception("Error seeding DeFiLlama data")
            raise
        finally:
            session.close()

        return count

    async def update_protocol_metrics(self, protocol: Protocol, log_callback=None) -> Optional[Dict]:
        """Fetch detailed data for a single protocol and compute TVL trends."""
        detail = await self.fetch_protocol_detail(protocol.slug)
        if not detail:
            return None

        tvl_history = detail.get("tvl", [])
        tvl_trend = self.calculate_tvl_trend(tvl_history)

        # Extract treasury addresses if present
        treasury = detail.get("treasury", {})
        treasury_addrs = []
        if isinstance(treasury, dict):
            for chain_data in treasury.values():
                if isinstance(chain_data, dict):
                    for addr_list in chain_data.values():
                        if isinstance(addr_list, list):
                            treasury_addrs.extend(addr_list)
                        elif isinstance(addr_list, str):
                            treasury_addrs.append(addr_list)

        return {
            **tvl_trend,
            "treasury_addresses": treasury_addrs,
            "raises": detail.get("raises", []),
        }
