#!/usr/bin/env python3
"""Ingest Google Colab GPU outputs (embeddings, VLM OCR/caption/TOC audit, draft enrichments),
produce a 13-volume TOC & OCR health audit report, filter 1980-orthography false positives
(e.g. '象' -> '像'), and export aligned 18-article standard batches + Colab reference packages."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "work" / "base"
COLAB_DIR = ROOT / "work" / "colab_outputs"
OVERRIDES_DIR = ROOT / "overrides"

sys.path.insert(0, str(ROOT / "scripts"))
from prepare_base import map_old_to_new_animal2  # noqa: E402

VOL_ORDER_REMAINING = [
    "动物_2",
    "植物_1",
    "植物_2",
    "物理_1",
    "物理_2",
    "化学_1",
    "化学_2",
    "数学_1",
    "天文_1",
    "气象_1",
    "地学_1",
    "医学_1",
    "医学_2",
]

# Valid 1980s print orthography pairs that 7B VLMs frequently over-correct
ORTHOGRAPHY_1980_PAIRS = [
    ("象", "像"),
    ("粘", "黏"),
    ("那末", "那么"),
    ("其它", "其他"),
    ("迭", "叠"),
    ("作窝", "做窝"),
]

SUSPICIOUS_TITLE_RE = re.compile(
    r"[□■◆●▲△|｜⋯`~キ]|^光什么|(?:[\u4e00-\u9fff][vIO]|[vIO][\u4e00-\u9fff])"
)

QUOTE_NORMALIZE_MAP = {
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
    "'": "'",
    '"': '"',
}

SINGLE_CHAR_ORTHOGRAPHY = {
    ("象", "像"),
    ("粘", "黏"),
    ("迭", "叠"),
}

CONTEXT_CHAR_ORTHOGRAPHY = {
    ("末", "么"): ("那末", "那么", -1),
    ("它", "他"): ("其它", "其他", -1),
    ("作", "做"): ("作窝", "做窝", 0),
}


def has_unbalanced_quotes(text: str) -> bool:
    """Return True if curly double quotes in text are unpaired or misordered."""
    depth = 0
    for ch in text or "":
        if ch == "“":
            depth += 1
        elif ch == "”":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def normalize_title(s: str) -> str:
    return re.sub(r"[\s，。！？；：、“”‘’\"'（）()《》〈〉—…⋯·．\-\?\!\.,]", "", s or "")


def _is_quote_pair(a: str, b: str) -> bool:
    return a in QUOTE_NORMALIZE_MAP and b in QUOTE_NORMALIZE_MAP and QUOTE_NORMALIZE_MAP[a] == QUOTE_NORMALIZE_MAP[b]


def is_1980_orthography_false_positive(frm: str, to: str, why: str = "") -> tuple[bool, str]:
    """Return (True, reason) if a VLM text_fix only rewrites valid 1980 print usage (e.g. '象'->'像')."""
    if not frm or not to or frm == to:
        return True, "empty_or_noop"

    # Single-character dangerous global replacements (would corrupt 大象/气象/现象/粘膜 etc.)
    if (frm, to) in SINGLE_CHAR_ORTHOGRAPHY:
        return True, f"single_char_1980_{frm}_to_{to}"

    # Inspect exact character-level diff hunks so genuine typos in the same span are never dropped
    # and legitimate words like 大象/气象 alongside 好象->好像 never mask the false positive.
    sm = SequenceMatcher(None, frm, to, autojunk=False)
    had_orthography = False
    had_quote_only = False

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        seg_old = frm[i1:i2]
        seg_new = to[j1:j2]

        # Exact phrase-level orthography hunk
        if (seg_old, seg_new) in ORTHOGRAPHY_1980_PAIRS:
            had_orthography = True
            continue

        if tag != "replace" or len(seg_old) != len(seg_new):
            return False, ""

        for off, (ch_old, ch_new) in enumerate(zip(seg_old, seg_new)):
            if ch_old == ch_new:
                continue
            if (ch_old, ch_new) in SINGLE_CHAR_ORTHOGRAPHY:
                had_orthography = True
                continue
            ctx = CONTEXT_CHAR_ORTHOGRAPHY.get((ch_old, ch_new))
            if ctx is not None:
                exp_old, exp_new, rel = ctx
                pos_old = i1 + off + rel
                pos_new = j1 + off + rel
                if (
                    pos_old >= 0
                    and pos_new >= 0
                    and frm[pos_old : pos_old + len(exp_old)] == exp_old
                    and to[pos_new : pos_new + len(exp_new)] == exp_new
                ):
                    had_orthography = True
                    continue
            if _is_quote_pair(ch_old, ch_new):
                had_quote_only = True
                continue
            return False, ""

    if not had_orthography:
        return False, ""
    if had_quote_only and "象" in frm and "像" in to:
        return True, "xiang_to_xiang_quote_only"
    return True, "pure_1980_orthography"


def filter_text_fixes(
    raw_fixes: list[dict[str, Any]],
    paras: list[str],
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Filter out 1980-orthography false positives, cross-paragraph mismatches, and duplicate 'from' strings."""
    kept: list[dict[str, str]] = []
    dropped: list[dict[str, Any]] = []
    seen_from: set[str] = set()

    for fx in raw_fixes or []:
        if not isinstance(fx, dict):
            continue
        frm = str(fx.get("from", ""))
        to = str(fx.get("to", ""))
        why = str(fx.get("why", ""))

        if not frm or frm == to:
            dropped.append({"from": frm, "to": to, "why": why, "drop_reason": "empty_or_noop"})
            continue

        is_fp, fp_reason = is_1980_orthography_false_positive(frm, to, why)
        if is_fp:
            dropped.append({"from": frm, "to": to, "why": why, "drop_reason": fp_reason})
            continue

        # Must match within an individual paragraph (build_dataset applies fixes per-paragraph)
        if not any(frm in p for p in paras):
            dropped.append({"from": frm, "to": to, "why": why, "drop_reason": "not_found_in_base_paras"})
            continue

        if frm in seen_from:
            dropped.append({"from": frm, "to": to, "why": why, "drop_reason": "duplicate_from"})
            continue
        seen_from.add(frm)
        kept.append({"from": frm, "to": to, "why": why})

    return kept, dropped


