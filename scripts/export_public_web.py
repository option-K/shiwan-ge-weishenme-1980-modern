#!/usr/bin/env python3
"""Export a lightweight, scans-free static Web bundle suitable for GitHub Pages.

Copies `web/index.html`, `web/assets/` (CSS/JS/covers/illustrations), and `web/data/`
while strictly excluding `web/scans/`, `source/`, `dist/`, and `work/`.
Rewrites the exported `data/manifest.js` (`public_web: true`, `has_scans: false`) and
`data/vols/*.js` (`has_scans: false`) so online visitors never hit broken scan images
or missing local PDF paths, while leaving the local offline `web/` directory untouched.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = ROOT / "web"
DEFAULT_OUT = ROOT / "dist" / "public-web"


def _ignore_junk(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n == ".DS_Store" or n.startswith("._")}


def _rewrite_manifest_js(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    prefix, rhs = raw.split("=", 1)
    data = json.loads(rhs.strip().rstrip(";"))
    data["public_web"] = True
    for vol in data.get("volumes", []):
        vol["has_scans"] = False
    path.write_text(
        f"{prefix}= {json.dumps(data, ensure_ascii=False, separators=(',', ':'))};\n",
        encoding="utf-8",
    )
    return data


def _rewrite_vol_js(path: Path) -> None:
    raw = path.read_text(encoding="utf-8")
    p0, p1, rhs = raw.split("=", 2)
    prefix = f"{p0}={p1}="
    data = json.loads(rhs.strip().rstrip(";"))
    data["has_scans"] = False
    path.write_text(
        f"{prefix}{json.dumps(data, ensure_ascii=False, separators=(',', ':'))};\n",
        encoding="utf-8",
    )


def export_public_web(src: Path = DEFAULT_SRC, out: Path = DEFAULT_OUT) -> dict:
    if not (src / "index.html").exists():
        raise FileNotFoundError(f"Missing {src / 'index.html'}")
    if not (src / "data" / "manifest.js").exists():
        raise FileNotFoundError(f"Missing {src / 'data' / 'manifest.js'}. Run build_dataset.py first.")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    shutil.copy2(src / "index.html", out / "index.html")
    shutil.copytree(src / "assets", out / "assets", ignore=_ignore_junk)
    shutil.copytree(src / "data", out / "data", ignore=_ignore_junk)

    # Explicitly ensure scans never sneak in
    scans_dir = out / "scans"
    if scans_dir.exists():
        shutil.rmtree(scans_dir)

    manifest = _rewrite_manifest_js(out / "data" / "manifest.js")
    for vol_js in sorted((out / "data" / "vols").glob("*.js")):
        _rewrite_vol_js(vol_js)

    # Disable Jekyll processing on GitHub Pages
    (out / ".nojekyll").write_text("", encoding="utf-8")

    files = [p for p in out.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files)
    largest = max(files, key=lambda p: p.stat().st_size)
    return {
        "out": str(out),
        "files": len(files),
        "total_mb": round(total_bytes / 1024 / 1024, 2),
        "largest_file": str(largest.relative_to(out)),
        "largest_mb": round(largest.stat().st_size / 1024 / 1024, 2),
        "volumes": len(manifest.get("volumes", [])),
        "enriched_articles": manifest.get("stats", {}).get("enriched_articles", 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Export scans-free public static Web bundle")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC, help="Source web directory (default: web/)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output directory (default: dist/public-web)")
    args = ap.parse_args()
    info = export_public_web(args.src, args.out)
    print(
        f"Exported public Web bundle -> {info['out']} "
        f"({info['files']} files, {info['total_mb']} MB, "
        f"largest={info['largest_file']} [{info['largest_mb']} MB], "
        f"{info['volumes']} vols / {info['enriched_articles']} enriched)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
