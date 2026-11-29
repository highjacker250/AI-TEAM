"""OpenCode QA — owned honest open-source ecosystem (read-only, no network, no install, no prod, no Claude/Antigravity edit).

Pins: catalog is user-supplied + UNVERIFIED + NOT fake installed/enabled/health; no cloning/install;
no credentials; no stealth; discovery != install; recommender WHY + honest + no fake verified.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import core.repository_catalog as cat
import core.project_recommender as rec


def test_catalog_user_supplied_urls_and_categories():
    cat_names = {c["name"] for c in cat.get_catalog()}
    for n in ["Next.js","Vite","shadcn/ui","Expo","Flutter","FastAPI","Appwrite","PocketBase","Supabase",
              "Coolify","Dokploy","Gitea","Docker Compose","Caddy","Playwright","Uptime Kuma","Netdata","Bruno",
              "Appsmith","Budibase","ToolJet","Activepieces","n8n","Obscura"]:
        assert n in cat_names, n
    urls = {c["name"]: c["url"] for c in cat.get_catalog()}
    assert urls["FastAPI"] == "https://github.com/fastapi/fastapi"
    assert urls["Obscura"] == "https://github.com/h4ckf0r0day/obscura"
    assert urls["Flutter"] == "https://github.com/flutter/flutter"
    assert urls["Docker Compose"] == "https://github.com/docker/compose"


def test_nothing_fake_verified_installed():
    for c in cat.get_catalog():
        assert c["verified"] is False
        assert c["verification_status"] == "NOT_VERIFIED"
        assert c["license"] == "UNVERIFIED"
        assert c["latest_release"] == "UNVERIFIED"
        assert c["android_compatible"] == "UNKNOWN"
        assert c["installed"] is False and c["enabled"] is False
        assert c["health"] == "NOT_VERIFIED" and c["repo_health_status"] == "NOT_VERIFIED"
        assert c["mcp_support"] == "UNVERIFIED"
        assert c["cost_free_status"] == "UNVERIFIED"          # no fake "free"
        assert c["resource_requirements"] == "UNVERIFIED"
        assert c["discovery_and_install_separate"] is True
        assert "explicit-user-approval" in c["install_action"]
    s = cat.stats(); assert s["verified"] == 0 and s["installed"] == 0


def test_search_filter_category():
    assert cat.search("fastapi")
    assert cat.search(category="testing-monitoring")
    assert cat.search("zzzzz") == []
    assert cat.search(verified_only=True) == []               # nothing verified offline
    assert "browser-automation" in cat.get_categories()


def test_obscura_honest_no_stealth_no_fake_mcp():
    o = cat.get_repo("Obscura")
    assert o and o["category"] == "browser-automation"
    assert "NO stealth" in o["note"] and "authorized" in o["note"].lower()
    assert o["mcp_support"] == "UNVERIFIED" and o["verified"] is False and o["license"] == "UNVERIFIED"


def test_no_cloning_installing_or_code():
    src = open(REPO / "core" / "repository_catalog.py").read() + open(REPO / "core" / "project_recommender.py").read()
    for bad in ["subprocess", "git clone", "pip install", "os.system", "requests.", "urllib", "socket"]:
        assert bad not in src, bad


def test_recommender_website_vps():
    r = rec.recommend("build a website with auth and database, deploy to a VPS", needs_auth=True, needs_database=True, deployment_target="vps")
    assert r.verified is False and r.why
    names = {x["name"] for x in r.repositories}
    assert names & {"Next.js", "Vite"}
    assert any("Supabase" in n or "Appwrite" in n or "PocketBase" in n for n in names)
    assert any("Docker Compose" in n for n in names) and any("Caddy" in n for n in names)
    assert any("Playwright" in n for n in names)
    assert all(x["verified"] is False for x in r.repositories)


def test_recommender_mobile_and_api():
    m = rec.recommend("build an Android mobile app", mobile=True)
    assert m.project_type == "mobile" and m.why
    assert {x["name"] for x in m.repositories} & {"Expo", "Flutter"}
    a = rec.recommend("build a REST API", project_type="api")
    assert {x["name"] for x in a.repositories} & {"FastAPI"}
    assert a.verified is False


def test_recommender_explains_why_and_honest():
    r = rec.recommend("simple website", project_type="website", user_preferences=["vite"], resources=["low"])
    assert len(r.why) >= 1
    assert any("Vite" in s for s in r.stack)
    assert all(x.get("installed") is False for x in r.repositories)
    assert r.note and "NOT" in r.note
