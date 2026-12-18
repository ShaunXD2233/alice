"""Build a clean, sanitized buyer ZIP package for Gumroad / Xianyu / Afdian."""

from __future__ import annotations

import json
from pathlib import Path
import re
import zipfile

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist"
OUTPUT_ZIP = DIST_DIR / "alice-radar-starter-v1.1.zip"

PLACEHOLDER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="320" height="320" viewBox="0 0 320 320">
  <rect width="320" height="320" rx="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
  <rect x="44" y="44" width="232" height="190" rx="10" fill="#e2e8f0" stroke="#94a3b8" stroke-dasharray="6 4"/>
  <text x="160" y="132" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="700" fill="#334155">YOUR PAYMENT QR</text>
  <text x="160" y="158" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#475569">Replace site/assets/wechat-pay-placeholder.svg</text>
  <text x="160" y="272" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#64748b">Edit config/radar_config.json -> monetization</text>
</svg>
"""


def _sanitize_radar_config(raw_text: str) -> str:
    data = json.loads(raw_text)
    data["monetization"] = {
        "site_title": "Opportunity Radar",
        "site_tagline": "Remote Freelance & Bounty Intelligence · Zero-Cost AI Triage",
        "site_url": "https://your-site.pages.dev/",
        "wechat_contact_placeholder": "Add your WeChat / Email / Issue contact here",
        "contact_url": "https://github.com/YOUR_USERNAME/YOUR_REPO/issues/new",
        "wechat_pay_qr": "./assets/wechat-pay-placeholder.svg",
        "vip_payment_url_cn": "#wechat-pay-modal",
        "vip_payment_url_global": "https://yourname.gumroad.com/l/vip",
        "template_product_url": "#wechat-pay-modal",
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _sanitize_index_html(raw_text: str) -> str:
    text = raw_text.replace("https://github.com/ShaunXD2233/alice", "https://github.com/YOUR_USERNAME/YOUR_REPO")
    text = text.replace("ShaunXD2233/alice", "YOUR_USERNAME/YOUR_REPO")
    text = text.replace("wechat-pay.jpg", "wechat-pay-placeholder.svg")
    return text


def _sanitize_wrangler_toml(raw_text: str) -> str:
    text = re.sub(
        r'FEED_URL\s*=\s*"[^"]*"',
        'FEED_URL = ""',
        raw_text,
    )
    text = text.replace("alice-radar-worker", "opportunity-radar-worker")
    return text


def _sanitize_text_repo_refs(raw_text: str) -> str:
    text = raw_text.replace("https://github.com/ShaunXD2233/alice", "https://github.com/YOUR_USERNAME/YOUR_REPO")
    text = text.replace("ShaunXD2233/alice", "YOUR_USERNAME/YOUR_REPO")
    text = text.replace("https://alice.crshaon01.workers.dev/", "https://your-site.pages.dev/")
    return text


def build_buyer_zip(output_path: Path = OUTPUT_ZIP) -> Path:
    """Create the sanitized buyer ZIP archive and verify no personal secrets leaked."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    static_files = [
        ".env.example",
        ".gitignore",
        ".github/workflows/radar.yml",
        "README.md",
        "product/QUICKSTART_BUYER.md",
        "docs/MONETIZATION_PLAYBOOK.md",
        "site/styles.css",
        "site/app.js",
        "worker/src/index.js",
    ]

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in static_files:
            src_path = PROJECT_ROOT / rel
            if not src_path.exists():
                raise FileNotFoundError(f"Missing expected file: {src_path}")
            content = _sanitize_text_repo_refs(src_path.read_text(encoding="utf-8"))
            zf.writestr(rel, content.encode("utf-8"))

        # Also copy QUICKSTART_BUYER.md to ZIP root for immediate visibility
        qs_content = _sanitize_text_repo_refs(
            (PROJECT_ROOT / "product" / "QUICKSTART_BUYER.md").read_text(encoding="utf-8")
        )
        zf.writestr("QUICKSTART_BUYER.md", qs_content.encode("utf-8"))

        # Sanitized config, HTML, wrangler.toml, and SVG QR placeholder
        cfg_sanitized = _sanitize_radar_config(
            (PROJECT_ROOT / "config" / "radar_config.json").read_text(encoding="utf-8")
        )
        zf.writestr("config/radar_config.json", cfg_sanitized.encode("utf-8"))

        html_sanitized = _sanitize_index_html(
            (PROJECT_ROOT / "site" / "index.html").read_text(encoding="utf-8")
        )
        zf.writestr("site/index.html", html_sanitized.encode("utf-8"))

        wrangler_sanitized = _sanitize_wrangler_toml(
            (PROJECT_ROOT / "worker" / "wrangler.toml").read_text(encoding="utf-8")
        )
        zf.writestr("worker/wrangler.toml", wrangler_sanitized.encode("utf-8"))

        zf.writestr("site/assets/wechat-pay-placeholder.svg", PLACEHOLDER_SVG.encode("utf-8"))

        # All Python source & test files (excluding __pycache__)
        for folder in ("src", "tests"):
            for py_file in sorted((PROJECT_ROOT / folder).rglob("*.py")):
                if "__pycache__" in py_file.parts:
                    continue
                rel_py = py_file.relative_to(PROJECT_ROOT).as_posix()
                content = _sanitize_text_repo_refs(py_file.read_text(encoding="utf-8"))
                zf.writestr(rel_py, content.encode("utf-8"))

    # Self-check verification
    with zipfile.ZipFile(output_path, "r") as zf:
        names = zf.namelist()
        assert "site/assets/wechat-pay.jpg" not in names, "Personal QR leaked!"
        assert not any(n.startswith(("data/", "reports/", "site/data/", ".git/", "dist/")) for n in names), "Runtime data leaked!"
        for check_name in ("config/radar_config.json", "site/index.html", "worker/wrangler.toml"):
            txt = zf.read(check_name).decode("utf-8")
            assert "ShaunXD2233" not in txt, f"Personal GitHub handle leaked in {check_name}!"
            assert "wechat-pay.jpg" not in txt, f"Personal QR reference leaked in {check_name}!"

        print(f"ZIP_OK: {output_path} ({output_path.stat().st_size} bytes, {len(names)} files)")
        for name in sorted(names):
            print(f"  - {name}")

    return output_path


if __name__ == "__main__":
    build_buyer_zip()
