"""
Celvios Token Intelligence Scanner — Configuration
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Central configuration loaded from environment variables."""

    # ── Flask ──────────────────────────────────────────────
    FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "celvios-scanner-dev-key")
    FLASK_PORT = int(os.getenv("FLASK_PORT", "5001"))
    DEBUG = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # ── Database ───────────────────────────────────────────
    DATABASE_PATH = os.getenv("DATABASE_PATH", "./celvios_scanner.db")
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATABASE_PATH}"

    # ── API Keys ───────────────────────────────────────────
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
    ALCHEMY_API_KEY = os.getenv("ALCHEMY_API_KEY", "")
    NEYNAR_API_KEY = os.getenv("NEYNAR_API_KEY", "")
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    ETHERSCAN_API_KEY = os.getenv("ETHERSCAN_API_KEY", "")

    # ── API Base URLs ──────────────────────────────────────
    DEFILLAMA_BASE_URL = "https://api.llama.fi"
    DEFILLAMA_COINS_URL = "https://coins.llama.fi"
    DEXSCREENER_BASE_URL = "https://api.dexscreener.com"
    GITHUB_API_URL = "https://api.github.com"
    SNAPSHOT_GRAPHQL_URL = "https://hub.snapshot.org/graphql"
    NEYNAR_BASE_URL = "https://api.neynar.com/v2"

    # ── Alchemy URLs ──────────────────────────────────────
    @property
    def alchemy_eth_url(self):
        return f"https://eth-mainnet.g.alchemy.com/v2/{self.ALCHEMY_API_KEY}"

    # ── HTTP Settings ──────────────────────────────────────
    HTTP_TIMEOUT = 10  # seconds
    HTTP_MAX_RETRIES = 3
    HTTP_RETRY_DELAYS = [2, 4, 8]  # exponential backoff

    # ── Rate Limits (seconds between requests) ─────────────
    RATE_LIMIT_DEXSCREENER = 0.2
    RATE_LIMIT_GITHUB_NO_TOKEN = 2.0
    RATE_LIMIT_GITHUB_WITH_TOKEN = 0.1
    RATE_LIMIT_ALCHEMY = 0.1
    RATE_LIMIT_NEYNAR = 0.2
    RATE_LIMIT_DEFILLAMA = 0.2

    @property
    def github_rate_limit(self):
        return self.RATE_LIMIT_GITHUB_WITH_TOKEN if self.GITHUB_TOKEN else self.RATE_LIMIT_GITHUB_NO_TOKEN

    # ── Scan Filter Defaults ───────────────────────────────
    MIN_TVL = int(os.getenv("MIN_TVL", "500000"))
    MAX_TVL = int(os.getenv("MAX_TVL", "500000000"))
    MIN_PRICE_DECLINE = int(os.getenv("MIN_PRICE_DECLINE", "40"))
    MAX_SELL_PRESSURE = int(os.getenv("MAX_SELL_PRESSURE", "40"))
    MIN_COMMITS_30D = 1
    EXCLUDE_CATEGORIES = ["CEX", "NFT", "RWA", "Bridge"]

    # ── Logging ────────────────────────────────────────────
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")

    @classmethod
    def validate(cls):
        """Warn about missing optional keys; don't crash."""
        warnings = []
        if not cls.ANTHROPIC_API_KEY:
            warnings.append("ANTHROPIC_API_KEY not set — outreach generation disabled")
        if not cls.ALCHEMY_API_KEY:
            warnings.append("ALCHEMY_API_KEY not set — ENS + wallet analysis disabled")
        if not cls.NEYNAR_API_KEY:
            warnings.append("NEYNAR_API_KEY not set — Farcaster resolution disabled")
        if not cls.GITHUB_TOKEN:
            warnings.append("GITHUB_TOKEN not set — GitHub rate limited to 60 req/hr")
        return warnings


config = Config()
