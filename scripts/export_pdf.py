#!/usr/bin/env python3
"""Export any built volume of 1980 《十万个为什么》 to print-grade searchable PDF
with embedded chapter outline bookmarks (for printing or uploading to WeRead 微信读书)."""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
from pathlib import Path
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from pinyin_util import ruby_html  # noqa: E402

BUILT_DIR = ROOT / "work" / "built"
WEB_DIR = ROOT / "web"
DIST_PDF_DIR = ROOT / "dist" / "pdf"
PRINT_HTML_DIR = ROOT / "work" / "print_html"

CHROME_CANDIDATES = [
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    *sorted(
        (Path.home() / "Library/Caches/ms-playwright").glob(
            "chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
        )
    ),
]

PRINT_CSS = """\
@page {
  size: A5 portrait;
  margin: 16mm 14mm 17mm 14mm;
  @top-center {
    content: "十万个为什么 · 1980年版现代典藏";
    font-family: "PingFang SC", sans-serif;
    font-size: 7.5pt;
    color: #888;
  }
  @bottom-center {
    content: counter(page);
    font-family: "PingFang SC", sans-serif;
    font-size: 8pt;
    color: #666;
  }
}
@page :first {
  margin: 0;
  @top-center { content: none; }
  @bottom-center { content: none; }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  color: #1f1e1a;
  font-family: "Songti SC", "STSong", "Noto Serif CJK SC", serif;
  font-size: 10.5pt;
  line-height: 1.85;
}
.cover {
  width: 148mm;
  height: 210mm;
  background: #faf6ee;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 18mm 16mm;
  text-align: center;
  page-break-after: always;
}
.cover img {
  width: 82mm;
  border-radius: 4px;
  box-shadow: 0 6px 22px rgba(0,0,0,0.22);
  margin-bottom: 10mm;
}
.cover h1 {
  font-family: "Kaiti SC", "STKaiti", serif;
  font-size: 20pt;
  margin: 0 0 3mm;
  color: #1b5e3f;
}
.cover .sub {
  font-family: "PingFang SC", sans-serif;
  font-size: 10pt;
  color: #5c5649;
  margin: 0 0 2mm;
}
.toc-page { page-break-after: always; }
.toc-page h2 {
  font-family: "Kaiti SC", "STKaiti", serif;
  color: #1b5e3f;
  text-align: center;
  font-size: 15pt;
  margin: 0 0 6mm;
}
.toc-grid {
  column-count: 1;
  font-family: "PingFang SC", sans-serif;
  font-size: 8.8pt;
  line-height: 1.75;
}
.toc-row {
  display: flex;
  justify-content: space-between;
  border-bottom: 1px dotted #ddd5c2;
  padding: 1px 0;
}
.toc-row a { color: #222; text-decoration: none; }
.toc-pg { color: #777; font-variant-numeric: tabular-nums; margin-left: 8px; }

.chapter {
  page-break-before: always;
}
.ch-head {
  text-align: center;
  margin-bottom: 4.5mm;
}
.ch-title {
  font-family: "Kaiti SC", "STKaiti", serif;
  font-size: 14.5pt;
  font-weight: 600;
  color: #164c33;
  margin: 0 0 2mm;
  line-height: 1.5;
}
.ch-meta {
  font-family: "PingFang SC", sans-serif;
  font-size: 7.8pt;
  color: #7c7566;
  margin: 0;
}
.guide-card {
  background: #f2f7f4;
  border: 0.6pt solid #cfe3d8;
  border-left: 2.5pt solid #1b5e3f;
  border-radius: 4px;
  padding: 3.5mm 4.5mm;
  margin-bottom: 4.5mm;
  font-family: "PingFang SC", sans-serif;
  font-size: 8.5pt;
  line-height: 1.6;
  break-inside: avoid;
}
.guide-hd { font-weight: 700; color: #1b5e3f; margin: 0 0 1.2mm; }
.concepts { margin: 1.8mm 0 0; color: #165437; font-size: 8pt; }
.tag {
  display: inline-block;
  background: #e2f1e8;
  padding: 0.5px 5px;
  border-radius: 99px;
  margin-right: 4px;
}
.prose p {
  text-indent: 2em;
  margin: 0 0 2.6mm;
  text-align: justify;
}
.prose.pinyin p {
  line-height: 2.55;
  text-align: left;
  letter-spacing: 0.04em;
}
ruby { ruby-position: over; margin: 0 0.08em; }
rt {
  font-family: -apple-system, Helvetica, Arial, sans-serif;
  font-size: 0.52em;
  color: #1b5e3f;
  padding: 0 1.8px;
}
.author-sign {
  text-align: right;
  font-family: "Kaiti SC", "STKaiti", serif;
  font-size: 9.5pt;
  color: #555;
  margin: 1mm 0 3.5mm;
}
.illus-wrap {
  text-align: center;
  margin: 3.5mm 0;
  break-inside: avoid;
}
.illus-wrap img {
  max-width: 78%;
  max-height: 62mm;
  height: auto;
}
.illus-cap {
  font-family: "PingFang SC", sans-serif;
  font-size: 7.8pt;
  color: #666;
  margin-top: 1.2mm;
}
.modern-card {
  background: #f2f7f7;
  border: 0.6pt solid #c8dedc;
  border-left: 2.5pt solid #0f766e;
  border-radius: 4px;
  padding: 3.5mm 4.5mm;
  margin: 4mm 0;
  font-family: "PingFang SC", sans-serif;
  font-size: 8.4pt;
  line-height: 1.65;
  break-inside: avoid;
}
.modern-card.revised {
  background: #fdf6ec;
  border-color: #ecd2a6;
  border-left-color: #b45309;
}
.modern-hd { font-weight: 700; color: #0f766e; margin: 0 0 1mm; }
.modern-card.revised .modern-hd { color: #b45309; }
.modern-sub { font-weight: 700; margin: 0 0 1.2mm; color: #222; }
.modern-ms { font-size: 7.6pt; color: #666; margin: 1.5mm 0 0; }

.kids-card {
  background: #fefaf0;
  border: 0.6pt solid #ebd4a4;
  border-left: 2.5pt solid #d97706;
  border-radius: 4px;
  padding: 3.5mm 4.5mm;
  margin: 4mm 0;
  font-size: 9.6pt;
  break-inside: avoid;
}
.kids-hd {
  font-family: "PingFang SC", sans-serif;
  font-weight: 700;
  font-size: 8.4pt;
  color: #b45309;
  margin: 0 0 1.5mm;
}
.fun-q {
  font-family: "PingFang SC", sans-serif;
  font-size: 8.2pt;
  color: #92400e;
  font-weight: 700;
  margin: 2mm 0 0;
}
.links-card {
  border-top: 0.5pt solid #dfd7c4;
  padding-top: 2.5mm;
  margin-top: 3.5mm;
  font-family: "PingFang SC", sans-serif;
  font-size: 8pt;
  line-height: 1.55;
  color: #444;
  break-inside: avoid;
}
.links-card ul { margin: 1.5mm 0 0; padding-left: 4.5mm; }
.links-card li { margin-bottom: 1mm; }
"""


