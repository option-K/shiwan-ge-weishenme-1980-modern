#!/usr/bin/env python3
"""Export any built volume of 1980 《十万个为什么》 to a standards-compliant EPUB 3.0
(+ NCX fallback) ebook for WeRead (微信读书), Apple Books, and Kindle."""

from __future__ import annotations

import argparse
import html
import json
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from pinyin_util import ruby_html  # noqa: E402

BUILT_DIR = ROOT / "work" / "built"
WEB_DIR = ROOT / "web"
DIST_EPUB_DIR = ROOT / "dist" / "epub"

BOOK_CSS = """\
@charset "UTF-8";
body {
  font-family: "Songti SC", "STSong", "Noto Serif CJK SC", "Source Han Serif SC", serif;
  line-height: 1.85;
  margin: 0;
  padding: 0 0.6em;
  color: #222;
}
h1, h2, h3 {
  font-family: "Kaiti SC", "STKaiti", "KaiTi", "PingFang SC", serif;
  line-height: 1.4;
  color: #164e34;
}
h1.art-title {
  font-size: 1.45em;
  text-align: center;
  margin: 0.6em 0 0.3em;
}
.art-meta {
  text-align: center;
  font-size: 0.8em;
  color: #6b6659;
  margin-bottom: 1.1em;
}
.guide-box {
  background: #f1f7f3;
  border: 1px solid #cfe3d8;
  border-left: 4px solid #1b5e3f;
  border-radius: 6px;
  padding: 0.75em 0.9em;
  margin: 0 0 1.2em;
  font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  font-size: 0.88em;
  line-height: 1.65;
}
.guide-title {
  font-weight: bold;
  color: #1b5e3f;
  margin: 0 0 0.35em;
}
.concepts {
  margin: 0.45em 0 0;
  font-size: 0.92em;
  color: #165437;
}
.concept-tag {
  display: inline-block;
  background: #e2f1e8;
  padding: 0.1em 0.45em;
  border-radius: 99px;
  margin-right: 0.35em;
}
.prose p {
  text-indent: 2em;
  margin: 0 0 0.85em;
  text-align: justify;
}
.prose.pinyin p {
  line-height: 2.55;
  text-align: left;
}
ruby { ruby-position: over; margin: 0 0.08em; }
rt {
  font-family: sans-serif;
  font-size: 0.54em;
  color: #1b5e3f;
  padding: 0 2px;
}
.author-sign {
  text-align: right;
  font-family: "Kaiti SC", "STKaiti", serif;
  color: #555;
  margin: 0.4em 0 1em;
}
figure.illus {
  margin: 1em 0;
  text-align: center;
  page-break-inside: avoid;
}
figure.illus img {
  max-width: 92%;
  max-height: 24em;
  height: auto;
}
figure.illus figcaption {
  font-family: sans-serif;
  font-size: 0.82em;
  color: #666;
  margin-top: 0.35em;
}
.modern-box {
  background: #f4f8f7;
  border: 1px solid #cce0dd;
  border-left: 4px solid #0f766e;
  border-radius: 6px;
  padding: 0.75em 0.9em;
  margin: 1.2em 0;
  font-family: "PingFang SC", "Hiragino Sans GB", sans-serif;
  font-size: 0.88em;
  line-height: 1.7;
}
.modern-box.revised {
  background: #fdf6ec;
  border-color: #eed4a8;
  border-left-color: #b45309;
}
.modern-label {
  font-weight: bold;
  color: #0f766e;
  margin: 0 0 0.25em;
}
.modern-box.revised .modern-label { color: #b45309; }
.modern-headline {
  font-weight: bold;
  margin: 0 0 0.3em;
  color: #222;
}
.modern-milestone {
  margin: 0.4em 0 0;
  font-size: 0.88em;
  color: #666;
}
.links-box {
  border-top: 1px solid #ddd6c5;
  padding-top: 0.7em;
  margin-top: 1.1em;
  font-family: "PingFang SC", sans-serif;
  font-size: 0.85em;
  line-height: 1.6;
}
.links-box ul {
  margin: 0.4em 0 0;
  padding-left: 1.2em;
}
.links-box li { margin-bottom: 0.35em; }
.kids-box {
  background: #fefaf0;
  border: 1px solid #ebd4a4;
  border-left: 4px solid #d97706;
  border-radius: 6px;
  padding: 0.75em 0.9em;
  margin: 1.1em 0;
}
.kids-title {
  font-family: "PingFang SC", sans-serif;
  font-weight: bold;
  color: #b45309;
  font-size: 0.9em;
  margin: 0 0 0.4em;
}
.fun-q {
  margin: 0.6em 0 0;
  font-family: "PingFang SC", sans-serif;
  font-size: 0.88em;
  color: #92400e;
  font-weight: bold;
}
.cover-page { text-align: center; padding: 1em 0; }
.cover-page img { max-width: 85%; max-height: 82vh; }
.preface-page p { text-indent: 2em; margin: 0 0 0.8em; }
"""


