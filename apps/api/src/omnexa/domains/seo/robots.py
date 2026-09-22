"""Robots.txt and sitemap.xml parsers."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass
class AgentRules:
    allow: list[str] = field(default_factory=list)
    disallow: list[str] = field(default_factory=list)
    crawl_delay: float | None = None


class RobotsTxtParser:
    """Parses robots.txt and evaluates path permissions and sitemaps."""

    def __init__(self, content: str = "") -> None:
        self.rules_by_agent: dict[str, AgentRules] = {}
        self.sitemaps: list[str] = []
        if content:
            self.parse(content)

    def parse(self, content: str) -> None:
        current_agents: list[str] = []
        for line in content.splitlines():
            clean_line = line.split("#", 1)[0].strip()
            if not clean_line or ":" not in clean_line:
                continue

            directive, value = clean_line.split(":", 1)
            directive = directive.strip().lower()
            val = value.strip()

            if directive == "user-agent":
                agent_name = val.lower()
                if not current_agents or directive != "user-agent":
                    current_agents = [agent_name]
                else:
                    current_agents.append(agent_name)
                for a in current_agents:
                    if a not in self.rules_by_agent:
                        self.rules_by_agent[a] = AgentRules()
            elif directive == "disallow":
                if not current_agents:
                    continue
                for a in current_agents:
                    if val:
                        self.rules_by_agent[a].disallow.append(val)
            elif directive == "allow":
                if not current_agents:
                    continue
                for a in current_agents:
                    if val:
                        self.rules_by_agent[a].allow.append(val)
            elif directive == "crawl-delay":
                if not current_agents:
                    continue
                try:
                    delay = float(val)
                    for a in current_agents:
                        self.rules_by_agent[a].crawl_delay = delay
                except ValueError:
                    pass
            elif directive == "sitemap":
                if val and val not in self.sitemaps:
                    self.sitemaps.append(val)

    def is_allowed(self, user_agent: str, url_or_path: str) -> bool:
        """Check if a URL or path is allowed for the specified user agent."""
        parsed = urlparse(url_or_path)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        ua_lower = user_agent.lower()
        matched_rules: AgentRules | None = None

        # Look for exact or token match in registered agents
        for agent_key in self.rules_by_agent:
            if agent_key != "*" and (agent_key in ua_lower or ua_lower in agent_key):
                matched_rules = self.rules_by_agent[agent_key]
                break

        if matched_rules is None:
            matched_rules = self.rules_by_agent.get("*")

        if matched_rules is None:
            return True

        # Check allows and disallows. Longest matching rule takes precedence.
        matching_allow = [p for p in matched_rules.allow if self._path_matches(p, path)]
        matching_disallow = [p for p in matched_rules.disallow if self._path_matches(p, path)]

        max_allow_len = max((len(p) for p in matching_allow), default=-1)
        max_disallow_len = max((len(p) for p in matching_disallow), default=-1)

        if max_disallow_len > max_allow_len:
            return False
        return True

    @property
    def crawl_delay(self) -> float | None:
        """Default crawl delay if defined."""
        return self.get_crawl_delay("*")

    def get_crawl_delay(self, user_agent: str = "*") -> float | None:
        """Get declared crawl delay for user agent if any."""
        ua_lower = user_agent.lower()
        for agent_key, rules in self.rules_by_agent.items():
            if agent_key != "*" and (agent_key in ua_lower or ua_lower in agent_key):
                if rules.crawl_delay is not None:
                    return rules.crawl_delay
        wildcard_rules = self.rules_by_agent.get("*")
        return wildcard_rules.crawl_delay if wildcard_rules else None

    @staticmethod
    def _path_matches(pattern: str, path: str) -> bool:
        if not pattern:
            return False
        regex = re.escape(pattern).replace(r"\*", ".*")
        if not pattern.endswith("$"):
            regex += ".*"
        else:
            regex = regex[:-2] + "$"
        return bool(re.match("^" + regex, path))


class SitemapParser:
    """Extracts URLs from sitemap.xml documents or sitemap index files."""

    @staticmethod
    def parse(xml_content: str) -> tuple[list[str], list[str]]:
        """Parse XML and return (page_urls, sub_sitemap_urls)."""
        urls: list[str] = []
        sub_sitemaps: list[str] = []

        try:
            root = ET.fromstring(xml_content)
        except Exception:
            return urls, sub_sitemaps

        tag = root.tag.lower()
        # Sitemap index contains sub-sitemaps
        if "sitemapindex" in tag:
            for sitemap in root.iter():
                if sitemap.tag.lower().endswith("loc") and sitemap.text:
                    loc = sitemap.text.strip()
                    if loc:
                        sub_sitemaps.append(loc)
        else:
            # Standard urlset
            for elem in root.iter():
                if elem.tag.lower().endswith("loc") and elem.text:
                    loc = elem.text.strip()
                    if loc:
                        urls.append(loc)

        return urls, sub_sitemaps
