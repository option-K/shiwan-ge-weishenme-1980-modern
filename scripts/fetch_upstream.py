#!/usr/bin/env python3
"""Fetch 1980s edition scanned PDFs and upstream OCR baseline from mazingyu/shiwan-ge-weishenme-1980s."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

BASE_RAW = "https://raw.githubusercontent.com/mazingyu/shiwan-ge-weishenme-1980s/master/"

VOLUMES = [
    ("动物_1", "动物（上）"),
    ("动物_2", "动物（下）"),
    ("化学_1", "化学（上）"),
    ("化学_2", "化学（下）"),
    ("医学_1", "医学（上）"),
    ("医学_2", "医学（下）"),
    ("地学_1", "地学"),
    ("天文_1", "天文"),
    ("数学_1", "数学"),
    ("植物_1", "植物（上）"),
    ("植物_2", "植物（下）"),
    ("气象_1", "气象"),
    ("物理_1", "物理（上）"),
    ("物理_2", "物理（下）"),
]

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_DIR = ROOT / "source" / "upstream"
PDF_DIR = ROOT / "source" / "pdfs"


def download_file(remote_path: str, dest: Path, force: bool = False) -> tuple[str, str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return (remote_path, f"skip ({dest.stat().st_size}B)")
    url = BASE_RAW + urllib.parse.quote(remote_path)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "swhy-1980-builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    tmp.replace(dest)
    return (remote_path, f"ok ({dest.stat().st_size}B)")


def parse_js_assignment(text: str) -> dict:
    idx = text.find("=")
    if idx < 0:
        raise ValueError("No '=' assignment found in JS file")
    payload = text[idx + 1 :].strip()
    if payload.endswith(";"):
        payload = payload[:-1].strip()
    return json.loads(payload)


def fetch_metadata_and_vols(workers: int, force: bool) -> None:
    jobs: list[tuple[str, Path]] = []
    for name in ["manifest.js", "catalog.js", "illus.js", "concepts.js"]:
        jobs.append((f"电子版/data/{name}", UPSTREAM_DIR / "data" / name))
    for vol_code, _ in VOLUMES:
        jobs.append((f"电子版/data/vols/{vol_code}.js", UPSTREAM_DIR / "data" / "vols" / f"{vol_code}.js"))

    print(f"Fetching {len(jobs)} upstream metadata/OCR files...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(download_file, rp, dst, force) for rp, dst in jobs]
        for fut in concurrent.futures.as_completed(futs):
            rp, status = fut.result()
            print(f"  [{status}] {rp}")


def fetch_illustrations(vol_codes: list[str], workers: int, force: bool) -> None:
    illus_file = UPSTREAM_DIR / "data" / "illus.js"
    if not illus_file.exists():
        raise FileNotFoundError("illus.js missing; fetch metadata first")
    illus_data = parse_js_assignment(illus_file.read_text(encoding="utf-8"))

    jobs: list[tuple[str, Path]] = []
    for vol_code in vol_codes:
        vol_key = f"《十万个为什么》{vol_code}"
        articles_map = illus_data.get(vol_key, {})
        for items in articles_map.values():
            for item in items:
                src = item.get("src", "")
                if not src:
                    continue
                remote_path = f"电子版/{src}"
                dest = UPSTREAM_DIR / src
                jobs.append((remote_path, dest))

    # Deduplicate
    seen = set()
    uniq_jobs = []
    for rp, dst in jobs:
        if rp not in seen:
            seen.add(rp)
            uniq_jobs.append((rp, dst))

    print(f"Fetching {len(uniq_jobs)} illustrations for {', '.join(vol_codes)}...")
    ok = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(download_file, rp, dst, force) for rp, dst in uniq_jobs]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()
            ok += 1
            if ok % 40 == 0 or ok == len(uniq_jobs):
                print(f"  illustrations: {ok}/{len(uniq_jobs)}")


def fetch_pdfs(vol_codes: list[str], workers: int, force: bool) -> None:
    jobs = [
        (f"《十万个为什么》{vc}.pdf", PDF_DIR / f"《十万个为什么》{vc}.pdf")
        for vc in vol_codes
    ]
    print(f"Fetching {len(jobs)} scanned PDFs...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(download_file, rp, dst, force) for rp, dst in jobs]
        for fut in concurrent.futures.as_completed(futs):
            rp, status = fut.result()
            print(f"  [{status}] {rp}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch upstream 1980s SWHY data and PDFs")
    parser.add_argument("--vols", nargs="*", default=["动物_1"], help="Volumes for illustrations (default: 动物_1)")
    parser.add_argument("--all-illus", action="store_true", help="Fetch illustrations for all 14 volumes")
    parser.add_argument("--pdfs", nargs="*", default=None, help="Specific PDF volumes to download")
    parser.add_argument("--all-pdfs", action="store_true", help="Download all 14 scanned PDFs (~361 MB)")
    parser.add_argument("--skip-meta", action="store_true", help="Skip metadata/OCR JS fetch")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    all_codes = [c for c, _ in VOLUMES]
    if not args.skip_meta:
        fetch_metadata_and_vols(args.workers, args.force)

    illus_vols = all_codes if args.all_illus else args.vols
    if illus_vols:
        fetch_illustrations(illus_vols, args.workers, args.force)

    pdf_vols = all_codes if args.all_pdfs else (args.pdfs or [])
    if pdf_vols:
        fetch_pdfs(pdf_vols, min(args.workers, 4), args.force)

    print("Fetch complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