def xesc(s: str) -> str:
    return html.escape(str(s or ""), quote=True)


def wrap_xhtml(title: str, body_html: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{xesc(title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="styles/book.css"/>\n'
        "</head>\n"
        f"<body>\n{body_html}\n</body>\n"
        "</html>\n"
    )


def render_para(text: str, py: str, with_pinyin: bool) -> str:
    if with_pinyin and py:
        return ruby_html(text, py, xesc)
    return xesc(text)


def status_label(status: str) -> str:
    return {"revised": "认知更新", "expanded": "前沿拓展", "confirmed": "结论延续"}.get(status, "科学进展")


def build_chapter_xhtml(
    vol: dict,
    art: dict,
    mode: str,
    image_map: dict[str, str],
) -> str:
    """mode: 'standard' (1980 full + modern + kids appendix), 'pinyin' (full pinyin on 1980), 'kids-pinyin' (kids first with pinyin)."""
    use_pinyin = mode in ("pinyin", "kids-pinyin")
    parts: list[str] = []

    title_rendered = render_para(art["title"], art.get("title_py", ""), use_pinyin)
    parts.append(f'<h1 class="art-title">{title_rendered}</h1>')
    meta = f"1980 年版《{vol['vol_name']}》· 第 {art['n']} 篇 · 原书第 {art['page']}"
    if art.get("end_page") and art["end_page"] != art["page"]:
        meta += f"–{art['end_page']}"
    meta += " 页"
    if art.get("author"):
        meta += f" · 原作者：{art['author']}"
    parts.append(f'<p class="art-meta">{xesc(meta)}</p>')

    # Knowledge Guide
    g = art.get("guide")
    if g:
        lvl = g.get("reading_level", "")
        parts.append('<div class="guide-box">')
        parts.append(f'<p class="guide-title">知识导读{(" · " + xesc(lvl)) if lvl else ""}</p>')
        parts.append(f'<p style="margin:0;">{xesc(g["summary"])}</p>')
        if g.get("concepts"):
            tags = "".join(f'<span class="concept-tag">{xesc(c)}</span>' for c in g["concepts"])
            parts.append(f'<p class="concepts">核心概念：{tags}</p>')
        parts.append("</div>")

    # Kids edition first if mode == 'kids-pinyin'
    ke = art.get("kids_edition")
    if mode == "kids-pinyin" and ke:
        parts.append('<div class="kids-box">')
        parts.append('<p class="kids-title">少儿亲子共读版（适合 6–10 岁 · 带逐字拼音）</p>')
        parts.append(f'<div class="prose pinyin"><p>{render_para(ke["intro"], ke.get("intro_py", ""), True)}</p>')
        for i, p in enumerate(ke["paras"]):
            py = (ke.get("paras_py") or [""] * len(ke["paras"]))[i]
            parts.append(f"<p>{render_para(p, py, True)}</p>")
        parts.append("</div>")
        parts.append(f'<p class="fun-q">亲子小思考：{xesc(ke["fun_question"])}</p>')
        parts.append("</div>")

    # Original 1980 body
    if mode == "kids-pinyin":
        parts.append('<h2 style="font-size:1.05em;margin-top:1.2em;">1980 年原书全文</h2>')
    prose_cls = "prose pinyin" if (mode == "pinyin") else "prose"
    parts.append(f'<div class="{prose_cls}">')
    for i, p in enumerate(art["paras"]):
        py = (art.get("paras_py") or [""] * len(art["paras"]))[i]
        parts.append(f"<p>{render_para(p, py, mode == 'pinyin')}</p>")
    parts.append("</div>")
    if art.get("author"):
        parts.append(f'<p class="author-sign">（{xesc(art["author"])}）</p>')

    # Illustrations
    for it in art.get("illustrations") or []:
        epub_img = image_map.get(it["src"])
        if not epub_img:
            continue
        cap = it.get("caption") or f"原书第 {it.get('page', art['page'])} 页插图"
        parts.append('<figure class="illus">')
        parts.append(f'  <img src="{xesc(epub_img)}" alt="{xesc(cap)}"/>')
        parts.append(f'  <figcaption>{xesc(cap)}（原书第 {it.get("page", art["page"])} 页）</figcaption>')
        parts.append("</figure>")

    # Kids edition appendix in standard/pinyin modes
    if mode != "kids-pinyin" and ke:
        parts.append('<div class="kids-box">')
        parts.append('<p class="kids-title">少儿导读（亲子共读版）</p>')
        parts.append(f'<div class="prose"><p>{xesc(ke["intro"])}</p>')
        for p in ke["paras"]:
            parts.append(f"<p>{xesc(p)}</p>")
        parts.append("</div>")
        parts.append(f'<p class="fun-q">亲子小思考：{xesc(ke["fun_question"])}</p>')
        parts.append("</div>")

    # Modern Science Progress
    ms = art.get("modern_science")
    if ms:
        cls = "modern-box revised" if ms.get("status") == "revised" else "modern-box"
        parts.append(f'<div class="{cls}">')
        parts.append(f'<p class="modern-label">当代科学进展（1980 → 今 · {xesc(status_label(ms.get("status", "")))}）</p>')
        parts.append(f'<p class="modern-headline">{xesc(ms["headline"])}</p>')
        parts.append(f'<p style="margin:0;">{xesc(ms["update_text"])}</p>')
        parts.append(f'<p class="modern-milestone">参考学科 / 里程碑：{xesc(ms["milestone"])}</p>')
        parts.append("</div>")

    # Cross-disciplinary Links
    links = art.get("cross_links") or []
    if links:
        parts.append('<div class="links-box">')
        parts.append("<strong>跨学科延伸阅读</strong><ul>")
        for lk in links:
            if lk["target_vol"] == vol["vol_code"]:
                href = f'ch{int(lk["target_n"]):03d}.xhtml'
                title_html = f'<a href="{href}">{xesc(lk["target_title"])}</a>'
            else:
                title_html = f'<strong>{xesc(lk["target_title"])}</strong>'
            parts.append(
                f'<li>{title_html} — 另见《{xesc(lk["target_vol_name"])}》· 第 {lk["target_page"]} 页 · '
                f'关联「{xesc(lk["bridge_topic"])}」：{xesc(lk["reason"])}</li>'
            )
        parts.append("</ul></div>")

    xhtml = wrap_xhtml(art["title"], "\n".join(parts))
    # Strict XML well-formedness check
    ET.fromstring(xhtml.encode("utf-8"))
    return xhtml


def export_epub(vol_code: str, mode: str = "standard", out_path: Path | None = None) -> Path:
    vol_json = BUILT_DIR / f"{vol_code}.json"
    vol = json.loads(vol_json.read_text(encoding="utf-8"))
    DIST_EPUB_DIR.mkdir(parents=True, exist_ok=True)

    mode_suffix = {
        "standard": "现代典藏版",
        "pinyin": "逐字拼音版",
        "kids-pinyin": "少儿亲子拼音版",
    }[mode]
    book_title = f"十万个为什么（1980版）· {vol['vol_name']} · {mode_suffix}"
    if out_path is None:
        safe_name = vol["vol_name"].replace("（", "").replace("）", "")
        out_path = DIST_EPUB_DIR / f"十万个为什么_1980_{safe_name}_{mode_suffix}.epub"

    book_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'swhy1980.{vol_code}.{mode}')}"
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Collect cover & illustrations
    manifest_items: list[str] = []
    image_files: list[tuple[str, Path]] = []
    image_map: dict[str, str] = {}

    cover_src = WEB_DIR / vol["cover"]
    has_cover = cover_src.exists()
    if has_cover:
        image_files.append(("images/cover.jpg", cover_src))
        manifest_items.append('<item id="cover-img" href="images/cover.jpg" media-type="image/jpeg" properties="cover-image"/>')

    img_counter = 0
    for art in vol["articles"]:
        for it in art.get("illustrations") or []:
            src = it["src"]
            if src in image_map:
                continue
            disk_path = WEB_DIR / src
            if not disk_path.exists():
                continue
            img_counter += 1
            ext = disk_path.suffix.lower() or ".jpg"
            mtype = "image/png" if ext == ".png" else "image/jpeg"
            epub_rel = f"images/fig_{img_counter:04d}{ext}"
            image_map[src] = epub_rel
            image_files.append((epub_rel, disk_path))
            manifest_items.append(f'<item id="img-{img_counter:04d}" href="{epub_rel}" media-type="{mtype}"/>')

    # Build XHTML documents
    xhtml_files: list[tuple[str, str]] = []
    spine_ids: list[str] = []
    nav_entries: list[tuple[str, str]] = []

    if has_cover:
        cover_xhtml = wrap_xhtml(
            book_title,
            f'<div class="cover-page"><img src="images/cover.jpg" alt="{xesc(book_title)}"/>'
            f'<p style="margin-top:0.8em;color:#666;font-size:0.9em;">{xesc(book_title)}</p></div>',
        )
        xhtml_files.append(("cover.xhtml", cover_xhtml))
        manifest_items.append('<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>')
        spine_ids.append("cover")
        nav_entries.append(("cover.xhtml", "封面"))

    preface_body = (
        f'<div class="preface-page"><h1 class="art-title">{xesc(book_title)}</h1>'
        f'<p class="art-meta">1980 年第四版现代重排 · 全册共 {len(vol["articles"])} 篇</p>'
        "<p>本电子书以 1980 年上海少年儿童出版社第四版《十万个为什么》原始扫描件为底本，对照原书目录补全并精校全册篇目与插图，保留 1980 年代原书质朴严谨的科普笔法。</p>"
        "<p>每篇新增「知识导读」「核心概念」「跨学科延伸阅读」「当代科学进展（1980 → 今）」与「少儿亲子共读版」，兼顾大龄青少年的科学深度与低龄儿童的拼音识字阅读体验。</p>"
        "<p>本电子书仅供个人学习、家庭亲子阅读与研究存档使用。</p></div>"
    )
    xhtml_files.append(("preface.xhtml", wrap_xhtml("出版与阅读说明", preface_body)))
    manifest_items.append('<item id="preface" href="preface.xhtml" media-type="application/xhtml+xml"/>')
    spine_ids.append("preface")
    nav_entries.append(("preface.xhtml", "阅读说明"))

    for art in vol["articles"]:
        ch_id = f"ch{int(art['n']):03d}"
        ch_file = f"{ch_id}.xhtml"
        xhtml = build_chapter_xhtml(vol, art, mode, image_map)
        xhtml_files.append((ch_file, xhtml))
        manifest_items.append(f'<item id="{ch_id}" href="{ch_file}" media-type="application/xhtml+xml"/>')
        spine_ids.append(ch_id)
        nav_entries.append((ch_file, f"{art['n']}. {art['title']}"))

    # EPUB 3 nav.xhtml
    nav_lis = "\n".join(f'      <li><a href="{href}">{xesc(lbl)}</a></li>' for href, lbl in nav_entries)
    nav_xhtml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        "  <title>目录</title>\n"
        '  <link rel="stylesheet" type="text/css" href="styles/book.css"/>\n'
        "</head>\n"
        "<body>\n"
        '  <nav epub:type="toc" id="toc">\n'
        "    <h1>目录</h1>\n"
        "    <ol>\n"
        f"{nav_lis}\n"
        "    </ol>\n"
        "  </nav>\n"
        "</body>\n"
        "</html>\n"
    )
    ET.fromstring(nav_xhtml.encode("utf-8"))

    # EPUB 2 toc.ncx fallback
    ncx_points = "\n".join(
        f'    <navPoint id="np-{i+1}" playOrder="{i+1}"><navLabel><text>{xesc(lbl)}</text></navLabel><content src="{href}"/></navPoint>'
        for i, (href, lbl) in enumerate(nav_entries)
    )
    toc_ncx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        "  <head>\n"
        f'    <meta name="dtb:uid" content="{book_uid}"/>\n'
        '    <meta name="dtb:depth" content="1"/>\n'
        '    <meta name="dtb:totalPageCount" content="0"/>\n'
        '    <meta name="dtb:maxPageNumber" content="0"/>\n'
        "  </head>\n"
        f"  <docTitle><text>{xesc(book_title)}</text></docTitle>\n"
        "  <navMap>\n"
        f"{ncx_points}\n"
        "  </navMap>\n"
        "</ncx>\n"
    )
    ET.fromstring(toc_ncx.encode("utf-8"))

    # content.opf
    manifest_block = "\n    ".join(
        [
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '<item id="css" href="styles/book.css" media-type="text/css"/>',
            *manifest_items,
        ]
    )
    spine_block = "\n    ".join(f'<itemref idref="{sid}"/>' for sid in spine_ids)
    content_opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="zh-CN">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="bookid">{book_uid}</dc:identifier>\n'
        f"    <dc:title>{xesc(book_title)}</dc:title>\n"
        "    <dc:creator>少年儿童出版社（1980年版）· AI 现代整理</dc:creator>\n"
        "    <dc:language>zh-CN</dc:language>\n"
        f'    <meta property="dcterms:modified">{modified}</meta>\n'
        '    <meta name="cover" content="cover-img"/>\n'
        "  </metadata>\n"
        "  <manifest>\n"
        f"    {manifest_block}\n"
        "  </manifest>\n"
        '  <spine toc="ncx">\n'
        f"    {spine_block}\n"
        "  </spine>\n"
        "</package>\n"
    )
    ET.fromstring(content_opf.encode("utf-8"))

    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    )

    with zipfile.ZipFile(out_path, "w") as zf:
        # EPUB spec: mimetype MUST be first and uncompressed
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", content_opf, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", toc_ncx, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/styles/book.css", BOOK_CSS, compress_type=zipfile.ZIP_DEFLATED)
        for fname, content in xhtml_files:
            zf.writestr(f"OEBPS/{fname}", content, compress_type=zipfile.ZIP_DEFLATED)
        for rel_img, disk_path in image_files:
            zf.write(disk_path, f"OEBPS/{rel_img}", compress_type=zipfile.ZIP_DEFLATED)

    print(f"EPUB exported: {out_path} ({out_path.stat().st_size / 1024 / 1024:.2f} MB, {len(vol['articles'])} chapters, {len(image_files)} images)")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Export 1980 SWHY volume to EPUB 3.0")
    ap.add_argument("--vol", default="动物_1")
    ap.add_argument("--mode", choices=["standard", "pinyin", "kids-pinyin"], default="standard")
    ap.add_argument("--all-modes", action="store_true", help="Export standard + pinyin + kids-pinyin EPUBs")
    args = ap.parse_args()

    modes = ["standard", "pinyin", "kids-pinyin"] if args.all_modes else [args.mode]
    for m in modes:
        export_epub(args.vol, m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
