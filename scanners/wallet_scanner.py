"""
Wallet Scanner — Requires Alchemy API key.
Analyses team wallet holdings and sell pressure.
"""
import asyncio
import logging
from typing import Dict, List, Optional

import httpx

from config import config

logger = logging.getLogger(__name__)

# Known major exchange deposit addresses
EXCHANGE_ADDRESSES = {
    "0x28c6c06298d514db089934071355e5743bf21d60": "Binance",
    "0x71660c4005ba85c37ccec55d0c4493e66fe775d3": "Coinbase",
    "0x2910543af39aba0cd09dbb2d50200b3e800a63d2": "Kraken",
    "0x56eddb7aa87536c09ccc2793473599fd21a8b17f": "Binance US",
    "0x21a31ee1afc51d94c2efccaa2092ad1028285549": "Bybit",
    "0xf89d7b9c864f589bbf53a82105107622b35eaa40": "Bybit",
}


class WalletScanner:
    """Analyze team wallet behavior for sell pressure signals."""

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=config.HTTP_TIMEOUT)

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    # ── Alchemy helpers ────────────────────────────────────

    async def _alchemy_post(self, payload: Dict, retries: int = 0) -> Optional[Dict]:
        """POST to Alchemy Ethereum endpoint."""
        if not config.ALCHEMY_API_KEY:
            return None
        await self._ensure_client()
        url = config.alchemy_eth_url
        try:
            resp = await self.client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if retries < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_RETRY_DELAYS[retries]
                logger.warning("Alchemy retry in %ds: %s", delay, exc)
                await asyncio.sleep(delay)
                return await self._alchemy_post(payload, retries + 1)
            logger.error("Alchemy request failed: %s", exc)
            return None

    # ── Find team wallets ──────────────────────────────────

    async def find_team_wallets(self, protocol_data: Dict) -> List[Dict]:
        """
        Identify team-related wallets from available data.
        Sources: treasury addresses (from DeFiLlama), deployer wallets.
        """
        wallets = []

        # Source 1: Treasury addresses from DeFiLlama
        treasury_addrs = protocol_data.get("treasury_addresses", [])
        for addr in treasury_addrs:
            if isinstance(addr, str) and addr.startswith("0x"):
                wallets.append({
                    "address": addr.lower(),
                    "type": "treasury",
                    "source": "defillama",
                })

        # Source 2: Token contract deployer (if we have token address)
        # This would require Etherscan API — add if ETHERSCAN_API_KEY is set
        token_addr = protocol_data.get("token_address")
        if token_addr and config.ETHERSCAN_API_KEY:
            deployer = await self._get_contract_deployer(token_addr)
            if deployer:
                wallets.append({
                    "address": deployer.lower(),
                    "type": "founder",
                    "source": "etherscan_deployer",
                })

        return wallets

    async def _get_contract_deployer(self, contract_address: str) -> Optional[str]:
        """Fetch the deployer of a contract via Etherscan API."""
        if not config.ETHERSCAN_API_KEY:
            return None
        await self._ensure_client()
        url = (
            f"https://api.etherscan.io/api"
            f"?module=contract&action=getcontractcreation"
            f"&contractaddresses={contract_address}"
            f"&apikey={config.ETHERSCAN_API_KEY}"
        )
        try:
            resp = await self.client.get(url)
            data = resp.json()
            if data.get("status") == "1" and data.get("result"):
                return data["result"][0].get("contractCreator")
        except Exception as exc:
            logger.warning("Etherscan deployer lookup failed: %s", exc)
        return None

    # ── Sell pressure ──────────────────────────────────────

    async def check_sell_pressure(
        self,
        wallet_address: str,
        token_address: str,
        chain: str = "ethereum",
    ) -> Dict:
        """
        Analyze a wallet's token holdings and estimate sell pressure.
        Uses Alchemy to check current balance.
        """
        result = {
            "wallet_address": wallet_address,
            "token_balance": 0,
            "token_balance_usd": 0,
            "sell_pressure_score": 50,  # default moderate
            "last_sell_date": None,
        }

        if not config.ALCHEMY_API_KEY:
            return result

        await asyncio.sleep(config.RATE_LIMIT_ALCHEMY)

        # Get token balances
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "alchemy_getTokenBalances",
            "params": [wallet_address, [token_address] if token_address else "erc20"],
        }
        data = await self._alchemy_post(payload)
        if not data or "result" not in data:
            return result

        balances = data["result"].get("tokenBalances", [])
        for bal in balances:
            if token_address and bal.get("contractAddress", "").lower() == token_address.lower():
                raw_balance = int(bal.get("tokenBalance", "0x0"), 16)
                # Assume 18 decimals (most ERC-20s)
                result["token_balance"] = raw_balance / 1e18
                break

        # Estimate sell pressure based on balance
        # If they still hold tokens → lower sell pressure
        if result["token_balance"] > 0:
            result["sell_pressure_score"] = 10  # holding = good
        else:
            result["sell_pressure_score"] = 70  # no balance = may have sold

        # Check for transfers to exchange addresses (simplified)
        await asyncio.sleep(config.RATE_LIMIT_ALCHEMY)
        transfers = await self._check_exchange_transfers(wallet_address, token_address)
        if transfers.get("has_exchange_transfers"):
            result["sell_pressure_score"] = min(
                90,
                result["sell_pressure_score"] + transfers.get("transfer_count", 0) * 15,
            )
            result["last_sell_date"] = transfers.get("last_transfer_date")

        return result

    async def _check_exchange_transfers(
        self,
        wallet_address: str,
        token_address: str,
    ) -> Dict:
        """Check if wallet has sent tokens to known exchange addresses."""
        if not config.ALCHEMY_API_KEY or not token_address:
            return {"has_exchange_transfers": False}

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "alchemy_getAssetTransfers",
            "params": [{
                "fromAddress": wallet_address,
                "contractAddresses": [token_address],
                "category": ["erc20"],
                "order": "desc",
                "maxCount": "0x14",  # last 20 transfers
            }],
        }
        data = await self._alchemy_post(payload)
        if not data or "result" not in data:
            return {"has_exchange_transfers": False}

        transfers = data["result"].get("transfers", [])
        exchange_transfers = [
            t for t in transfers
            if t.get("to", "").lower() in EXCHANGE_ADDRESSES
        ]

        result = {
            "has_exchange_transfers": len(exchange_transfers) > 0,
            "transfer_count": len(exchange_transfers),
            "last_transfer_date": None,
        }

        if exchange_transfers:
            result["last_transfer_date"] = exchange_transfers[0].get("metadata", {}).get("blockTimestamp")

        return result

    # ── Aggregate for protocol ─────────────────────────────

    async def scan_protocol_wallets(
        self,
        protocol_data: Dict,
        token_address: Optional[str] = None,
    ) -> Dict:
        """
        Full wallet scan for a protocol.
        Returns aggregated sell pressure data.
        """
        wallets = await self.find_team_wallets(protocol_data)
        if not wallets:
            return {
                "wallets_found": 0,
                "avg_sell_pressure": 50,
                "wallet_details": [],
                "team_committed": True,  # assume committed if we can't check
            }

        wallet_results = []
        total_pressure = 0

        for w in wallets:
            pressure = await self.check_sell_pressure(
                w["address"],
                token_address or "",
            )
            pressure["wallet_type"] = w["type"]
            wallet_results.append(pressure)
            total_pressure += pressure["sell_pressure_score"]

        avg_pressure = total_pressure / len(wallets) if wallets else 50

        return {
            "wallets_found": len(wallets),
            "avg_sell_pressure": round(avg_pressure),
            "wallet_details": wallet_results,
            "team_committed": avg_pressure < 30,
        }
