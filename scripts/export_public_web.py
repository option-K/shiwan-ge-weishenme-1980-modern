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
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = ROOT / "web"
DEFAULT_OUT = ROOT / "dist" / "public-web"
MARKER_FILE = ".swhy-public-web"
MARKER_PREFIX = "swhy-1980 public-web export"
MARKER_CONTENT = f"{MARKER_PREFIX}\n"
PROTECTED_DIRS = (
    "scripts",
    "enrichments",
    "overrides",
    "tests",
    "source",
    "work",
    "web",
    "dist/epub",
    "dist/pdf",
    ".git",
    ".venv",
)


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


def _has_export_marker(directory: Path) -> bool:
    marker = directory / MARKER_FILE
    if marker.is_symlink() or not marker.is_file():
        return False
    try:
        return marker.read_text(encoding="utf-8").startswith(MARKER_PREFIX)
    except (OSError, UnicodeDecodeError):
        return False


def _validate_paths(src: Path, out: Path) -> tuple[Path, Path]:
    src_expanded = src.expanduser()
    out_expanded = out.expanduser()
    if out_expanded.is_symlink():
        raise ValueError(f"Refusing to export to symlink path: {out_expanded}")

    src_res = src_expanded.resolve()
    out_res = out_expanded.resolve()
    root_res = ROOT.resolve()
    dist_res = (root_res / "dist").resolve()

    if out_res == root_res or out_res in root_res.parents:
        raise ValueError(f"Refusing to export over repository root or ancestor directory: {out_res}")
    if out_res == dist_res:
        raise ValueError(
            f"Refusing to export over dist container directory (use a subdirectory like {DEFAULT_OUT}): {out_res}"
        )
    if out_res == src_res or out_res in src_res.parents or src_res in out_res.parents:
        raise ValueError(f"Refusing to export into/over source web directory ({src_res}): {out_res}")
    for name in PROTECTED_DIRS:
        prot = (root_res / name).resolve()
        if out_res == prot or prot in out_res.parents or out_res in prot.parents:
            raise ValueError(f"Refusing to export into protected directory ({prot}): {out_res}")

    if out_res.exists() or out_res.is_symlink():
        if not out_res.is_dir():
            raise ValueError(f"Refusing to export over existing non-directory path: {out_res}")
        if not _has_export_marker(out_res):
            raise ValueError(
                f"Refusing to export into existing directory without {MARKER_FILE} marker: {out_res}"
            )
    return src_res, out_res


def export_public_web(src: Path = DEFAULT_SRC, out: Path = DEFAULT_OUT) -> dict:
    src_res, out_res = _validate_paths(src, out)
    if not (src_res / "index.html").exists():
        raise FileNotFoundError(f"Missing {src_res / 'index.html'}")
    if not (src_res / "data" / "manifest.js").exists():
        raise FileNotFoundError(f"Missing {src_res / 'data' / 'manifest.js'}. Run build_dataset.py first.")

    out_res.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{out_res.name}.staging.", dir=str(out_res.parent)) as td:
        stage = Path(td) / "bundle"
        stage.mkdir(parents=True, exist_ok=True)

        shutil.copy2(src_res / "index.html", stage / "index.html")
        shutil.copytree(src_res / "assets", stage / "assets", ignore=_ignore_junk)
        shutil.copytree(src_res / "data", stage / "data", ignore=_ignore_junk)

        # Explicitly ensure scans never sneak in
        scans_dir = stage / "scans"
        if scans_dir.exists():
            shutil.rmtree(scans_dir)

        manifest = _rewrite_manifest_js(stage / "data" / "manifest.js")
        for vol_js in sorted((stage / "data" / "vols").glob("*.js")):
            _rewrite_vol_js(vol_js)

        # Disable Jekyll processing on GitHub Pages and mark directory as managed by this exporter
        (stage / ".nojekyll").write_text("", encoding="utf-8")
        (stage / MARKER_FILE).write_text(MARKER_CONTENT, encoding="utf-8")

        files = [p for p in stage.rglob("*") if p.is_file()]
        total_bytes = sum(p.stat().st_size for p in files)
        largest = max(files, key=lambda p: p.stat().st_size)
        largest_rel = str(largest.relative_to(stage))
        largest_mb = round(largest.stat().st_size / 1024 / 1024, 2)

        backup: Path | None = None
        if out_res.exists():
            backup = Path(td) / "prev_out"
            shutil.move(str(out_res), str(backup))
        shutil.move(str(stage), str(out_res))
        if backup is not None and backup.exists():
            shutil.rmtree(backup)

    return {
        "out": str(out_res),
        "files": len(files),
        "total_mb": round(total_bytes / 1024 / 1024, 2),
        "largest_file": largest_rel,
        "largest_mb": largest_mb,
        "volumes": len(manifest.get("volumes", [])),
        "enriched_articles": manifest.get("stats", {}).get("enriched_articles", 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Export scans-free public static Web bundle")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC, help="Source web directory (default: web/)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output directory (default: dist/public-web)")
    args = ap.parse_args()
    try:
        info = export_public_web(args.src, args.out)
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        f"Exported public Web bundle -> {info['out']} "
        f"({info['files']} files, {info['total_mb']} MB, "
        f"largest={info['largest_file']} [{info['largest_mb']} MB], "
        f"{info['volumes']} vols / {info['enriched_articles']} enriched)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