def detect_structural_anomalies(vol: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect merged titles, long page spans, page jumps, and suspicious title OCR in base vol."""
    anomalies: list[dict[str, Any]] = []
    arts = vol.get("articles", [])
    for idx, a in enumerate(arts):
        n = int(a["n"])
        title = a.get("title", "")
        pg = int(a.get("page", 0))
        end_pg = int(a.get("end_page", pg))
        span = end_pg - pg + 1

        # 1. Merged title heuristic (two '为什么' or unusually long title with embedded question words)
        if title.count("为什么") >= 2 or (len(title) >= 28 and ("？" in title[:-1] or "怎么" in title and "为什么" in title)):
            anomalies.append(
                {
                    "type": "possible_merged_article",
                    "n": n,
                    "page": pg,
                    "end_page": end_pg,
                    "title": title,
                    "detail": f"标题疑似合并两篇 (len={len(title)}, span={span}p)",
                }
            )
        elif span >= 6:
            anomalies.append(
                {
                    "type": "long_page_span",
                    "n": n,
                    "page": pg,
                    "end_page": end_pg,
                    "title": title,
                    "detail": f"单篇跨度 {span} 页 (p.{pg}-{end_pg})，疑似吞并下一篇",
                }
            )

        # 2. Suspicious title characters / unbalanced quotes
        if SUSPICIOUS_TITLE_RE.search(title) or has_unbalanced_quotes(title):
            anomalies.append(
                {
                    "type": "suspicious_title_ocr",
                    "n": n,
                    "page": pg,
                    "end_page": end_pg,
                    "title": title,
                    "detail": "标题含疑似 OCR 异常字符或成对引号缺失",
                }
            )

        # 3. Page gap to next article
        if idx + 1 < len(arts):
            nxt = arts[idx + 1]
            nxt_pg = int(nxt.get("page", 0))
            if nxt_pg - end_pg >= 2:
                anomalies.append(
                    {
                        "type": "page_gap",
                        "n": n,
                        "page": pg,
                        "end_page": end_pg,
                        "next_n": int(nxt["n"]),
                        "next_page": nxt_pg,
                        "title": title,
                        "detail": f"p.{end_pg} 到下篇 #{nxt['n']} p.{nxt_pg} 间存在 {nxt_pg - end_pg - 1} 页空隙，疑似漏篇",
                    }
                )

    return anomalies


def build_audit_report(colab_dir: Path) -> tuple[dict[str, Any], str]:
    ocr_dir = colab_dir / "ocr_cleaned"
    draft_dir = colab_dir / "draft_enriched"
    cand_path = colab_dir / "cross_link_candidates.json"

    report_vols: list[dict[str, Any]] = []
    md_lines: list[str] = [
        "# 1980年版《十万个为什么》全 13 册 Colab 产物 `toc_audit` 与 OCR 体检报告",
        "",
        f"- 跨学科语义向量文件 `cross_link_candidates.json`: {'已就绪' if cand_path.exists() else '缺失'}",
        f"- `ocr_cleaned/` 已拉回: {len(list(ocr_dir.glob('*.json'))) if ocr_dir.exists() else 0}/13 册",
        f"- `draft_enriched/` 已拉回: {len(list(draft_dir.glob('*.json'))) if draft_dir.exists() else 0}/13 册",
        "",
        "## 全 13 册总览表",
        "",
        "| 分册 | 底座篇数 | TOC识别篇数 | 篇数差 | TOC疑似差异 | 结构异常(合并/跳页/标题) | VLM标题纠错 | 正文纠错(保留/滤除象→像/失配) | 图注修复 | 初稿状态 |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---|",
    ]

    totals = {
        "base_articles": 0,
        "toc_extracted": 0,
        "toc_gaps": 0,
        "structural_anomalies": 0,
        "title_fixes": 0,
        "raw_text_fixes": 0,
        "kept_text_fixes": 0,
        "filtered_1980": 0,
        "non_matching_from": 0,
        "repaired_captions": 0,
        "draft_vols": 0,
    }

    for vc in VOL_ORDER_REMAINING:
        base_path = BASE_DIR / f"{vc}.json"
        if not base_path.exists():
            continue
        vol = json.loads(base_path.read_text(encoding="utf-8"))
        base_by_n = {int(a["n"]): a for a in vol["articles"]}
        base_cnt = len(vol["articles"])

        ocr_path = ocr_dir / f"{vc}.json"
        ocr_obj = json.loads(ocr_path.read_text(encoding="utf-8")) if ocr_path.exists() else None
        draft_path = draft_dir / f"{vc}.json"
        draft_obj = json.loads(draft_path.read_text(encoding="utf-8")) if draft_path.exists() else None

        toc_audit = (ocr_obj or {}).get("toc_audit", {})
        toc_ext = int(toc_audit.get("toc_entries_extracted", 0))
        toc_gaps = toc_audit.get("suspected_missing_or_title_ocr", [])
        swallowed_hints = (ocr_obj or {}).get("swallowed_hints", [])
        struct_anoms = detect_structural_anomalies(vol)

        title_fixes: list[dict[str, Any]] = []
        raw_tx_cnt = 0
        kept_tx_cnt = 0
        fp_1980_cnt = 0
        nomatch_cnt = 0
        dup_cnt = 0
        cap_cnt = 0

        new_to_old = load_vol_new_to_old(vc)
        ocr_articles = (ocr_obj or {}).get("articles", [])
        ocr_by_n_map = {int(r["n"]): r for r in ocr_articles}
        for art in vol["articles"]:
            n = int(art["n"])
            rec, _ = match_colab_record(art, ocr_by_n_map, ocr_articles, new_to_old=new_to_old)
            if not rec:
                continue
            paras = art.get("paras", [])
            if rec.get("title_fix"):
                title_fixes.append({"n": n, "base_title": art.get("title", ""), "vlm_title_fix": rec["title_fix"]})
            cap_cnt += len(rec.get("caption_fixes") or [])
            rfixes = rec.get("text_fixes") or []
            raw_tx_cnt += len(rfixes)
            kept, dropped = filter_text_fixes(rfixes, paras)
            kept_tx_cnt += len(kept)
            for d in dropped:
                reason = d["drop_reason"]
                if reason == "not_found_in_base_paras":
                    nomatch_cnt += 1
                elif reason == "duplicate_from":
                    dup_cnt += 1
                elif reason != "empty_or_noop":
                    fp_1980_cnt += 1

        draft_status = "—"
        if draft_obj:
            totals["draft_vols"] += 1
            draft_status = f"已就绪 ({draft_obj.get('validated_clean', 0)}/{draft_obj.get('count', 0)})"

        diff = toc_ext - base_cnt
        diff_str = f"{diff:+d}" if toc_ext else "N/A"
        md_lines.append(
            f"| `{vc}` {vol['vol_name']} | {base_cnt} | {toc_ext} | {diff_str} | {len(toc_gaps)} | "
            f"{len(struct_anoms)} | {len(title_fixes)} | {kept_tx_cnt} / {fp_1980_cnt} / {nomatch_cnt} | "
            f"{cap_cnt} | {draft_status} |"
        )

        totals["base_articles"] += base_cnt
        totals["toc_extracted"] += toc_ext
        totals["toc_gaps"] += len(toc_gaps)
        totals["structural_anomalies"] += len(struct_anoms)
        totals["title_fixes"] += len(title_fixes)
        totals["raw_text_fixes"] += raw_tx_cnt
        totals["kept_text_fixes"] += kept_tx_cnt
        totals["filtered_1980"] += fp_1980_cnt
        totals["non_matching_from"] += nomatch_cnt
        totals["repaired_captions"] += cap_cnt

        report_vols.append(
            {
                "vol_code": vc,
                "vol_name": vol["vol_name"],
                "base_articles": base_cnt,
                "toc_entries_extracted": toc_ext,
                "toc_vs_base_diff": diff,
                "suspected_missing_or_title_ocr": toc_gaps,
                "swallowed_hints": swallowed_hints,
                "structural_anomalies": struct_anoms,
                "title_fixes": title_fixes,
                "text_fixes_summary": {
                    "raw": raw_tx_cnt,
                    "kept": kept_tx_cnt,
                    "filtered_1980_orthography": fp_1980_cnt,
                    "non_matching_from": nomatch_cnt,
                },
                "repaired_captions": cap_cnt,
                "draft_ready": draft_obj is not None,
                "draft_validated_clean": draft_obj.get("validated_clean", 0) if draft_obj else 0,
            }
        )

    md_lines.extend(
        [
            "",
            "## 合计统计",
            f"- 13 册底座总篇数：**{totals['base_articles']}** 篇（TOC 提取合计 {totals['toc_extracted']} 篇，注：部分分册如化学下/天文/医学上/下因前页偏移或目录扫描页截断，TOC 提取数小于底座篇数，需逐卷核对 PDF 目录页）",
            f"- TOC 疑似缺漏/标题失配条目：**{totals['toc_gaps']}** 条；结构异常（疑似合并篇/长跨度/跳页/异常标题字符）：**{totals['structural_anomalies']}** 条；VLM 标题纠错建议：**{totals['title_fixes']}** 条",
            f"- 正文 `text_fixes` 清洗：原始 **{totals['raw_text_fixes']}** 条 → 保留有效修复 **{totals['kept_text_fixes']}** 条，自动过滤 1980 合法用字误改（象→像/粘→黏等）**{totals['filtered_1980']}** 条，剔除原文失配 **{totals['non_matching_from']}** 条",
            f"- 视觉插图图注修复：**{totals['repaired_captions']}** 条；已就绪初稿分册：**{totals['draft_vols']}/13** 册",
            "",
            "## 各分册重点核查清单（疑似漏篇、合并篇与标题 OCR 错字）",
            "",
        ]
    )

    for rv in report_vols:
        md_lines.append(f"### `{rv['vol_code']}` {rv['vol_name']}（底座 {rv['base_articles']} 篇 / TOC识别 {rv['toc_entries_extracted']} 篇）")
        if rv["suspected_missing_or_title_ocr"]:
            md_lines.append("- **TOC 差异 / 疑似漏篇或标题错字**：")
            for g in rv["suspected_missing_or_title_ocr"]:
                md_lines.append(
                    f"  - p.{g.get('page')}（PDF p.{g.get('pdf_page')}）《{g.get('title')}》（最佳匹配度 {g.get('best_match_ratio')}）"
                )
        if rv["structural_anomalies"]:
            md_lines.append("- **结构与标题异常扫描**：")
            for an in rv["structural_anomalies"]:
                md_lines.append(f"  - `[{an['type']}]` #{an['n']} (p.{an['page']}-{an['end_page']}) 《{an['title']}》：{an['detail']}")
        if rv["title_fixes"]:
            md_lines.append("- **VLM 建议标题修正**：")
            for tf in rv["title_fixes"]:
                md_lines.append(f"  - #{tf['n']} `{tf['base_title']}` → `{tf['vlm_title_fix']}`")
        if not rv["suspected_missing_or_title_ocr"] and not rv["structural_anomalies"] and not rv["title_fixes"]:
            md_lines.append("- 暂未检出明显漏篇或标题异常。")
        md_lines.append("")

    report_json = {"totals": totals, "volumes": report_vols}
    return report_json, "\n".join(md_lines)


def load_old_to_new_by_vol() -> dict[str, dict[int, int]]:
    """Load old_n -> new_n maps for all volumes that renumbered articles."""
    mapping: dict[str, dict[int, int]] = {
        "动物_1": {i: i for i in range(1, 145)},
        "动物_2": {i: map_old_to_new_animal2(i) for i in range(1, 142)},
    }
    if OVERRIDES_DIR.exists():
        for ov_path in sorted(OVERRIDES_DIR.glob("*.json")):
            ov = json.loads(ov_path.read_text(encoding="utf-8"))
            mapping[ov_path.stem] = {int(k): int(v) for k, v in ov.get("old_to_new", {}).items()}
    return mapping


def load_vol_new_to_old(vol_code: str) -> dict[int, int] | None:
    o2n = load_old_to_new_by_vol().get(vol_code)
    if not o2n:
        return None
    return {new_n: old_n for old_n, new_n in o2n.items()}


def match_colab_record(
    art: dict[str, Any],
    records_by_n: dict[int, dict[str, Any]],
    records_list: list[dict[str, Any]],
    new_to_old: dict[int, int] | None = None,
) -> tuple[dict[str, Any] | None, int | None]:
    """Match a base article to its Colab ocr_cleaned/draft record even if article numbers shifted."""
    if not records_list:
        return None, None
    n = int(art["n"])

    # When Colab ran on the pre-override base (counts/max-n match old_to_new), map deterministically.
    if new_to_old:
        max_old = max(new_to_old.values(), default=0)
        max_rec = max(records_by_n.keys(), default=0)
        if len(records_list) <= len(new_to_old) and max_rec <= max_old:
            old_n = new_to_old.get(n)
            if old_n is None:
                return None, None
            rec = records_by_n.get(old_n)
            return (rec, old_n) if rec is not None else (None, None)

    direct = records_by_n.get(n)
    if direct and not any((r.get("title") or "").strip() for r in records_list):
        return direct, n

    art_norms = []
    for key in ("title", "raw_title"):
        norm = normalize_title(art.get(key) or "")
        if norm and norm not in art_norms:
            art_norms.append(norm)
    if not art_norms:
        return (direct, n) if direct else (None, None)

    # Evaluate every record globally (never short-circuit on a mediocre same-n match)
    best_rec = None
    best_key: tuple[float, int, int] = (-1.0, 0, -10**9)
    for rec in records_list:
        dt = rec.get("title") or ""
        if not dt:
            continue
        dnorm = normalize_title(dt)
        score = max(SequenceMatcher(None, an, dnorm).ratio() for an in art_norms)
        rec_n = int(rec["n"])
        rank = (round(score, 6), 1 if rec_n == n else 0, -abs(rec_n - n))
        if rank > best_key:
            best_key = rank
            best_rec = rec

    if best_rec is not None and best_key[0] >= 0.85:
        return best_rec, int(best_rec["n"])
    return None, None


def build_catalog_resolver(all_catalog: list[dict[str, Any]]) -> tuple[dict[tuple[str, int], dict], dict[str, list[tuple[str, dict]]]]:
    by_key = {(c["vol_code"], int(c["n"])): c for c in all_catalog}
    by_vol_norm: dict[str, list[tuple[str, dict]]] = {}
    for c in all_catalog:
        by_vol_norm.setdefault(c["vol_code"], []).append((normalize_title(c["title"]), c))
    return by_key, by_vol_norm


def remap_link_target(
    tv: str,
    tn: int,
    expected_title: str | None,
    by_key: dict[tuple[str, int], dict],
    by_vol_norm: dict[str, list[tuple[str, dict]]],
    old_to_new_by_vol: dict[str, dict[int, int]] | None = None,
) -> dict[str, Any] | None:
    """Resolve (target_vol, target_n, optional title) against current all_catalog.json, handling renumbered vols."""
    direct = by_key.get((tv, tn))
    if not expected_title:
        return direct

    enorm = normalize_title(expected_title)
    if tv in by_vol_norm:
        best_c = None
        best_rank: tuple[float, int] = (-1.0, 0)
        for cnorm, cobj in by_vol_norm[tv]:
            r = SequenceMatcher(None, enorm, cnorm).ratio()
            raw_norm = normalize_title(cobj.get("raw_title") or "")
            if raw_norm:
                r = max(r, SequenceMatcher(None, enorm, raw_norm).ratio())
            is_direct = 1 if int(cobj["n"]) == tn else 0
            rank = (round(r, 6), is_direct)
            if rank > best_rank:
                best_rank = rank
                best_c = cobj
        if best_c is not None and best_rank[0] >= 0.85:
            return best_c

    # Fallback: deterministic old_to_new mapping when title suffered heavy upstream OCR truncation
    if old_to_new_by_vol and tv in old_to_new_by_vol and tn in old_to_new_by_vol[tv]:
        mapped = by_key.get((tv, old_to_new_by_vol[tv][tn]))
        if mapped:
            m_norm = normalize_title(mapped["title"])
            r_norm = normalize_title(mapped.get("raw_title") or "")
            if enorm == r_norm or SequenceMatcher(None, enorm, m_norm).ratio() >= 0.60:
                return mapped

    return None


def _replace_batch_dir(target_dir: Path, staged_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for old_f in target_dir.glob("batch_*.json"):
        old_f.unlink()
    for new_f in sorted(staged_dir.glob("batch_*.json")):
        shutil.move(str(new_f), str(target_dir / new_f.name))


def export_volume_packages(
    vol_code: str,
    batch_size: int,
    colab_dir: Path,
    all_cands: dict[str, Any],
    by_key: dict[tuple[str, int], dict],
    by_vol_norm: dict[str, list[tuple[str, dict]]],
    old_to_new_by_vol: dict[str, dict[int, int]] | None = None,
) -> tuple[Path, Path, int]:
    if batch_size < 1:
        raise ValueError(f"batch_size must be >= 1, got {batch_size}")

    base_path = BASE_DIR / f"{vol_code}.json"
    if not base_path.exists():
        raise FileNotFoundError(f"Base volume missing: {base_path}")
    vol = json.loads(base_path.read_text(encoding="utf-8"))
    arts = vol["articles"]
    if old_to_new_by_vol is None:
        old_to_new_by_vol = load_old_to_new_by_vol()
    vol_new_to_old = (
        {new_n: old_n for old_n, new_n in old_to_new_by_vol[vol_code].items()}
        if vol_code in old_to_new_by_vol
        else None
    )

    ocr_path = colab_dir / "ocr_cleaned" / f"{vol_code}.json"
    ocr_list = json.loads(ocr_path.read_text(encoding="utf-8")).get("articles", []) if ocr_path.exists() else []
    ocr_by_n = {int(a["n"]): a for a in ocr_list}

    draft_path = colab_dir / "draft_enriched" / f"{vol_code}.json"
    draft_list = json.loads(draft_path.read_text(encoding="utf-8")).get("articles", []) if draft_path.exists() else []
    # Attach titles from ocr_list if draft_list lacks title so title-matching works after renumbering
    for d in draft_list:
        dn = int(d["n"])
        if "title" not in d and dn in ocr_by_n:
            d["title"] = ocr_by_n[dn].get("title", "")
    draft_by_n = {int(a["n"]): a for a in draft_list}

    # Build lookup for cross_link_candidates for this volume
    vol_cands_list: list[dict[str, Any]] = []
    vol_cands_by_n: dict[int, dict[str, Any]] = {}
    prefix = f"{vol_code}#"
    for k, v in all_cands.items():
        if k.startswith(prefix):
            cn = int(v["n"])
            vol_cands_by_n[cn] = v
            vol_cands_list.append(v)

    batch_dir = ROOT / "work" / f"batches_{vol_code}"
    ref_dir = ROOT / "work" / f"colab_refs_{vol_code}"

    with tempfile.TemporaryDirectory(prefix=f"swhy_pkg_{vol_code}_") as td:
        tmp_root = Path(td)
        tmp_batches = tmp_root / "batches"
        tmp_refs = tmp_root / "refs"
        tmp_batches.mkdir()
        tmp_refs.mkdir()

        num_batches = 0
        for start in range(0, len(arts), batch_size):
            num_batches += 1
            chunk = arts[start : start + batch_size]
            bpath = tmp_batches / f"batch_{num_batches:02d}.json"
            bpath.write_text(json.dumps(chunk, ensure_ascii=False, indent=2), encoding="utf-8")

            refs_chunk: list[dict[str, Any]] = []
            for art in chunk:
                n = int(art["n"])
                valid_srcs = {it["src"] for it in art.get("illustrations", [])}

                ocr_rec, matched_ocr_n = match_colab_record(art, ocr_by_n, ocr_list, new_to_old=vol_new_to_old)
                draft_rec, matched_draft_n = match_colab_record(art, draft_by_n, draft_list, new_to_old=vol_new_to_old)
                cand_rec, _ = match_colab_record(art, vol_cands_by_n, vol_cands_list, new_to_old=vol_new_to_old)

                raw_tx = (ocr_rec or {}).get("text_fixes", [])
                kept_tx, dropped_tx = filter_text_fixes(raw_tx, art.get("paras", []))

                # Keep only caption_fixes whose src exists on this base article
                cap_fixes = [
                    cf for cf in ((ocr_rec or {}).get("caption_fixes") or [])
                    if cf.get("src") in valid_srcs and str(cf.get("caption", "")).strip()
                ]

                # Remap & validate cross_link_candidates against current all_catalog.json
                def clean_cands(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
                    out: list[dict[str, Any]] = []
                    seen = set()
                    for c in items or []:
                        if not isinstance(c, dict):
                            continue
                        try:
                            tn = int(c.get("target_n", -1))
                        except (TypeError, ValueError):
                            continue
                        resolved = remap_link_target(
                            str(c.get("target_vol", "")),
                            tn,
                            c.get("target_title"),
                            by_key,
                            by_vol_norm,
                            old_to_new_by_vol=old_to_new_by_vol,
                        )
                        if not resolved:
                            continue
                        key = (resolved["vol_code"], int(resolved["n"]))
                        if key == (vol_code, n) or key in seen:
                            continue
                        seen.add(key)
                        out.append(
                            {
                                "target_vol": resolved["vol_code"],
                                "target_vol_name": resolved["vol_name"],
                                "target_n": int(resolved["n"]),
                                "target_title": resolved["title"],
                                "score": c.get("score"),
                            }
                        )
                    return out

                cross_cands = clean_cands((cand_rec or {}).get("cross_volume", []))
                same_cands = clean_cands((cand_rec or {}).get("same_volume", []))

                # Sanitize draft if present (also remap & deduplicate draft cross_links target_n)
                clean_draft = None
                if draft_rec:
                    remapped_draft_links = []
                    seen_draft_targets = set()
                    for lk in draft_rec.get("cross_links") or []:
                        if not isinstance(lk, dict):
                            continue
                        tv = str(lk.get("target_vol", ""))
                        try:
                            tn = int(lk.get("target_n", -1))
                        except (TypeError, ValueError):
                            continue
                        orig_meta = all_cands.get(f"{tv}#{tn}") or {}
                        resolved = remap_link_target(
                            tv,
                            tn,
                            orig_meta.get("title"),
                            by_key,
                            by_vol_norm,
                            old_to_new_by_vol=old_to_new_by_vol,
                        )
                        if not resolved:
                            continue
                        key = (resolved["vol_code"], int(resolved["n"]))
                        if key == (vol_code, n) or key in seen_draft_targets:
                            continue
                        seen_draft_targets.add(key)
                        remapped_draft_links.append(
                            {
                                "target_vol": resolved["vol_code"],
                                "target_n": int(resolved["n"]),
                                "target_title": resolved["title"],
                                "bridge_topic": lk.get("bridge_topic", ""),
                                "reason": lk.get("reason", ""),
                            }
                        )
                    clean_draft = {
                        "matched_colab_n": matched_draft_n,
                        "guide": draft_rec.get("guide"),
                        "cross_links": remapped_draft_links,
                        "modern_science": draft_rec.get("modern_science"),
                        "kids_edition": draft_rec.get("kids_edition"),
                        "draft_validation_warnings": draft_rec.get("draft_validation_warnings", []),
                    }

                refs_chunk.append(
                    {
                        "n": n,
                        "title": art["title"],
                        "page": art["page"],
                        "end_page": art["end_page"],
                        "matched_colab_ocr_n": matched_ocr_n,
                        "ocr_title_fix": (ocr_rec or {}).get("title_fix"),
                        "filtered_text_fixes": kept_tx,
                        "dropped_text_fixes": dropped_tx,
                        "caption_fixes": cap_fixes,
                        "swallowed_article_hint": (ocr_rec or {}).get("swallowed_article_hint", ""),
                        "cross_link_candidates": {
                            "cross_volume": cross_cands[:10],
                            "same_volume": same_cands[:4],
                        },
                        "colab_draft": clean_draft,
                    }
                )

            rpath = tmp_refs / f"batch_{num_batches:02d}.json"
            rpath.write_text(json.dumps(refs_chunk, ensure_ascii=False, indent=2), encoding="utf-8")

        _replace_batch_dir(batch_dir, tmp_batches)
        _replace_batch_dir(ref_dir, tmp_refs)

    return batch_dir, ref_dir, num_batches


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest Colab outputs, audit all 13 volumes, and build batch + ref packages")
    ap.add_argument("--colab-dir", default=str(COLAB_DIR), help="Directory containing Colab outputs")
    ap.add_argument("--vol", action="append", default=None, help="Volume code(s) to generate batches & Colab refs for")
    ap.add_argument("--all-vols", action="store_true", help="Generate batches & Colab refs for all 13 remaining volumes")
    ap.add_argument("--batch-size", type=int, default=18, help="Articles per batch (default: 18)")
    ap.add_argument("--report-only", action="store_true", help="Only generate the 13-volume audit report")
    args = ap.parse_args()

    if args.batch_size < 1:
        print(f"ERROR: --batch-size must be >= 1, got {args.batch_size}")
        return 1

    colab_dir = Path(args.colab_dir)
    if not colab_dir.exists():
        print(f"ERROR: Colab output directory not found: {colab_dir}")
        return 1

    # 1. Always generate fresh 13-volume TOC + OCR audit report
    report_json, report_md = build_audit_report(colab_dir)
    (colab_dir / "toc_audit_report.json").write_text(
        json.dumps(report_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (colab_dir / "toc_audit_report.md").write_text(report_md, encoding="utf-8")
    t = report_json["totals"]
    print(
        f"Audit report saved -> {colab_dir / 'toc_audit_report.md'} "
        f"(13 vols, {t['base_articles']} base articles, {t['toc_gaps']} TOC gaps, "
        f"{t['structural_anomalies']} structural anomalies, "
        f"text_fixes kept={t['kept_text_fixes']} / filtered_1980={t['filtered_1980']} / nomatch={t['non_matching_from']})"
    )

    if args.report_only:
        return 0

    target_vols = VOL_ORDER_REMAINING if args.all_vols else (args.vol or [])
    if not target_vols:
        return 0

    cand_path = colab_dir / "cross_link_candidates.json"
    all_cands = json.loads(cand_path.read_text(encoding="utf-8")) if cand_path.exists() else {}
    all_catalog = json.loads((BASE_DIR / "all_catalog.json").read_text(encoding="utf-8"))
    by_key, by_vol_norm = build_catalog_resolver(all_catalog)
    old_to_new_by_vol = load_old_to_new_by_vol()

    for vc in target_vols:
        bdir, rdir, nb = export_volume_packages(
            vc,
            args.batch_size,
            colab_dir,
            all_cands,
            by_key,
            by_vol_norm,
            old_to_new_by_vol=old_to_new_by_vol,
        )
        print(f"Exported {vc}: {nb} batches -> {bdir} | Colab refs -> {rdir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
