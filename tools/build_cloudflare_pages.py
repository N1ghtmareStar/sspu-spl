"""Build the static Cloudflare Pages upload folder.

Usage:
    python tools/build_cloudflare_pages.py
    npx wrangler pages deploy cloudflare-pages --project-name=spleague --branch=main
"""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "cloudflare-pages"
SKIP_DATA = {
    "broadcast-state.json",
    "broadcast-screen.png",
    "archive-advanced-stats.before-75.js",
    "paipu-cache",
}


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for path in ROOT.glob("*.html"):
        shutil.copy2(path, OUT / path.name)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    (OUT / "data").mkdir()
    for path in (ROOT / "data").iterdir():
        if path.is_file() and path.name not in SKIP_DATA:
            shutil.copy2(path, OUT / "data" / path.name)
    for name in (".nojekyll", "robots.txt"):
        shutil.copy2(ROOT / name, OUT / name)
    count = sum(1 for path in OUT.rglob("*") if path.is_file())
    print(f"Built {OUT} ({count} files)")


if __name__ == "__main__":
    main()
