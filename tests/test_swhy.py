"""End-to-end and unit verification tests for 1980 《十万个为什么》 modernization project."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_dataset  # noqa: E402
import export_public_web  # noqa: E402
import ingest_colab  # noqa: E402
import pipeline  # noqa: E402
import prepare_base  # noqa: E402
import remap_enrichments  # noqa: E402
import validate_enrichment  # noqa: E402
from pinyin_util import is_han, paragraph_pinyin, ruby_html  # noqa: E402

EXPECTED_VOL_COUNTS = {
    "动物_1": 144,
    "动物_2": 145,
    "植物_1": 153,
    "植物_2": 153,
    "物理_1": 129,
    "物理_2": 133,
    "化学_1": 136,
    "化学_2": 121,
    "数学_1": 135,
    "天文_1": 137,
    "气象_1": 143,
    "地学_1": 125,
    "医学_1": 137,
    "医学_2": 128,
}


def parse_js_var(path: Path):
    text = path.read_text(encoding="utf-8")
    idx = text.find("=")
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
    assert ingest_colab.is_1980_orthography_false_positive("象", "像")[0] is True
    assert ingest_colab.is_1980_orthography_false_positive("象鸟类", "像鸟类")[0] is True
    assert ingest_colab.is_1980_orthography_false_positive("粘", "黏")[0] is True
    assert ingest_colab.is_1980_orthography_false_positive("那末", "那么")[0] is True
    assert ingest_colab.is_1980_orthography_false_positive("其它", "其他")[0] is True
    assert ingest_colab.is_1980_orthography_false_positive("作窝", "做窝")[0] is True
    # Regression: legitimate '象' word in same snippet must NOT mask '好象->好像'
    assert ingest_colab.is_1980_orthography_false_positive("大象好象很高", "大象好像很高")[0] is True
    # Regression: genuine OCR typo in the same snippet MUST NOT be dropped even if why mentions 象->像
    assert ingest_colab.is_1980_orthography_false_positive("附蹠臂", "附蹠骨")[0] is False
    assert (
        ingest_colab.is_1980_orthography_false_positive(
            "象鸟类的附蹠臂很长，这是很明显的。",
            "像鸟类的附蹠骨很长，这是很明显的。",
            "“象”改为“像”",
        )[0]
        is False
    )

    paras = ["第一段象鸟类一样。", "第二段附蹠臂很长。"]
    raw_fixes = [
        {"from": "象鸟类", "to": "像鸟类", "why": "改为像"},
        {"from": "一样。\n第二段", "to": "一样。", "why": "跨段幻觉"},
        {"from": "附蹠臂", "to": "附蹠骨", "why": "OCR错字"},
        {"from": "附蹠臂", "to": "重复目标", "why": "重复from"},
        {"from": "不存在的子串", "to": "修正", "why": "幻觉"},
    ]
    kept, dropped = ingest_colab.filter_text_fixes(raw_fixes, paras)
    assert [x["from"] for x in kept] == ["附蹠臂"]
    assert [d["drop_reason"] for d in dropped] == [
        "pure_1980_orthography",
        "not_found_in_base_paras",
        "duplicate_from",
        "not_found_in_base_paras",
    ]


def test_ingest_colab_matching_and_link_remapping():
    # Shifted article number: must choose exact #12 over 0.80-similar #13
    art = {"n": 13, "title": "为什么眼皮会跳？"}
    recs = [
        {"n": 12, "title": "为什么眼皮会跳？"},
        {"n": 13, "title": "为什么眼皮会浮肿？"},
    ]
    matched, matched_n = ingest_colab.match_colab_record(art, {r["n"]: r for r in recs}, recs)
    assert matched_n == 12 and matched is recs[0]

    # Newly recovered article must NOT falsely match unrelated title
    new_art = {"n": 132, "title": "“四不象”是一种什么动物？"}
    old_recs = [{"n": 3, "title": "娃娃鱼是一种什么动物？"}]
    assert ingest_colab.match_colab_record(new_art, {3: old_recs[0]}, old_recs) == (None, None)

    # Deterministic new_to_old mapping rejects newly recovered articles cleanly
    assert ingest_colab.match_colab_record(new_art, {3: old_recs[0]}, old_recs, new_to_old={1: 1}) == (None, None)

    # remap_link_target must pick exact match #14 over 0.80 direct #13, and return None on mismatch
    cat = [
        {"vol_code": "医学_2", "vol_name": "医学（下）", "subject": "医学", "n": 13, "page": 20, "title": "为什么眼皮会跳？"},
        {"vol_code": "医学_2", "vol_name": "医学（下）", "subject": "医学", "n": 14, "page": 22, "title": "为什么眼皮会浮肿？"},
    ]
    by_key, by_vol_norm = ingest_colab.build_catalog_resolver(cat)
    resolved = ingest_colab.remap_link_target("医学_2", 13, "为什么眼皮会浮肿？", by_key, by_vol_norm)
    assert resolved is not None and resolved["n"] == 14
    assert ingest_colab.remap_link_target("医学_2", 13, "完全不相关的标题", by_key, by_vol_norm) is None


def test_ingest_colab_suspicious_title_detection():
    clean_titles = [
        "为什么打蛇要打“七寸”？",
        "昆虫有没有“鼻子”和“耳朵”？",
        "X射线为什么能透过人体？",
        "为什么在虚数里要采用i作单位？",
        "怎样计算1+2+3+……+100？",
        "一条永远等于a的π/2倍的曲线，会变成线段a吗？",
        "为什么会出现A·B≠B·A？",
    ]
    for title in clean_titles:
        assert not ingest_colab.SUSPICIOUS_TITLE_RE.search(title), f"False positive on {title}"
        assert not ingest_colab.has_unbalanced_quotes(title), f"False quote alarm on {title}"

    bad_titles = [
        "光什么说鱼类是两栖类的祖先？",
        "|吨木头和｜吨铁，哪一个重？",
        "为什么打蛇要打“七寸？",
        "老蕺为什么经常要v啮硬的东西？",
        "为什么会出现ABキBA？",
    ]
    for title in bad_titles:
        flagged = bool(ingest_colab.SUSPICIOUS_TITLE_RE.search(title) or ingest_colab.has_unbalanced_quotes(title))
        assert flagged, f"Missed real OCR error in {title}"


def test_all_14_enrichments_completeness_and_integrity():
    catalog_map = remap_enrichments.load_canonical_catalog(ROOT, include_enrichment_titles=True)
    assert len(catalog_map) == 1919

    enr_files = sorted((ROOT / "enrichments").glob("*.json"))
    assert {p.stem for p in enr_files} == set(EXPECTED_VOL_COUNTS.keys())

    total_articles = 0
    total_links = 0
    for vc, expected_count in EXPECTED_VOL_COUNTS.items():
        errs = validate_enrichment.validate_enrichment_file(
            vc,
            enrichments_dir=ROOT / "enrichments",
            base_dir=ROOT / "work" / "base",
            catalog_map=catalog_map,
            require_target_title=True,
        )
        assert not errs, f"Validation errors for {vc}: {errs[:10]}"
        enr = json.loads((ROOT / "enrichments" / f"{vc}.json").read_text(encoding="utf-8"))
        assert enr["count"] == expected_count
        total_articles += len(enr["articles"])
        total_links += sum(len(a["cross_links"]) for a in enr["articles"])

    assert total_articles == 1919
    assert total_links == 7878

    # Verify bidirectional cross-volume links between 动物_1 and 动物_2
    enr1 = json.loads((ROOT / "enrichments" / "动物_1.json").read_text(encoding="utf-8"))
    enr2 = json.loads((ROOT / "enrichments" / "动物_2.json").read_text(encoding="utf-8"))
    v1_to_v2 = sum(1 for a in enr1["articles"] for lk in a["cross_links"] if lk["target_vol"] == "动物_2")
    v2_to_v1 = sum(1 for a in enr2["articles"] for lk in a["cross_links"] if lk["target_vol"] == "动物_1")
    assert v1_to_v2 >= 50
    assert v2_to_v1 >= 50


def test_override_engine_contracts_and_crop_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(prepare_base, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_base, "UPSTREAM_ILLUS", tmp_path / "upstream_illus")
    monkeypatch.setattr(prepare_base, "PDF_DIR", tmp_path / "pdfs")
    monkeypatch.setattr(prepare_base, "WORK_BASE", tmp_path / "work" / "base")
    monkeypatch.setattr(prepare_base, "ILLUS_OUT_DIR", tmp_path / "web" / "assets" / "illus")

    src_img = tmp_path / "page.png"
    Image.new("RGB", (200, 200), (240, 240, 240)).save(src_img)

    upstream_vol = {
        "articles": [
            {"n": 1, "title": "旧标题", "page": 1, "end": 2, "author": "旧作者", "paras": ["第一段", "第二段"]},
        ]
    }
    override = {
        "toc": [[1, 1, "新标题"]],
        "old_to_new": {"1": 1},
        "scan_overrides": {
            "1": {"author": "", "page": 3, "end_page": 4},
        },
        "recovered_illus": [
            {
                "n": 1,
                "page": 3,
                "src_img": "page.png",
                "box": [0.1, 0.1, 0.5, 0.5],
                "fname": "p003_recovered_0.jpg",
                "caption": "测试图",
            }
        ],
    }
    articles, _ = prepare_base.build_volume_from_override("测试_1", upstream_vol, {}, override, pdf_offset=14)
    assert len(articles) == 1
    assert articles[0]["author"] == ""
    assert articles[0]["page"] == 3
    assert articles[0]["end_page"] == 4
    dest_img = tmp_path / "web" / "assets" / "illus" / "测试_1" / "p003_recovered_0.jpg"
    assert dest_img.exists()
    assert Image.open(dest_img).size == (80, 80)

    # Box update must invalidate stale crop and regenerate new dimensions
    override["recovered_illus"][0]["box"] = [0.0, 0.0, 0.75, 0.5]
    prepare_base.build_volume_from_override("测试_1", upstream_vol, {}, override, pdf_offset=14)
    assert Image.open(dest_img).size == (150, 100)

    # Missing source when cropping is required must fail loudly
    override["recovered_illus"][0].pop("src_img")
    override["recovered_illus"][0]["fname"] = "p003_recovered_missing.jpg"
    with pytest.raises(FileNotFoundError):
        prepare_base.build_volume_from_override("测试_1", upstream_vol, {}, override, pdf_offset=14)


def test_batch_guards_merge_validation_and_whitespace_title(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    work_dir = tmp_path / "work"
    base_dir = work_dir / "base"
    base_dir.mkdir(parents=True)
    (base_dir / "测试_1.json").write_text(
        json.dumps(
            {
                "vol_code": "测试_1",
                "vol_name": "测试",
                "subject": "测试",
                "pdf_file": "x.pdf",
                "pdf_offset": 0,
                "total_pages": 2,
                "articles": [
                    {"n": 1, "title": "原标题一", "page": 1, "end_page": 1, "author": "", "paras": ["段1"]},
                    {"n": 2, "title": "原标题二", "page": 2, "end_page": 2, "author": "", "paras": ["段2"]},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (base_dir / "all_catalog.json").write_text(
        json.dumps(
            [
                {"vol_code": "测试_1", "vol_name": "测试", "subject": "测试", "n": 1, "page": 1, "title": "原标题一"},
                {"vol_code": "测试_1", "vol_name": "测试", "subject": "测试", "n": 2, "page": 2, "title": "原标题二"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    assert pipeline.cmd_prepare_vol_batches("测试_1", 0) == 1
    assert pipeline.cmd_prepare_vol_batches("测试_1", 1) == 0
    assert len(list((work_dir / "batches_测试_1").glob("batch_*.json"))) == 2
    assert pipeline.cmd_prepare_vol_batches("测试_1", 2) == 0
    assert [p.name for p in sorted((work_dir / "batches_测试_1").glob("batch_*.json"))] == ["batch_01.json"]

    monkeypatch.setattr(ingest_colab, "ROOT", tmp_path)
    monkeypatch.setattr(ingest_colab, "BASE_DIR", base_dir)
    with pytest.raises(ValueError, match="batch_size"):
        ingest_colab.export_volume_packages("测试_1", 0, tmp_path, {}, {}, {})

    # Duplicate / incomplete batch merge must fail loudly
    enr_batch_dir = work_dir / "enriched_测试_1"
    enr_batch_dir.mkdir(parents=True)
    (enr_batch_dir / "batch_01.json").write_text(json.dumps([{"n": 1}]), encoding="utf-8")
    (enr_batch_dir / "batch_02.json").write_text(json.dumps([{"n": 1}]), encoding="utf-8")

    monkeypatch.setattr(build_dataset, "ROOT", tmp_path)
    monkeypatch.setattr(build_dataset, "BASE_DIR", base_dir)
    monkeypatch.setattr(build_dataset, "ENRICHMENTS_DIR", tmp_path / "enrichments")
    with pytest.raises(ValueError, match="duplicate"):
        build_dataset.merge_batches_to_enrichment("测试_1")

    (enr_batch_dir / "batch_02.json").unlink()
    with pytest.raises(ValueError, match="missing"):
        build_dataset.merge_batches_to_enrichment("测试_1")

    # Whitespace-only title override in enrichments must not blank article title
    monkeypatch.setattr(build_dataset, "VOL_ORDER", ["测试_1"])
    monkeypatch.setattr(build_dataset, "BUILT_DIR", work_dir / "built")
    monkeypatch.setattr(build_dataset, "WEB_DATA_DIR", tmp_path / "web" / "data")
    monkeypatch.setattr(build_dataset, "WEB_VOLS_DIR", tmp_path / "web" / "data" / "vols")
    monkeypatch.setattr(build_dataset, "UPSTREAM_ILLUS_DIR", tmp_path / "no_illus")
    monkeypatch.setattr(build_dataset, "WEB_ILLUS_DIR", tmp_path / "web" / "assets" / "illus")
    (tmp_path / "enrichments").mkdir(exist_ok=True)
    minimal_enr = {
        "vol_code": "测试_1",
        "count": 1,
        "articles": [
            {
                "n": 1,
                "title": "   ",
                "guide": {"summary": "一二三四五六七八九十一二三四五六", "concepts": ["甲", "乙"], "reading_level": "低龄友好"},
                "cross_links": [],
                "modern_science": {"status": "confirmed", "headline": "标题测试", "update_text": "一" * 65, "milestone": "测试"},
                "kids_edition": {"intro": "一二三四五六七八九十", "paras": ["甲" * 45, "乙" * 45], "fun_question": "为什么呢？"},
            }
        ],
    }
    (tmp_path / "enrichments" / "测试_1.json").write_text(json.dumps(minimal_enr, ensure_ascii=False), encoding="utf-8")
    build_dataset.build_all()
    built = json.loads((work_dir / "built" / "测试_1.json").read_text(encoding="utf-8"))
    assert built["articles"][0]["title"] == "原标题一"


def test_validate_enrichment_detects_cross_para_and_missing_move():
    cat_map = {
        ("测试_1", 1): {"vol_code": "测试_1", "n": 1, "title": "篇一"},
        ("测试_1", 2): {"vol_code": "测试_1", "n": 2, "title": "篇二"},
        ("测试_2", 1): {"vol_code": "测试_2", "n": 1, "title": "外一"},
        ("测试_2", 2): {"vol_code": "测试_2", "n": 2, "title": "外二"},
    }
    src = {"n": 1, "paras": ["第一段。", "第二段。"], "illustrations": []}
    art = {
        "n": 1,
        "guide": {"summary": "一二三四五六七八九十一二三四五六", "concepts": ["甲", "乙"], "reading_level": "低龄友好"},
        "cross_links": [
            {"target_vol": "测试_2", "target_n": 1, "target_title": "外一", "bridge_topic": "甲", "reason": "一"},
            {"target_vol": "测试_2", "target_n": 2, "target_title": "外二", "bridge_topic": "乙", "reason": "二"},
            {"target_vol": "测试_1", "target_n": 2, "target_title": "篇二", "bridge_topic": "丙", "reason": "三"},
        ],
        "modern_science": {"status": "confirmed", "headline": "标题测试", "update_text": "一" * 65, "milestone": "测试"},
        "kids_edition": {"intro": "一二三四五六七八九十", "paras": ["甲" * 45, "乙" * 45], "fun_question": "为什么呢？"},
        "text_fixes": [{"from": "第一段。\n第二段。", "to": "x", "why": "跨段"}],
    }
    errs = validate_enrichment.validate_article_entry("测试_1", art, src, cat_map, "测试_1 #1", require_target_title=True)
    assert any("not found in any paragraph" in e for e in errs)

    # Deletion claiming move to #2 that isn't present in #2 must fail
    base_by_n = {
        1: {"n": 1, "paras": ["属于本篇。", "应当移到第2篇的长段落文本在这里。"]},
        2: {"n": 2, "paras": ["第2篇只有无关正文。"]},
    }
    arts = [
        {"n": 1, "text_fixes": [{"from": "应当移到第2篇的长段落文本在这里。", "to": "", "why": "该段实为第2篇首段"}]},
        {"n": 2, "text_fixes": []},
    ]
    move_errs = validate_enrichment.validate_moved_deletions("测试_1", arts, base_by_n)
    assert len(move_errs) == 1 and "missing there" in move_errs[0]


def test_remap_enrichments_roundtrip(tmp_path: Path):
    enr_dir = tmp_path / "enrichments"
    enr_dir.mkdir()
    (enr_dir / "卷A.json").write_text(
        json.dumps(
            {
                "vol_code": "卷A",
                "count": 1,
                "articles": [
                    {
                        "n": 10,
                        "cross_links": [
                            {"target_vol": "卷B", "target_n": 5, "target_title": "旧五", "bridge_topic": "桥", "reason": "因"}
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (enr_dir / "卷B.json").write_text(
        json.dumps(
            {"vol_code": "卷B", "count": 1, "articles": [{"n": 5, "cross_links": []}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    new_cat = {
        ("卷A", 10): {"vol_code": "卷A", "n": 10, "title": "A十"},
        ("卷B", 6): {"vol_code": "卷B", "n": 6, "title": "旧五"},
    }
    st = remap_enrichments.remap_volume_enrichments("卷B", {5: 6}, enrichments_dir=enr_dir, catalog_map=new_cat)
    assert st == {"articles_remapped": 1, "links_remapped": 1, "files_updated": 2}
    a_out = json.loads((enr_dir / "卷A.json").read_text(encoding="utf-8"))
    b_out = json.loads((enr_dir / "卷B.json").read_text(encoding="utf-8"))
    assert a_out["articles"][0]["cross_links"][0]["target_n"] == 6
    assert b_out["articles"][0]["n"] == 6


def test_built_web_bundles_and_assets():
    manifest_path = ROOT / "web" / "data" / "manifest.js"
    if not manifest_path.exists():
        pytest.skip("web/data/manifest.js not built yet; run pipeline.py build first")

    manifest = parse_js_var(manifest_path)
    assert manifest["stats"]["volumes"] == 14
    assert int(manifest["stats"]["total_articles"]) == 1919
    assert int(manifest["stats"]["enriched_articles"]) == 1919
    assert int(manifest["stats"]["total_pages"]) == 3634
    assert sum(int(v["article_count"]) for v in manifest["volumes"]) == 1919

    catalog = parse_js_var(ROOT / "web" / "data" / "catalog.js")
    assert len(catalog) == 14
    for v in manifest["volumes"]:
        vc = v["vol_code"]
        assert int(v["article_count"]) == EXPECTED_VOL_COUNTS[vc]
        assert len(catalog[vc]["toc"]) == EXPECTED_VOL_COUNTS[vc]
        assert (ROOT / "web" / v["cover"]).exists(), f"Missing cover {v['cover']}"
        assert (ROOT / "web" / "data" / "vols" / f"{vc}.js").exists()

    search = parse_js_var(ROOT / "web" / "data" / "search_index.js")
    assert len(search) == 1919

    # Verify recovered articles and restored #62 opening paragraphs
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

    recovered_illus_count = 0
    for v in manifest["volumes"]:
        vc = v["vol_code"]
        vol = json.loads((ROOT / "work" / "built" / f"{vc}.json").read_text(encoding="utf-8"))
        assert len(vol["articles"]) == EXPECTED_VOL_COUNTS[vc]
        assert vol["enriched"] is True
        titles = {a["n"]: a["title"] for a in vol["articles"]}
        for rec_n, rec_title in expected_recovered.get(vc, {}).items():
            assert titles[rec_n] == rec_title

        if vc == "动物_1":
            art62 = next(a for a in vol["articles"] if a["n"] == 62)
            assert len(art62["paras"]) == 8
            assert art62["paras"][0] == "蝽象（俗称“放屁虫”或“臭大姐”）是一类比较常见的半翅目昆虫。"
            assert art62["paras"][2] == "蝽象为什么特别臭呢？"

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
                if "recovered" in it["src"]:
                    recovered_illus_count += 1

        scans_dir = ROOT / "web" / "scans" / vc
        actual_scans = list(scans_dir.glob("p*.jpg")) if scans_dir.exists() else []
        assert vol["has_scans"] is (len(actual_scans) > 0)
        if vol["has_scans"]:
            assert len(actual_scans) >= int(vol["total_pages"]) - 5, f"Too few scans for {vc}: {len(actual_scans)}"

    assert recovered_illus_count == 82


def test_epub_archives_valid():
    epub_dir = ROOT / "dist" / "epub"
    epubs = sorted(epub_dir.glob("*.epub")) if epub_dir.exists() else []
    if not epubs:
        pytest.skip("dist/epub not exported yet")

    name_to_count = {
        vc.replace("_1", "上").replace("_2", "下") if vc.startswith(("动物_", "植物_", "物理_", "化学_", "医学_")) else vc.replace("_1", ""): cnt
        for vc, cnt in EXPECTED_VOL_COUNTS.items()
    }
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

    pdf_dir = ROOT / "dist" / "pdf"
    pdfs = sorted(pdf_dir.glob("*.pdf")) if pdf_dir.exists() else []
    if not pdfs:
        pytest.skip("dist/pdf not exported yet")

    name_to_count = {
        vc.replace("_1", "上").replace("_2", "下") if vc.startswith(("动物_", "植物_", "物理_", "化学_", "医学_")) else vc.replace("_1", ""): cnt
        for vc, cnt in EXPECTED_VOL_COUNTS.items()
    }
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


def test_public_web_export_and_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Public Web bundle must exclude scans/source/dist/work, mark public_web=True, and guard dangerous --out paths."""
    # Path guard regressions must reject unsafe targets before deleting anything
    for unsafe in [
        ROOT / "web",
        ROOT,
        ROOT.parent,
        ROOT / "scripts",
        ROOT / "web" / "assets",
        ROOT / "dist",
        ROOT / "dist" / "epub",
        ROOT / "dist" / "pdf",
    ]:
        with pytest.raises(ValueError, match="Refusing to export"):
            export_public_web.export_public_web(ROOT / "web", unsafe)
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(tmp_path / "other_web", ROOT / "web")

    web_src = ROOT / "web"
    manifest_src = web_src / "data" / "manifest.js"
    if not manifest_src.exists():
        # Build minimal synthetic web fixture so test works on clean clone too
        web_src = tmp_path / "web_src"
        (web_src / "assets").mkdir(parents=True)
        (web_src / "data" / "vols").mkdir(parents=True)
        (web_src / "scans" / "动物_1").mkdir(parents=True)
        (web_src / "scans" / "动物_1" / "p001.jpg").write_bytes(b"fake")
        (web_src / "index.html").write_text("<html></html>", encoding="utf-8")
        (web_src / "assets" / "reader.js").write_text("function scansAvailable(){}", encoding="utf-8")
        (web_src / "data" / "manifest.js").write_text(
            'window.SWHY_MANIFEST={"stats":{"enriched_articles":1919},"volumes":[{"vol_code":"动物_1","has_scans":true}]};\n',
            encoding="utf-8",
        )
        (web_src / "data" / "vols" / "动物_1.js").write_text(
            'window.SWHY_VOL=window.SWHY_VOL||{};window.SWHY_VOL["动物_1"]={"vol_code":"动物_1","has_scans":true};\n',
            encoding="utf-8",
        )
        expected_vols = 1
    else:
        expected_vols = 14

    # Existing unmarked directories, regular files, symlinks, and bogus markers must be refused untouched
    empty_dir = tmp_path / "existing_empty"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, empty_dir)
    assert empty_dir.exists()

    desktop_dir = tmp_path / "Desktop"
    desktop_dir.mkdir()
    keep_file = desktop_dir / "important.txt"
    keep_file.write_text("keep-me", encoding="utf-8")
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, desktop_dir)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, Path("~/Desktop"))
    assert keep_file.read_text(encoding="utf-8") == "keep-me"

    regular_file = tmp_path / "not_a_dir.txt"
    regular_file.write_text("keep-file", encoding="utf-8")
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, regular_file)
    assert regular_file.read_text(encoding="utf-8") == "keep-file"

    fake_marked = tmp_path / "fake_marked"
    fake_marked.mkdir()
    (fake_marked / export_public_web.MARKER_FILE).write_text("wrong-marker", encoding="utf-8")
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, fake_marked)

    symlink_marker_dir = tmp_path / "symlink_marker"
    symlink_marker_dir.mkdir()
    real_marker = tmp_path / "real_marker.txt"
    real_marker.write_text(export_public_web.MARKER_CONTENT, encoding="utf-8")
    (symlink_marker_dir / export_public_web.MARKER_FILE).symlink_to(real_marker)
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, symlink_marker_dir)

    before_local_m = (web_src / "data" / "manifest.js").read_text(encoding="utf-8")
    out_dir = tmp_path / "public-web"
    info = export_public_web.export_public_web(web_src, out_dir)
    assert info["volumes"] == expected_vols
    assert info["enriched_articles"] == 1919
    for forbidden in ["scans", "source", "dist", "work"]:
        assert not (out_dir / forbidden).exists()
    assert (out_dir / ".nojekyll").exists()
    assert (out_dir / export_public_web.MARKER_FILE).is_file()
    assert (out_dir / "index.html").exists()

    # Symlink pointing even to a validly marked directory must be refused
    out_symlink = tmp_path / "public-web-link"
    out_symlink.symlink_to(out_dir)
    with pytest.raises(ValueError, match="Refusing to export"):
        export_public_web.export_public_web(web_src, out_symlink)
    assert (out_dir / "index.html").exists()

    # Re-exporting over an existing marked directory is allowed and cleans stale files
    stale = out_dir / "stale_old_file.txt"
    stale.write_text("stale", encoding="utf-8")
    info2 = export_public_web.export_public_web(web_src, out_dir)
    assert info2["volumes"] == expected_vols
    assert not stale.exists()
    assert (out_dir / export_public_web.MARKER_FILE).is_file()

    # CLI must return non-zero and refuse --out dist cleanly
    monkeypatch.setattr(sys, "argv", ["export_public_web.py", "--src", str(web_src), "--out", str(ROOT / "dist")])
    assert export_public_web.main() == 1

    m_raw = (out_dir / "data" / "manifest.js").read_text(encoding="utf-8")
    assert "/Users/" not in m_raw
    m = json.loads(m_raw.split("=", 1)[1].strip().rstrip(";"))
    assert m.get("public_web") is True
    assert all(v.get("has_scans") is False for v in m["volumes"])

    sample_vol_raw = (out_dir / "data" / "vols" / "动物_1.js").read_text(encoding="utf-8")
    assert "/Users/" not in sample_vol_raw
    sample_vol = json.loads(sample_vol_raw.split("=", 2)[2].strip().rstrip(";"))
    assert sample_vol.get("has_scans") is False

    # Source web directory must remain completely untouched
    assert (web_src / "data" / "manifest.js").read_text(encoding="utf-8") == before_local_m
