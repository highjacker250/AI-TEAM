"""Regression verification for Antigravity-owned frontend templates and routes."""
from pathlib import Path
import re
import subprocess
import tempfile
import os

from flask import render_template
import app as appmod

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT / "templates"

ACTIVE_PAGE_ROUTES = [
    "/",
    "/projects",
    "/live-workspace",
    "/pipeline-init",
    "/agent-config",
    "/agents",
    "/team-chat",
    "/agent-messages",
    "/task-execution",
    "/task-board",
    "/terminal-coder",
    "/activity",
    "/api-center",
    "/env",
    "/settings",
    "/skills",
    "/repository-center",
]

MODULAR_UNROUTED_TEMPLATES = [
    "tools.html",
    "playground.html",
    "war_room.html",
    "git_center.html",
    "browser_lab.html",
    "inspector_lab.html",
]


def test_all_routed_pages_render_200(client):
    for route in ACTIVE_PAGE_ROUTES:
        resp = client.get(route)
        assert resp.status_code == 200, f"{route} returned {resp.status_code}"
        assert len(resp.data) > 5000, f"{route} rendered unexpectedly short response"


def test_modular_templates_render_without_jinja_errors(client):
    with appmod.app.test_request_context("/"):
        for tpl in MODULAR_UNROUTED_TEMPLATES:
            html = render_template(tpl)
            assert "AI-TEAM" in html


def test_ecosystem_api_contracts_match_frontend_expectations(client):
    cat = client.get("/api/repository-catalog").get_json()
    assert isinstance(cat.get("repositories"), list) and cat["repositories"]
    sample = cat["repositories"][0]
    for field in ("name", "url", "category", "note", "verification_status", "android_compatible"):
        assert field in sample

    rec = client.post("/api/project-recommender", json={"request": "web app dashboard", "mobile": True})
    assert rec.status_code == 200
    rec_json = rec.get_json()
    for field in ("stack", "why", "repositories", "compatibility_notes", "skills_suggested"):
        assert field in rec_json


def test_templates_have_valid_js_and_no_broken_directives():
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        if path.name == "new_base.html":
            continue
        src = path.read_text(encoding="utf-8")
        assert "@apply" not in src, f"{path.name} uses PostCSS @apply without build step"
        assert "x-data" not in src, f"{path.name} uses Alpine x-data without Alpine.js loaded"
        assert "{% block styles %}" not in src, f"{path.name} uses unsupported block styles"
        assert "/api/terminal-coder/run" not in src, f"{path.name} calls nonexistent /api/terminal-coder/run"
        assert "/api/workspace/preview/restart" not in src, f"{path.name} calls nonexistent preview restart route"

        scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", src, re.S)
        for idx, sc in enumerate(scripts):
            cleaned = re.sub(r"\{\{.*?\}\}", "0", sc)
            cleaned = re.sub(r"\{%.*?%\}", "", cleaned)
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                tf.write(cleaned)
                tfn = tf.name
            proc = subprocess.run(["node", "--check", tfn], capture_output=True, text=True)
            os.unlink(tfn)
            assert proc.returncode == 0, f"{path.name} script#{idx} JS syntax error: {proc.stderr}"
