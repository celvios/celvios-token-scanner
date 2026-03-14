"""
GitHub Scanner — Free (60 req/hr) or with token (5000 req/hr).
Measures development activity via commits, releases, and repo metadata.
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import httpx

from config import config

logger = logging.getLogger(__name__)


class GitHubScanner:
    """Check development activity for protocol GitHub repositories."""

    BASE_URL = config.GITHUB_API_URL

    def __init__(self):
        self.client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self):
        if self.client is None or self.client.is_closed:
            headers = {"Accept": "application/vnd.github.v3+json"}
            if config.GITHUB_TOKEN:
                headers["Authorization"] = f"token {config.GITHUB_TOKEN}"
            self.client = httpx.AsyncClient(
                timeout=config.HTTP_TIMEOUT,
                headers=headers,
            )

    async def close(self):
        if self.client and not self.client.is_closed:
            await self.client.aclose()

    async def _get(self, url: str, retries: int = 0) -> Optional:
        await self._ensure_client()
        try:
            resp = await self.client.get(url)
            # Handle rate limiting
            if resp.status_code == 403:
                remaining = resp.headers.get("X-RateLimit-Remaining", "0")
                if remaining == "0":
                    reset_at = int(resp.headers.get("X-RateLimit-Reset", "0"))
                    wait = max(reset_at - int(datetime.now(timezone.utc).timestamp()), 1)
                    logger.warning("GitHub rate limited, waiting %ds", min(wait, 60))
                    await asyncio.sleep(min(wait, 60))
                    return await self._get(url, retries)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if retries < config.HTTP_MAX_RETRIES:
                delay = config.HTTP_RETRY_DELAYS[retries]
                logger.warning("GitHub retry in %ds: %s", delay, exc)
                await asyncio.sleep(delay)
                return await self._get(url, retries + 1)
            logger.error("GitHub request failed: %s — %s", url, exc)
            return None

    # ── URL parsing ────────────────────────────────────────

    @staticmethod
    def parse_github_url(url: str) -> Optional[Tuple[str, str]]:
        """
        Parse GitHub URL to (owner, repo).
        Handles:
          https://github.com/owner/repo
          https://github.com/owner/repo.git
          https://github.com/owner  (org-level → returns (owner, None))
        """
        if not url:
            return None
        url = url.rstrip("/").replace(".git", "")
        match = re.match(r"https?://github\.com/([^/]+)(?:/([^/]+))?", url)
        if match:
            owner = match.group(1)
            repo = match.group(2)  # May be None for org-level
            return (owner, repo)
        return None

    # ── Repo activity ──────────────────────────────────────

    async def get_repo_activity(self, owner: str, repo: str) -> Dict:
        """Fetch activity metrics for a single repo."""
        await asyncio.sleep(config.github_rate_limit)

        result = {
            "commits_30d": 0,
            "stars": 0,
            "last_push": None,
            "open_issues": 0,
            "latest_release": None,
            "is_active": False,
        }

        # Commits in last 30 days
        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        commits = await self._get(
            f"{self.BASE_URL}/repos/{owner}/{repo}/commits?since={since}&per_page=100"
        )
        if isinstance(commits, list):
            result["commits_30d"] = len(commits)

        # Repo metadata
        await asyncio.sleep(config.github_rate_limit)
        repo_data = await self._get(f"{self.BASE_URL}/repos/{owner}/{repo}")
        if repo_data and isinstance(repo_data, dict):
            result["stars"] = repo_data.get("stargazers_count", 0)
            result["last_push"] = repo_data.get("pushed_at")
            result["open_issues"] = repo_data.get("open_issues_count", 0)

        # Recent releases
        await asyncio.sleep(config.github_rate_limit)
        releases = await self._get(f"{self.BASE_URL}/repos/{owner}/{repo}/releases?per_page=3")
        if isinstance(releases, list) and releases:
            result["latest_release"] = releases[0].get("published_at")

        result["is_active"] = result["commits_30d"] > 0
        return result

    # ── Org member discovery ───────────────────────────────

    async def get_org_members(self, org: str) -> List[Dict]:
        """Fetch public members of a GitHub org with their profiles."""
        await asyncio.sleep(config.github_rate_limit)
        members = await self._get(f"{self.BASE_URL}/orgs/{org}/public_members?per_page=30")
        if not isinstance(members, list):
            return []

        profiles = []
        for member in members[:10]:  # Limit to first 10 to save rate limit
            await asyncio.sleep(config.github_rate_limit)
            username = member.get("login")
            if not username:
                continue
            user_data = await self._get(f"{self.BASE_URL}/users/{username}")
            if user_data and isinstance(user_data, dict):
                profiles.append({
                    "username": username,
                    "name": user_data.get("name"),
                    "twitter": user_data.get("twitter_username"),
                    "bio": user_data.get("bio"),
                    "followers": user_data.get("followers", 0),
                    "profile_url": user_data.get("html_url"),
                })
        return profiles

    # ── Multi-repo scan ────────────────────────────────────

    async def scan_protocol_github(self, github_urls: List[str]) -> Dict:
        """
        Scan all GitHub repos for a protocol and aggregate metrics.
        Returns combined activity data.
        """
        if not github_urls:
            return {
                "github_commits_30d": 0,
                "github_last_push": None,
                "github_stars": 0,
                "is_actively_developing": False,
                "org_members": [],
            }

        total_commits = 0
        total_stars = 0
        latest_push = None
        org_members = []

        for url in github_urls:
            parsed = self.parse_github_url(url)
            if not parsed:
                continue

            owner, repo = parsed

            if repo:
                # Repo-level URL
                activity = await self.get_repo_activity(owner, repo)
                total_commits += activity["commits_30d"]
                total_stars += activity["stars"]
                push = activity["last_push"]
                if push and (latest_push is None or push > latest_push):
                    latest_push = push
            else:
                # Org-level URL — try to get members for identity resolution
                org_members = await self.get_org_members(owner)

        return {
            "github_commits_30d": total_commits,
            "github_last_push": latest_push,
            "github_stars": total_stars,
            "is_actively_developing": total_commits >= 5,
            "org_members": org_members,
        }
