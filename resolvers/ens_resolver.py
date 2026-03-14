"""
ENS Resolver — Wallet → ENS name via Alchemy.
"""
import asyncio
import logging
from typing import Dict, Optional

import httpx

from config import config

logger = logging.getLogger(__name__)


class ENSResolver:
    """Resolve wallet addresses to ENS names using Alchemy."""

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=config.HTTP_TIMEOUT)

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    async def resolve(self, wallet_address: str) -> Optional[str]:
        """
        Reverse-resolve a wallet address to an ENS name.
        Returns the ENS name or None.
        """
        if not config.ALCHEMY_API_KEY:
            return None

        await self._ensure_client()
        await asyncio.sleep(config.RATE_LIMIT_ALCHEMY)

        url = config.alchemy_eth_url
        # Use the standard reverse resolution pattern
        # Construct the namehash for addr.reverse
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "alchemy_resolveName",
            "params": [wallet_address],
        }

        # Fallback: use eth_call to the ENS reverse registrar
        # We'll use a simpler approach — the Alchemy-specific endpoint
        try:
            # Try the simple Alchemy lookup name endpoint
            lookup_url = f"{config.alchemy_eth_url}"
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "alchemy_resolveName",
                "params": [wallet_address],
            }
            resp = await self.client.post(lookup_url, json=payload)
            data = resp.json()

            if data.get("result"):
                ens_name = data["result"]
                logger.info("ENS resolved: %s → %s", wallet_address, ens_name)
                return ens_name

        except Exception as exc:
            logger.debug("ENS Alchemy lookup failed, trying fallback: %s", exc)

        # Fallback: standard reverse resolution via eth_call
        try:
            # Reverse resolver address
            reverse_node = _addr_to_reverse_node(wallet_address)
            payload = {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "eth_call",
                "params": [{
                    "to": "0xa58E81fe9b61B5c3fE2AFD33CF304c454AbFc7Cb",  # ENS Universal Resolver
                    "data": f"0x691f3431{reverse_node}",  # name(bytes32)
                }, "latest"],
            }
            resp = await self.client.post(url, json=payload)
            data = resp.json()
            result = data.get("result", "0x")

            if result and result != "0x" and len(result) > 66:
                # Decode the name from ABI-encoded response
                ens_name = _decode_ens_name(result)
                if ens_name:
                    logger.info("ENS resolved (fallback): %s → %s", wallet_address, ens_name)
                    return ens_name

        except Exception as exc:
            logger.debug("ENS fallback lookup failed: %s", exc)

        return None

    async def batch_resolve(self, addresses: list) -> Dict[str, Optional[str]]:
        """Resolve multiple addresses to ENS names."""
        results = {}
        for addr in addresses:
            results[addr] = await self.resolve(addr)
        return results


def _addr_to_reverse_node(address: str) -> str:
    """Convert address to the reverse node hash for ENS lookup."""
    try:
        import hashlib
        addr = address.lower().replace("0x", "")
        # Simple reverse node construction
        label = addr + ".addr.reverse"
        return "0x" + hashlib.sha256(label.encode()).hexdigest()
    except Exception:
        return "0x" + "0" * 64


def _decode_ens_name(hex_data: str) -> Optional[str]:
    """Try to decode an ENS name from hex-encoded ABI response."""
    try:
        # Skip function selector and offset
        raw = bytes.fromhex(hex_data[2:])
        # Find string data: skip 32-byte offset pointer, read 32-byte length
        if len(raw) >= 96:
            length = int.from_bytes(raw[32:64], 'big')
            if 0 < length < 256:
                name = raw[64:64 + length].decode('utf-8', errors='ignore').strip('\x00')
                if name and '.' in name:
                    return name
    except Exception:
        pass
    return None