def find_chrome() -> Path:
    for p in CHROME_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError("No Chrome/Chromium binary found for PDF export")


def esc(s: str) -> str:
    return html.escape(str(s or ""), quote=True)


def status_label(status: str) -> str:
    return {"revised": "认知更新", "expanded": "前沿拓展", "confirmed": "结论延续"}.get(status, "科学进展")


def build_print_html(vol: dict, mode: str) -> Path:
    PRINT_HTML_DIR.mkdir(parents=True, exist_ok=True)
    mode_suffix = {
        "standard": "现代典藏版",
        "pinyin": "逐字拼音版",
        "kids-pinyin": "少儿亲子拼音版",
    }[mode]
    book_title = f"十万个为什么（1980版）· {vol['vol_name']}"
    use_py = mode in ("pinyin", "kids-pinyin")

    cover_uri = (WEB_DIR / vol["cover"]).resolve().as_uri()
    parts: list[str] = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>",
        f"<title>{esc(book_title)} · {esc(mode_suffix)}</title>",
        f"<style>{PRINT_CSS}</style></head><body>",
        "<section class='cover'>",
        f"<img src='{cover_uri}' alt='封面'>",
        f"<h1>{esc(book_title)}</h1>",
        f"<p class='sub'>{esc(mode_suffix)} · 全册 {len(vol['articles'])} 篇</p>",
        "<p class='sub'>1980 年第四版底本精校 · 知识导读 · 跨学科关联 · 当代科学进展 · 逐字拼音</p>",
        "</section>",
        "<section class='toc-page'><h2>目 录</h2><div class='toc-grid'>",
    ]
    for art in vol["articles"]:
        parts.append(
            f"<div class='toc-row'><a href='#ch-{art['n']}'>{art['n']}. {esc(art['title'])}</a>"
            f"<span class='toc-pg'>原书 p.{art['page']}</span></div>"
        )
    parts.append("</div></section>")

    for art in vol["articles"]:
        n = int(art["n"])
        title_h = ruby_html(art["title"], art.get("title_py", ""), esc) if use_py else esc(art["title"])
        meta = f"第 {n} 篇 · 1980 年版《{vol['vol_name']}》第 {art['page']}"
        if art.get("end_page") and art["end_page"] != art["page"]:
            meta += f"–{art['end_page']}"
        meta += " 页" + (f" · 原作者：{art['author']}" if art.get("author") else "")

        parts.append(f"<section class='chapter' id='ch-{n}'>")
        parts.append(f"<div class='ch-head'><h2 class='ch-title'>{title_h}</h2><p class='ch-meta'>{esc(meta)}</p></div>")

        g = art.get("guide")
        if g:
            lvl = g.get("reading_level", "")
            tags = "".join(f"<span class='tag'>{esc(c)}</span>" for c in g.get("concepts", []))
            parts.append(
                "<div class='guide-card'>"
                f"<div class='guide-hd'>知识导读{(' · ' + esc(lvl)) if lvl else ''}</div>"
                f"<div>{esc(g['summary'])}</div>"
                f"<div class='concepts'>核心概念：{tags}</div>"
                "</div>"
            )

        ke = art.get("kids_edition")
        if mode == "kids-pinyin" and ke:
            parts.append("<div class='kids-card'><div class='kids-hd'>少儿亲子共读版（6–10 岁 · 逐字拼音）</div>")
            parts.append(f"<div class='prose pinyin'><p>{ruby_html(ke['intro'], ke.get('intro_py', ''), esc)}</p>")
            for i, p in enumerate(ke["paras"]):
                py = (ke.get("paras_py") or [""] * len(ke["paras"]))[i]
                parts.append(f"<p>{ruby_html(p, py, esc)}</p>")
            parts.append(f"</div><div class='fun-q'>亲子小思考：{esc(ke['fun_question'])}</div></div>")

        prose_cls = "prose pinyin" if mode == "pinyin" else "prose"
        parts.append(f"<div class='{prose_cls}'>")
        for i, p in enumerate(art["paras"]):
            py = (art.get("paras_py") or [""] * len(art["paras"]))[i]
            txt = ruby_html(p, py, esc) if mode == "pinyin" else esc(p)
            parts.append(f"<p>{txt}</p>")
        parts.append("</div>")
        if art.get("author"):
            parts.append(f"<div class='author-sign'>（{esc(art['author'])}）</div>")

        for it in art.get("illustrations") or []:
            img_disk = WEB_DIR / it["src"]
            if not img_disk.exists():
                continue
            cap = it.get("caption") or f"原书第 {it.get('page', art['page'])} 页插图"
            parts.append(
                f"<div class='illus-wrap'><img src='{img_disk.resolve().as_uri()}' alt='{esc(cap)}'>"
                f"<div class='illus-cap'>{esc(cap)}（原书第 {it.get('page', art['page'])} 页）</div></div>"
            )

        if mode != "kids-pinyin" and ke:
            parts.append("<div class='kids-card'><div class='kids-hd'>少儿亲子共读版</div><div class='prose'>")
            parts.append(f"<p>{esc(ke['intro'])}</p>")
            for p in ke["paras"]:
                parts.append(f"<p>{esc(p)}</p>")
            parts.append(f"</div><div class='fun-q'>亲子小思考：{esc(ke['fun_question'])}</div></div>")

        ms = art.get("modern_science")
        if ms:
            cls = "modern-card revised" if ms.get("status") == "revised" else "modern-card"
            parts.append(
                f"<div class='{cls}'>"
                f"<div class='modern-hd'>当代科学进展（1980 → 今 · {esc(status_label(ms.get('status', '')))}）</div>"
                f"<div class='modern-sub'>{esc(ms['headline'])}</div>"
                f"<div>{esc(ms['update_text'])}</div>"
                f"<div class='modern-ms'>参考学科 / 里程碑：{esc(ms['milestone'])}</div>"
                "</div>"
            )

        links = art.get("cross_links") or []
        if links:
            lis = "".join(
                f"<li><strong>{esc(lk['target_title'])}</strong>（另见《{esc(lk['target_vol_name'])}》第 {lk['target_page']} 页 · 关联「{esc(lk['bridge_topic'])}」）：{esc(lk['reason'])}</li>"
                for lk in links
            )
            parts.append(f"<div class='links-card'><strong>跨学科延伸阅读</strong><ul>{lis}</ul></div>")

        parts.append("</section>")

    parts.append("</body></html>")
    out_html = PRINT_HTML_DIR / f"{vol['vol_code']}_{mode}.html"
    out_html.write_text("\n".join(parts), encoding="utf-8")
    return out_html


