#!/usr/bin/env python3
"""Turnkey CLI orchestrator for the 1980 《十万个为什么》 modernization pipeline.
Supports status inspection, fetching remaining volumes/illustrations, preparing enrichment
batches for any volume, validating enrichments, building the offline Web reader, and
exporting print-grade PDF + EPUB 3 ebooks."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "bin" / "python") if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable


def run_step(script: str, extra: list[str]) -> int:
    cmd = [PY, str(ROOT / "scripts" / script), *extra]
    print("+", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(ROOT))


def cmd_status() -> int:
    manifest_js = ROOT / "web" / "data" / "manifest.js"
    pdfs = sorted((ROOT / "source" / "pdfs").glob("*.pdf")) if (ROOT / "source" / "pdfs").exists() else []
    print(f"Scanned 1980 PDFs on disk: {len(pdfs)}/14")
    if manifest_js.exists():
        txt = manifest_js.read_text(encoding="utf-8")
        m = json.loads(txt[txt.find("=") + 1 :].strip().rstrip(";"))
        st = m["stats"]
        print(f"Built catalog: {st['volumes']} vols, {st['total_articles']} articles ({st['enriched_articles']} AI-enriched), {st['total_pages']} pages")
        for v in m["volumes"]:
            tag = "ENRICHED" if v["enriched"] else "BASE    "
            scans = "scans:OK" if v["has_scans"] else "scans:--"
            print(f"  [{tag}] {v['vol_code']:6s} {v['vol_name']:8s} | {v['article_count']:3d} 篇 | {v['total_pages']:3d} 页 | {scans}")
    else:
        print("Web dataset not built yet. Run: pipeline.py build")

    for sub in ["epub", "pdf"]:
        d = ROOT / "dist" / sub
        if d.exists():
            files = sorted(d.glob(f"*.{sub}"))
            if files:
                print(f"Exported {sub.upper()} ({len(files)}):")
                for f in files:
                    print(f"  - {f.name} ({f.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


def cmd_prepare_vol_batches(vol_code: str, batch_size: int) -> int:
    """Split any volume in work/base/<vol_code>.json into batches for AI enrichment."""
    if batch_size < 1:
        print(f"ERROR: --batch-size must be >= 1, got {batch_size}")
        return 1
    base_file = ROOT / "work" / "base" / f"{vol_code}.json"
    if not base_file.exists():
        print(f"Base file missing: {base_file}. Run `pipeline.py prepare-base` first.")
        return 1
    vol = json.loads(base_file.read_text(encoding="utf-8"))
    out_dir = ROOT / "work" / f"batches_{vol_code}"
    out_dir.mkdir(parents=True, exist_ok=True)
    arts = vol["articles"]

    with tempfile.TemporaryDirectory(prefix=f"swhy_bat_{vol_code}_") as td:
        tmp_dir = Path(td)
        summaries: list[str] = []
        idx = 0
        for start in range(0, len(arts), batch_size):
            idx += 1
            chunk = arts[start : start + batch_size]
            p = tmp_dir / f"batch_{idx:02d}.json"
            p.write_text(json.dumps(chunk, ensure_ascii=False, indent=2), encoding="utf-8")
            summaries.append(f"  {p.name}: #{chunk[0]['n']}..#{chunk[-1]['n']} ({len(chunk)} articles)")

        for old_f in out_dir.glob("batch_*.json"):
            old_f.unlink()
        for new_f in sorted(tmp_dir.glob("batch_*.json")):
            shutil.move(str(new_f), str(out_dir / new_f.name))

    for line in summaries:
        print(line)
    print(f"Prepared {idx} batches for {vol_code} -> {out_dir}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="1980 《十万个为什么》 modernization pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Show status of all 14 volumes and exports")
    p_fetch = sub.add_parser("fetch", help="Fetch upstream OCR, illustrations, and PDFs")
    p_fetch.add_argument("--all-illus", action="store_true")
    p_fetch.add_argument("--all-pdfs", action="store_true")
    sub.add_parser("prepare-base", help="Build normalized 14-volume base and covers")
    p_bat = sub.add_parser("prepare-batches", help="Split any volume into enrichment batches")
    p_bat.add_argument("--vol", required=True)
    p_bat.add_argument("--batch-size", type=int, default=18)
    p_val = sub.add_parser("validate", help="Validate enrichment batches or canonical enrichments/<vol>.json")
    p_val.add_argument("--vol", default="动物_1", help="Volume code (default: 动物_1)")
    p_val.add_argument("--enrichment", action="store_true", help="Validate canonical enrichments/<vol>.json")
    p_val.add_argument("--all", action="store_true", help="Validate all 14 canonical enrichments/*.json files")
    p_val.add_argument("batches", nargs="*")
    p_build = sub.add_parser("build", help="Merge enrichments and build 14-volume Web + JSON data")
    p_build.add_argument("--merge-vol", action="append", default=None, help="Volume(s) to merge from work/enriched_<vol>/")
    p_build.add_argument("--no-merge", action="store_true")
    p_colab = sub.add_parser("ingest-colab", help="Audit Colab outputs and generate batch + reference packages")
    p_colab.add_argument("--vol", action="append", default=None, help="Volume(s) to export batches & Colab refs for")
    p_colab.add_argument("--all-vols", action="store_true", help="Export batches & Colab refs for all 13 remaining volumes")
    p_colab.add_argument("--batch-size", type=int, default=18)
    p_colab.add_argument("--report-only", action="store_true")
    p_scans = sub.add_parser("render-scans", help="Render lightweight offline scan JPEGs for a volume")
    p_scans.add_argument("--vol", default="动物_1")
    p_epub = sub.add_parser("export-epub", help="Export EPUB 3 ebooks")
    p_epub.add_argument("--vol", default="动物_1")
    p_epub.add_argument("--mode", choices=["standard", "pinyin", "kids-pinyin"], default="standard")
    p_epub.add_argument("--all-modes", action="store_true")
    p_pdf = sub.add_parser("export-pdf", help="Export print-grade PDFs with bookmarks")
    p_pdf.add_argument("--vol", default="动物_1")
    p_pdf.add_argument("--mode", choices=["standard", "pinyin", "kids-pinyin"], default="standard")
    p_pdf.add_argument("--all-modes", action="store_true")
    p_pub = sub.add_parser("export-public-web", help="Export scans-free static Web bundle for GitHub Pages")
    p_pub.add_argument("--out", default=None, help="Output directory (default: dist/public-web)")

    args = ap.parse_args()
    if args.cmd == "status":
        return cmd_status()
    if args.cmd == "fetch":
        ex = []
        if args.all_illus:
            ex.append("--all-illus")
        if args.all_pdfs:
            ex.append("--all-pdfs")
        return run_step("fetch_upstream.py", ex)
    if args.cmd == "prepare-base":
        return run_step("prepare_base.py", [])
    if args.cmd == "prepare-batches":
        return cmd_prepare_vol_batches(args.vol, args.batch_size)
    if args.cmd == "validate":
        ex = ["--vol", args.vol]
        if args.enrichment:
            ex.append("--enrichment")
        if args.all:
            ex.append("--all")
        ex.extend(args.batches)
        return run_step("validate_enrichment.py", ex)
    if args.cmd == "build":
        ex = []
        if args.no_merge:
            ex.append("--no-merge")
        elif args.merge_vol:
            for vc in args.merge_vol:
                ex.extend(["--merge-vol", vc])
        return run_step("build_dataset.py", ex)
    if args.cmd == "ingest-colab":
        ex = ["--batch-size", str(args.batch_size)]
        if args.report_only:
            ex.append("--report-only")
        if args.all_vols:
            ex.append("--all-vols")
        for vc in args.vol or []:
            ex.extend(["--vol", vc])
        return run_step("ingest_colab.py", ex)
    if args.cmd == "render-scans":
        return run_step("render_scans.py", ["--vol", args.vol])
    if args.cmd == "export-epub":
        ex = ["--vol", args.vol] + (["--all-modes"] if args.all_modes else ["--mode", args.mode])
        return run_step("export_epub.py", ex)
    if args.cmd == "export-pdf":
        ex = ["--vol", args.vol] + (["--all-modes"] if args.all_modes else ["--mode", args.mode])
        return run_step("export_pdf.py", ex)
    if args.cmd == "export-public-web":
        ex = ["--out", args.out] if args.out else []
        return run_step("export_public_web.py", ex)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
