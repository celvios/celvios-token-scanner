"""
GitHub Resolver — Protocol → GitHub team members' personal handles.
"""
import logging
from typing import Dict, List

from scanners.github_scanner import GitHubScanner

logger = logging.getLogger(__name__)


class GitHubResolver:
    """Resolve GitHub org members to personal contact handles."""

    def __init__(self, github_scanner: GitHubScanner = None):
        self.scanner = github_scanner or GitHubScanner()

    async def close(self):
        await self.scanner.close()

    async def resolve_team_from_github(
        self,
        github_urls: List[str],
    ) -> List[Dict]:
        """
        For each GitHub URL, find org members and extract their
        personal Twitter handles from GitHub profiles.

        Returns list of identity dicts:
        [{
            platform: 'twitter' | 'github',
            handle: str,
            display_name: str,
            followers: int,
            bio: str,
            profile_url: str,
            match_confidence: 'HIGH',
            source: 'github_org_member',
        }]
        """
        identities = []

        for url in github_urls:
            parsed = self.scanner.parse_github_url(url)
            if not parsed:
                continue

            owner, repo = parsed

            # Fetch org members (works for org-level or repo owner)
            members = await self.scanner.get_org_members(owner)
            for member in members:
                # GitHub profile identity
                identities.append({
                    "platform": "github",
                    "handle": member.get("username"),
                    "display_name": member.get("name") or member.get("username"),
                    "followers": member.get("followers", 0),
                    "bio": member.get("bio", ""),
                    "profile_url": member.get("profile_url", ""),
                    "match_confidence": "HIGH",
                    "source": "github_org_member",
                })

                # If they have a Twitter linked in GitHub profile
                twitter = member.get("twitter")
                if twitter:
                    identities.append({
                        "platform": "twitter",
                        "handle": twitter,
                        "display_name": member.get("name") or twitter,
                        "followers": 0,  # unknown from GitHub
                        "bio": "",
                        "profile_url": f"https://twitter.com/{twitter}",
                        "match_confidence": "HIGH",
                        "source": "github_profile_twitter",
                    })

        logger.info("GitHub resolver found %d identities", len(identities))
        return identities