def inject_bookmarks(raw_pdf: Path, final_pdf: Path, vol: dict) -> int:
    reader = PdfReader(str(raw_pdf))
    writer = PdfWriter()
    writer.append(str(raw_pdf))

    # Locate every chapter page cleanly via Chrome's PDF named destinations (/ch-1 .. /ch-N)
    nd = reader.named_destinations
    dest_page: dict[int, int] = {}
    for art in vol["articles"]:
        n = int(art["n"])
        for key in (f"/ch-{n}", f"ch-{n}"):
            if key in nd:
                pg = reader.get_destination_page_number(nd[key])
                if pg is not None:
                    dest_page[n] = pg
                    break

    writer.add_outline_item(title="封面", page_number=0)
    if len(reader.pages) > 1:
        writer.add_outline_item(title="目录", page_number=1)
    root_bm = writer.add_outline_item(
        title=f"《十万个为什么》{vol['vol_name']}（{len(vol['articles'])}篇）",
        page_number=min(1, len(reader.pages) - 1),
    )
    added = 0
    for art in vol["articles"]:
        n = int(art["n"])
        pg = dest_page.get(n)
        if pg is not None:
            writer.add_outline_item(title=f"{n}. {art['title']}", page_number=pg, parent=root_bm)
            added += 1

    writer.add_metadata(
        {
            "/Title": f"十万个为什么（1980版）· {vol['vol_name']}",
            "/Author": "少年儿童出版社（1980年版）· AI 现代整理",
            "/Creator": "swhy-1980 PDF exporter",
        }
    )
    with open(final_pdf, "wb") as f:
        writer.write(f)
    return added


