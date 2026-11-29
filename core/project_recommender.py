"""OpenCode-owned Smart Project Recommender (pure logic, NO network, NO install, NO fake verification).

Given a natural-language/structured request, recommend a suitable stack + WHY, considering
project needs, available resources, deployment target, compatibility and user preferences.
Recommended repositories are marked UNVERIFIED offline (see core.repository_catalog);
nothing is auto-installed. Connecting to agents/skills requires Claude backend + route
integration; this module does not fake that. NOT a competing orchestrator.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .repository_catalog import get_repo

UNVERIFIED = "UNVERIFIED"


@dataclass
class Recommendation:
    project_type: str
    stack: list[str]
    why: list[str]
    repositories: list[dict] = field(default_factory=list)
    resources: list[str] = field(default_factory=list)
    deployment: list[str] = field(default_factory=list)
    compatibility_notes: list[str] = field(default_factory=list)
    verified: bool = False
    note: str = "recommendation based on heuristics; repository details NOT network-verified; NOT installed; NOT executed"
    skills_suggested: list[str] = field(default_factory=list)


def _has(text: str, *kw: str) -> bool:
    t = text.lower()
    return any(k in t for k in kw)


def _repo(name: str) -> dict:
    r = get_repo(name)
    if r:
        return r
    return {"name": name, "url": None, "verified": False, "verification_status": UNVERIFIED, "installed": False,
            "note": "not in catalog; NOT verified; NOT installed"}


def recommend(
    request_text: str = "",
    project_type: str | None = None,
    deployment_target: str | None = None,
    resources: list[str] | None = None,
    user_preferences: list[str] | None = None,
    needs_auth: bool = False,
    needs_database: bool = False,
    mobile: bool = False,
    offline: bool = False,
) -> Recommendation:
    t = request_text or ""
    pt = (project_type or "").lower()
    dep = (deployment_target or "").lower()
    prefs = [p.lower() for p in (user_preferences or [])]
    res = [r.lower() for r in (resources or [])]
    low_resources = any(x in res for x in ("low", "low-memory", "android", "mobile", "limited")) or "android" in t.lower()
    target = dep or ("vps" if _has(t, "vps", "server", "self-host") else "unspecified")

    repos: list[str] = []
    stack: list[str] = []
    why: list[str] = []
    resources_out: list[str] = []
    deploy: list[str] = []
    compat: list[str] = []
    skills: list[str] = []

    is_mobile = mobile or _has(t, "android", "mobile", "ios") or pt in ("mobile", "android app", "app")
    is_web = pt in ("website", "web app", "web", "frontend", "dashboard") or _has(t, "website", "web app", "dashboard", "frontend", "landing page")
    is_api = pt in ("api", "backend", "rest api") or _has(t, "rest api", "backend", "api")
    wants_native_mobile = _has(t, "flutter", "native", "ios", "android") and not _has(t, "react native", "expo")

    # --- framework selection (explain WHY; verified=False offline) ---
    if is_mobile:
        if wants_native_mobile or "flutter" in prefs or "native" in prefs:
            stack = ["Flutter"]
            repos.append("Flutter")
            why.append("native cross-platform mobile; chosen for native perf / single codebase")
            skills.append("Flutter")
        else:
            stack = ["Expo (React Native)"]
            repos.append("Expo")
            why.append("React Native + Expo managed workflow; fastest honest cross-platform; Android compatibility NOT verified")
            skills.append("Expo/React Native")
        compat.append("mobile toolchain (Android SDK / emulator / device) NOT verified; heavy resources on low-end/Android-Termux")
    elif is_api:
        stack = ["FastAPI"]
        repos.append("FastAPI")
        why.append("async Python API + automatic OpenAPI; lightweight; good local + VPS; honest error contracts")
        skills.append("FastAPI")
    elif is_web:
        if low_resources or offline or _has(t, "static", "no server"):
            stack = ["Vite + (small UI)"]
            repos.append("Vite")
            why.append("static/SPA build, low resources, fast; no server runtime needed for frontend-only")
            skills.append("Vite")
        else:
            stack = ["Next.js"]
            repos.append("Next.js")
            why.append("React + SSR/SSG + routing; production web apps; integrates backend; NOT verified offline")
            skills.append("React/Next.js")
        repos.append("shadcn/ui")
        stack.append("shadcn/ui")
        why.append("accessible component library; UI completeness; check license/version compatibility")
        skills.append("shadcn/ui")
    else:
        stack = ["Vite + FastAPI"] if not low_resources else ["Vite (frontend) + lightweight backend"]
        repos += ["Vite", "FastAPI"]
        why.append("split frontend/backend; chosen because project type not clearly mobile/API; NOT verified")

    # --- auth/database (Appwrite/Supabase/PocketBase; explain WHY; verified=False) ---
    if needs_auth or needs_database or _has(t, "auth", "login", "database", "supabase", "appwrite", "pocketbase"):
        if _has(t, "self-host", "vps", "offline", "local", "pocketbase"):
            choice = "PocketBase"; repos.append("PocketBase")
            why.append("self-hostable single-binary DB+auth; low resources; good VPS/local; NOT verified")
        elif _has(t, "appwrite"):
            choice = "Appwrite"; repos.append("Appwrite")
            why.append("full backend (auth+DB+functions); NOT verified; heavier; check VPS resources")
        else:
            choice = "Supabase"; repos.append("Supabase")
            why.append("hosted Postgres+auth+API; fast; NOT verified; can self-host but heavy")
        stack.append(choice)
        skills.append(choice)

    # --- deployment (Docker Compose + Caddy + Coolify/Dokploy + Gitea; verified=False) ---
    if target in ("vps", "server", "self-host", "deployment", "unspecified"):
        deploy += ["Docker Compose", "Caddy", "Coolify or Dokploy (self-hosted, choose one)"]
        repos += ["Docker Compose", "Caddy", "Coolify", "Dokploy"]
        why.append("VPS deployment: Docker Compose reproducible; Caddy reverse proxy+TLS; Coolify/Dokploy PaaS self-host; NOT verified; confirmation required for any production/DNS change")
        skills += ["Docker Compose", "VPS deployment", "Caddy", "Git"]
        resources_out += ["VPS with sufficient RAM/disk; Docker; domain+TLS NOT verified"]
    if _has(t, "git", "repository", "repo", "github") or True:
        repos.append("Gitea")
        why.append("self-hosted Git (Gitea) optional; do not expose tokens; NOT verified")
        skills.append("Git")

    # --- testing/monitoring (Playwright + Uptime Kuma/Netdata + Bruno; verified=False) ---
    stack.append("Playwright")
    repos.append("Playwright")
    why.append("E2E testing; cross-browser; NOT verified; no untrusted code auto-exec; browser NOT verified on Android-Termux")
    skills.append("Playwright testing")
    repos += ["Uptime Kuma", "Netdata", "Bruno"]
    why.append("monitoring (Uptime Kuma/Netdata) + API testing (Bruno); NOT verified")
    skills.append("Monitoring")

    if low_resources:
        compat.append("low-resource/Android-Termux: avoid heavy self-hosted stacks (Appwrite/Coolify/Dokploy/Netdata) + huge installs; verify storage/RAM")

    repos = list(dict.fromkeys(repos))
    return Recommendation(
        project_type=project_type or ("mobile" if is_mobile else "api" if is_api else "web" if is_web else "general"),
        stack=stack,
        why=why,
        repositories=[_repo(r) for r in repos],
        resources=resources_out + (["low-resource mode"] if low_resources else []),
        deployment=deploy,
        compatibility_notes=compat,
        verified=False,
        skills_suggested=sorted(set(skills)),
    )
