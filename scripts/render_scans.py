#!/usr/bin/env python3
"""Render lightweight compressed JPEG scan pages for a volume so offline '原页对照' works instantly."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import subprocess
import tempfile
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def render_volume(vol_code: str, dpi: int = 110, max_width: int = 920, quality: int = 72) -> None:
    base_json = ROOT / "work" / "base" / f"{vol_code}.json"
    vol = json.loads(base_json.read_text(encoding="utf-8"))
    pdf_path = ROOT / "source" / "pdfs" / vol["pdf_file"]
    offset = int(vol["pdf_offset"])
    total_book_pages = int(vol["total_pages"])
    out_dir = ROOT / "web" / "scans" / vol_code
    out_dir.mkdir(parents=True, exist_ok=True)

    # Check total PDF pages via pdfinfo
    info = subprocess.check_output(["pdfinfo", str(pdf_path)], text=True)
    pdf_pages = 0
    for line in info.splitlines():
        if line.startswith("Pages:"):
            pdf_pages = int(line.split(":")[1].strip())
            break

    first_pdf = offset + 1
    last_pdf = min(pdf_pages, offset + total_book_pages)

    # Skip if already rendered
    expected = last_pdf - first_pdf + 1
    existing = len(list(out_dir.glob("p*.jpg")))
    if existing >= expected:
        print(f"{vol_code}: already rendered {existing} pages.")
        return

    with tempfile.TemporaryDirectory(prefix="swhy_scans_") as td:
        td_path = Path(td)
        subprocess.run(
            [
                "pdftoppm",
                "-jpeg",
                "-r",
                str(dpi),
                "-f",
                str(first_pdf),
                "-l",
                str(last_pdf),
                str(pdf_path),
                str(td_path / "pg"),
            ],
            check=True,
        )
        jpgs = sorted(td_path.glob("pg-*.jpg"))

        def convert_one(src: Path) -> None:
            pdf_p = int(src.stem.split("-")[-1])
            book_p = pdf_p - offset
            dest = out_dir / f"p{book_p:03d}.jpg"
            im = Image.open(src).convert("RGB")
            if im.width > max_width:
                nh = int(im.height * (max_width / im.width))
                im = im.resize((max_width, nh), Image.Resampling.LANCZOS)
            im.save(dest, format="JPEG", quality=quality, optimize=True)

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(convert_one, jpgs))

    total_kb = sum(p.stat().st_size for p in out_dir.glob("p*.jpg")) / 1024
    print(f"{vol_code}: rendered {len(jpgs)} pages ({total_kb/1024:.1f} MB) -> {out_dir}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vol", default="动物_1")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--max-width", type=int, default=920)
    ap.add_argument("--quality", type=int, default=72)
    args = ap.parse_args()
    render_volume(args.vol, args.dpi, args.max_width, args.quality)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