def export_pdf(vol_code: str, mode: str = "standard") -> Path:
    vol = json.loads((BUILT_DIR / f"{vol_code}.json").read_text(encoding="utf-8"))
    DIST_PDF_DIR.mkdir(parents=True, exist_ok=True)
    html_path = build_print_html(vol, mode)

    mode_suffix = {
        "standard": "现代典藏版",
        "pinyin": "逐字拼音版",
        "kids-pinyin": "少儿亲子拼音版",
    }[mode]
    safe_name = vol["vol_name"].replace("（", "").replace("）", "")
    final_pdf = DIST_PDF_DIR / f"十万个为什么_1980_{safe_name}_{mode_suffix}.pdf"
    raw_pdf = PRINT_HTML_DIR / f"{vol_code}_{mode}_raw.pdf"

    chrome = find_chrome()
    cmd = [
        str(chrome),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--allow-file-access-from-files",
        "--no-pdf-header-footer",
        f"--print-to-pdf={raw_pdf}",
        html_path.resolve().as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    bm_count = inject_bookmarks(raw_pdf, final_pdf, vol)
    reader = PdfReader(str(final_pdf))
    print(
        f"PDF exported: {final_pdf} ({final_pdf.stat().st_size / 1024 / 1024:.2f} MB, "
        f"{len(reader.pages)} pages, {bm_count}/{len(vol['articles'])} chapter bookmarks)"
    )
    return final_pdf


def main() -> int:
    ap = argparse.ArgumentParser(description="Export 1980 SWHY volume to print-grade PDF with bookmarks")
    ap.add_argument("--vol", default="动物_1")
    ap.add_argument("--mode", choices=["standard", "pinyin", "kids-pinyin"], default="standard")
    ap.add_argument("--all-modes", action="store_true", help="Export standard + pinyin PDFs")
    args = ap.parse_args()

    modes = ["standard", "pinyin", "kids-pinyin"] if args.all_modes else [args.mode]
    for m in modes:
        export_pdf(args.vol, m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
