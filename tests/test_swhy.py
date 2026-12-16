"""End-to-end verification tests for 1980 《十万个为什么》 modernization project."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from ingest_colab import filter_text_fixes, is_1980_orthography_false_positive  # noqa: E402
from pinyin_util import is_han, paragraph_pinyin, ruby_html  # noqa: E402


def parse_js_var(path: Path):
    text = path.read_text(encoding="utf-8")
    idx = text.find("=")
    # Handle window.SWHY_VOL["..."]={...}
    if "window.SWHY_VOL[" in text:
        idx = text.find("]=") + 1
    payload = text[idx + 1 :].strip().rstrip(";")
    return json.loads(payload)


def test_pinyin_alignment_and_polyphones():
    samples = [
        ("螃蟹为什么吐沫？", ["páng", "xiè", "wèi", "shén", "me", "tǔ", "mò"]),
        ("离开水后也不会干死。", ["lí", "kāi", "shuǐ", "hòu", "yě", "bù", "huì", "gān", "sǐ"]),
        ("甲壳动物的粘液", ["jiǎ", "qiào", "dòng", "wù", "de", "nián", "yè"]),
        ("形成了无数气泡", ["xíng", "chéng", "le", "wú", "shù", "qì", "pào"]),
        ("鳑鲏鱼和鮣鱼", ["páng", "pí", "yú", "hé", "yìn", "yú"]),
    ]
    for text, expected in samples:
        py = paragraph_pinyin(text)
        got = py.split(" ")
        assert len(got) == sum(1 for c in text if is_han(c))
        assert got == expected, f"Mismatch for {text}: got {got}, expected {expected}"
    rendered = ruby_html("螃蟹(2只)", paragraph_pinyin("螃蟹(2只)"), lambda s: s)
    assert rendered == "<ruby>螃<rt>páng</rt></ruby><ruby>蟹<rt>xiè</rt></ruby>(2<ruby>只<rt>zhī</rt></ruby>)"


def test_ingest_colab_1980_orthography_filter():
    # Single-char and phrase-level 1980 legal orthography must be rejected
    assert is_1980_orthography_false_positive("象", "像")[0] is True
    assert is_1980_orthography_false_positive("象鸟类", "像鸟类")[0] is True
    assert is_1980_orthography_false_positive("粘", "黏")[0] is True
    assert is_1980_orthography_false_positive("那末", "那么")[0] is True
    # Genuine OCR typo must NOT be rejected
    assert is_1980_orthography_false_positive("附蹠臂", "附蹠骨")[0] is False

    paras = ["它象鸟类一样，附蹠臂很长。"]
    raw_fixes = [
        {"from": "象鸟类", "to": "像鸟类", "why": "改为像"},
        {"from": "附蹠臂", "to": "附蹠骨", "why": "OCR错字"},
        {"from": "不存在的子串", "to": "修正", "why": "幻觉"},
    ]
    kept, dropped = filter_text_fixes(raw_fixes, paras)
    assert [x["from"] for x in kept] == ["附蹠臂"]
    assert len(dropped) == 2


def _assert_vol_enrichment(vol_code: str, expected_count: int) -> None:
    enr_path = ROOT / "enrichments" / f"{vol_code}.json"
    assert enr_path.exists(), f"{enr_path} missing"
    enr = json.loads(enr_path.read_text(encoding="utf-8"))
    assert enr["count"] == expected_count
    arts = enr["articles"]
    assert [a["n"] for a in arts] == list(range(1, expected_count + 1))

    cat = json.loads((ROOT / "work" / "base" / "all_catalog.json").read_text(encoding="utf-8"))
    cat_keys = {(c["vol_code"], int(c["n"])) for c in cat}

    for a in arts:
        assert a["guide"]["summary"].strip()
        assert 2 <= len(a["guide"]["concepts"]) <= 5
        assert a["guide"]["reading_level"] in {"低龄友好", "小学中高年级", "初中进阶"}
        links = a["cross_links"]
        assert 3 <= len(links) <= 5
        other_vols = [lk for lk in links if lk["target_vol"] != vol_code]
        assert len(other_vols) >= 2, f"{vol_code} #{a['n']} has <2 cross-volume links"
        for lk in links:
            key = (lk["target_vol"], int(lk["target_n"]))
            assert key in cat_keys, f"Broken link in {vol_code} #{a['n']}: {lk}"
            assert key != (vol_code, int(a["n"])), f"Self-link in {vol_code} #{a['n']}"
        ms = a["modern_science"]
        assert ms["status"] in {"confirmed", "expanded", "revised"}
        assert len(ms["update_text"]) >= 60
        ke = a["kids_edition"]
        assert len(ke["paras"]) >= 2
        assert ke["fun_question"].strip()


def _load_manifest() -> dict:
    return parse_js_var(ROOT / "web" / "data" / "manifest.js")


def _enriched_vol_map() -> dict[str, dict]:
    manifest = _load_manifest()
    return {v["vol_code"]: v for v in manifest["volumes"] if v.get("enriched")}


def _short_vol_name(vol_code: str, title: str) -> str:
    return title.replace("（", "").replace("）", "")


def test_all_enriched_volumes_completeness_and_integrity():
    enriched_vols = _enriched_vol_map()
    assert len(enriched_vols) >= 5, f"Expected >=5 enriched volumes, got {list(enriched_vols)}"
    for vc, meta in enriched_vols.items():
        _assert_vol_enrichment(vc, int(meta["article_count"]))

    # Verify bidirectional cross-volume links between 动物_1 and 动物_2
    enr1 = json.loads((ROOT / "enrichments" / "动物_1.json").read_text(encoding="utf-8"))
    enr2 = json.loads((ROOT / "enrichments" / "动物_2.json").read_text(encoding="utf-8"))
    v1_to_v2 = sum(1 for a in enr1["articles"] for lk in a["cross_links"] if lk["target_vol"] == "动物_2")
    v2_to_v1 = sum(1 for a in enr2["articles"] for lk in a["cross_links"] if lk["target_vol"] == "动物_1")
    assert v1_to_v2 >= 50
    assert v2_to_v1 >= 50


def test_built_web_bundles_and_assets():
    manifest = _load_manifest()
    assert manifest["stats"]["volumes"] == 14
    total_articles = int(manifest["stats"]["total_articles"])
    assert total_articles >= 1876
    assert sum(int(v["article_count"]) for v in manifest["volumes"]) == total_articles

    enriched_vols = _enriched_vol_map()
    assert int(manifest["stats"]["enriched_articles"]) == sum(int(v["article_count"]) for v in enriched_vols.values())

    catalog = parse_js_var(ROOT / "web" / "data" / "catalog.js")
    assert len(catalog) == 14
    for v in manifest["volumes"]:
        assert len(catalog[v["vol_code"]]["toc"]) == int(v["article_count"])

    search = parse_js_var(ROOT / "web" / "data" / "search_index.js")
    assert len(search) == total_articles

    # Verify all 14 covers and volume JS bundles exist
    for v in manifest["volumes"]:
        assert (ROOT / "web" / v["cover"]).exists(), f"Missing cover {v['cover']}"
        assert (ROOT / "web" / "data" / "vols" / f"{v['vol_code']}.js").exists()

    # Verify key recovered 1980 articles across enriched volumes
    expected_recovered = {
        "动物_1": {
            63: "为什么臭虫能耐饥寒？",
            82: "为什么愈靠近村庄的玉米田玉米螟愈多？",
            85: "为什么苍蝇、蚊子飞起来嗡嗡叫，而蝴蝶却没有声音？",
        },
        "动物_2": {
            17: "蛇为什么能吞下比它的头大得多的食物？",
            69: "鸡蛋的两头为什么一头大一头小？",
            73: "如何辨认小鸡雌雄？",
            132: "“四不象”是一种什么动物？",
        },
        "物理_1": {
            1: "物质除了固态、液态和气态以外，还有其他形态吗？",
        },
    }

    for vc, meta in enriched_vols.items():
        vol = json.loads((ROOT / "work" / "built" / f"{vc}.json").read_text(encoding="utf-8"))
        assert len(vol["articles"]) == int(meta["article_count"])
        assert vol["enriched"] is True
        assert vol["has_scans"] is True
        titles = {a["n"]: a["title"] for a in vol["articles"]}
        for rec_n, rec_title in expected_recovered.get(vc, {}).items():
            assert titles[rec_n] == rec_title

        for a in vol["articles"]:
            assert a["enriched"] is True
            assert len(a["paras"]) == len(a["paras_py"])
            for p, py in zip(a["paras"], a["paras_py"]):
                han_cnt = sum(1 for ch in p if is_han(ch))
                py_cnt = len(py.split(" ")) if py else 0
                assert py_cnt == han_cnt, f"Pinyin mismatch in {vc} #{a['n']}"
            for it in a["illustrations"]:
                assert (ROOT / "web" / it["src"]).exists(), f"Missing illus {it['src']}"
                assert it["caption"].strip(), f"Empty caption in {vc} #{a['n']}"

        scans = list((ROOT / "web" / "scans" / vc).glob("p*.jpg"))
        assert len(scans) >= int(vol["total_pages"]) - 5, f"Too few scans for {vc}: {len(scans)}"


def test_epub_archives_valid():
    enriched_vols = _enriched_vol_map()
    name_to_count = {_short_vol_name(vc, m["vol_name"]): int(m["article_count"]) for vc, m in enriched_vols.items()}
    epub_dir = ROOT / "dist" / "epub"
    epubs = sorted(epub_dir.glob("*.epub"))
    assert len(epubs) >= len(enriched_vols) * 3, f"Expected >= {len(enriched_vols) * 3} EPUBs, got {len(epubs)}"
    for ep in epubs:
        matched = [cnt for short_name, cnt in name_to_count.items() if f"_{short_name}_" in ep.name]
        assert len(matched) == 1, f"Could not uniquely match volume for {ep.name}"
        expected_ch = matched[0]
        with zipfile.ZipFile(ep, "r") as zf:
            infos = zf.infolist()
            assert infos[0].filename == "mimetype"
            assert infos[0].compress_type == zipfile.ZIP_STORED
            assert zf.read("mimetype") == b"application/epub+zip"
            names = set(zf.namelist())
            for req in ["META-INF/container.xml", "OEBPS/content.opf", "OEBPS/nav.xhtml", "OEBPS/toc.ncx"]:
                assert req in names
                ET.fromstring(zf.read(req))
            ch_files = [n for n in names if n.startswith("OEBPS/ch") and n.endswith(".xhtml")]
            assert len(ch_files) == expected_ch, f"{ep.name}: expected {expected_ch} chapters, got {len(ch_files)}"
            for chk in ["OEBPS/ch001.xhtml", f"OEBPS/ch{expected_ch:03d}.xhtml"]:
                ET.fromstring(zf.read(chk))


def test_pdf_exports_valid():
    import unicodedata

    enriched_vols = _enriched_vol_map()
    name_to_count = {_short_vol_name(vc, m["vol_name"]): int(m["article_count"]) for vc, m in enriched_vols.items()}
    pdf_dir = ROOT / "dist" / "pdf"
    pdfs = sorted(pdf_dir.glob("*.pdf"))
    assert len(pdfs) >= len(enriched_vols) * 3, f"Expected >= {len(enriched_vols) * 3} PDFs, got {len(pdfs)}"
    for pdf in pdfs:
        matched = [cnt for short_name, cnt in name_to_count.items() if f"_{short_name}_" in pdf.name]
        assert len(matched) == 1, f"Could not uniquely match volume for {pdf.name}"
        min_bm = matched[0] + 2
        reader = PdfReader(str(pdf))
        assert len(reader.pages) >= 150, f"Unexpectedly few pages in {pdf.name}: {len(reader.pages)}"

        def count_items(ol):
            cnt = 0
            for x in ol:
                if isinstance(x, list):
                    cnt += count_items(x)
                else:
                    cnt += 1
            return cnt

        assert count_items(reader.outline) >= min_bm, f"Missing chapter bookmarks in {pdf.name}: {count_items(reader.outline)}"
        sample_text = unicodedata.normalize(
            "NFKC",
            "\n".join((reader.pages[i].extract_text() or "") for i in range(min(15, len(reader.pages)))),
        )
        assert "十万个为什么" in sample_text


def test_public_web_export_and_scan_fallback(tmp_path: Path):
    """Public Web bundle must exclude scans/ and mark public_web=True & has_scans=False."""
    import export_public_web

    out_dir = tmp_path / "public-web"
    info = export_public_web.export_public_web(ROOT / "web", out_dir)
    assert info["volumes"] == 14
    assert info["enriched_articles"] == 1919
    assert not (out_dir / "scans").exists()
    assert (out_dir / ".nojekyll").exists()
    assert (out_dir / "index.html").exists()

    m_raw = (out_dir / "data" / "manifest.js").read_text(encoding="utf-8")
    m = json.loads(m_raw.split("=", 1)[1].strip().rstrip(";"))
    assert m.get("public_web") is True
    assert all(v.get("has_scans") is False for v in m["volumes"])

    sample_vol_raw = (out_dir / "data" / "vols" / "动物_1.js").read_text(encoding="utf-8")
    sample_vol = json.loads(sample_vol_raw.split("=", 2)[2].strip().rstrip(";"))
    assert sample_vol.get("has_scans") is False

    # Local offline web/ must remain untouched (still has_scans=True)
    local_m_raw = (ROOT / "web" / "data" / "manifest.js").read_text(encoding="utf-8")
    local_m = json.loads(local_m_raw.split("=", 1)[1].strip().rstrip(";"))
    assert not local_m.get("public_web")
    assert all(v.get("has_scans") is True for v in local_m["volumes"])

    reader_js = (out_dir / "assets" / "reader.js").read_text(encoding="utf-8")
    assert "scansAvailable" in reader_js and "img.onerror" in reader_js

