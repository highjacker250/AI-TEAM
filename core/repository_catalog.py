"""OpenCode-owned honest repository catalog (read-only, NO network, NO install, NO fake verification).

Catalogs user-supplied open-source repository URLs for AI-TEAM agents. Every entry is
**discovered-unverified** offline: license, latest release, Android compatibility, resource
requirements, dependencies, MCP support, installed/enabled/health are NOT invented.
Repository discovery and installation are SEPARATE; nothing is auto-cloned or installed.
No credentials. No stealth/anti-detection. No repo code executed.

Integrated additive-only; route registration + frontend must be done by Claude (app.py)
+ Antigravity (templates) with coordination; this module does NOT create a competing
repo-ingestion engine and does NOT edit those files.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

UNVERIFIED = "UNVERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"

# (name, url, category, note) — URLs as supplied; NOT verified offline.
_SEED = [
    ("Obscura", "https://github.com/h4ckf0r0day/obscura", "browser-automation", "browser research/testing provider candidate; NOT verified; NO stealth; authorized use only; MCP NOT verified"),
    ("Next.js", "https://github.com/vercel/next.js", "web-development", ""),
    ("Vite", "https://github.com/vitejs/vite", "web-development", ""),
    ("shadcn/ui", "https://github.com/shadcn-ui/ui", "frontend-ui", ""),
    ("Expo", "https://github.com/expo/expo", "mobile-app-development", ""),
    ("Flutter", "https://github.com/flutter/flutter", "mobile-app-development", ""),
    ("FastAPI", "https://github.com/fastapi/fastapi", "backend-api", ""),
    ("Appwrite", "https://github.com/appwrite/appwrite", "backend-api", ""),
    ("PocketBase", "https://github.com/pocketbase/pocketbase", "backend-api", ""),
    ("Supabase", "https://github.com/supabase/supabase", "backend-api", ""),
    ("Coolify", "https://github.com/coollabsio/coolify", "vps-deployment-infrastructure", ""),
    ("Dokploy", "https://github.com/Dokploy/dokploy", "vps-deployment-infrastructure", ""),
    ("Gitea", "https://github.com/go-gitea/gitea", "git-hosting", ""),
    ("Docker Compose", "https://github.com/docker/compose", "vps-deployment-infrastructure", ""),
    ("Caddy", "https://github.com/caddyserver/caddy", "vps-deployment-infrastructure", ""),
    ("Playwright", "https://github.com/microsoft/playwright", "testing-monitoring", ""),
    ("Uptime Kuma", "https://github.com/louislam/uptime-kuma", "testing-monitoring", ""),
    ("Netdata", "https://github.com/netdata/netdata", "testing-monitoring", ""),
    ("Bruno", "https://github.com/usebruno/bruno", "testing-monitoring", ""),
    ("Appsmith", "https://github.com/appsmith/appsmith", "app-builders-automation", ""),
    ("Budibase", "https://github.com/budibase/budibase", "app-builders-automation", ""),
    ("ToolJet", "https://github.com/ToolJet/ToolJet", "app-builders-automation", ""),
    ("Activepieces", "https://github.com/activepieces/activepieces", "app-builders-automation", ""),
    ("n8n", "https://github.com/n8n-io/n8n", "app-builders-automation", ""),
]

CATEGORIES = sorted({c for _, _, c, _ in _SEED})


@dataclass
class RepoEntry:
    name: str
    url: str
    category: str
    note: str = ""
    source: str = "user-supplied; not network-verified"
    verified: bool = False
    verification_status: str = NOT_VERIFIED
    license: str = UNVERIFIED
    latest_release: str = UNVERIFIED
    installation_type: str = UNVERIFIED
    dependencies: str = UNVERIFIED
    api_requirements: str = UNVERIFIED
    cost_free_status: str = UNVERIFIED          # do NOT claim free/paid offline
    resource_requirements: str = UNVERIFIED
    android_compatible: str = "UNKNOWN"
    mcp_support: str = UNVERIFIED
    permissions: str = UNVERIFIED
    integration_type: str = UNVERIFIED
    installed: bool = False                     # NOT faked
    enabled: bool = False                       # NOT faked
    health: str = NOT_VERIFIED
    repo_health_status: str = NOT_VERIFIED
    project_association: Optional[str] = None
    favorite: bool = False
    install_action: str = "explicit-user-approval-required; compatibility+dependency check; NOT auto-install"
    discovery_and_install_separate: bool = True
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _entries() -> list[RepoEntry]:
    return [RepoEntry(name=n, url=u, category=c, note=note) for (n, u, c, note) in _SEED]


def get_catalog() -> list[dict]:
    return [e.to_dict() for e in _entries()]


def get_categories() -> list[str]:
    return list(CATEGORIES)


def get_repo(name_or_url: str) -> Optional[dict]:
    q = _norm(name_or_url)
    for e in _entries():
        if _norm(e.name) == q or _norm(e.url) == q or _norm(e.url).rstrip("/").endswith("/" + q):
            return e.to_dict()
    return None


def search(query: str = "", category: Optional[str] = None, verified_only: bool = False) -> list[dict]:
    q = _norm(query)
    out = []
    for e in _entries():
        if category and _norm(e.category) != _norm(category):
            continue
        if verified_only and not e.verified:
            continue
        if q and q not in _norm(e.name) and q not in _norm(e.url) and q not in _norm(e.category) and q not in _norm(e.note):
            continue
        out.append(e.to_dict())
    return out


def stats() -> dict:
    n = len(_SEED)
    return {
        "total": n,
        "verified": 0,                 # nothing network-verified offline
        "installed": 0,                # nothing installed by this module
        "categories": len(CATEGORIES),
        "honesty": "discovered-unverified; license/release/android/mcp/health NOT verified; no fake installed; no network; no install",
    }
