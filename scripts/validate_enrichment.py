#!/usr/bin/env python3
"""Validate enriched batch JSON files or canonical enrichments/<vol>.json against strict schema,
sequential per-paragraph text_fixes, caption_fixes, moved-paragraph integrity, and 14-volume catalog."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "work" / "base"
ENRICHMENTS_DIR = ROOT / "enrichments"

sys.path.insert(0, str(ROOT / "scripts"))
from build_dataset import VOL_ORDER, apply_text_fixes  # noqa: E402
from ingest_colab import is_1980_orthography_false_positive  # noqa: E402
from remap_enrichments import load_canonical_catalog  # noqa: E402

VALID_STATUS = {"confirmed", "expanded", "revised"}
VALID_LEVELS = {"低龄友好", "小学中高年级", "初中进阶"}


def resolve_vol_dirs(vol_code: str, batch_dir_arg: str | None = None, enriched_dir_arg: str | None = None) -> tuple[Path, Path]:
    if batch_dir_arg:
        batch_dir = Path(batch_dir_arg)
    else:
        vol_batch = ROOT / "work" / f"batches_{vol_code}"
        if vol_batch.exists() or vol_code != "动物_1":
            batch_dir = vol_batch
        else:
            batch_dir = ROOT / "work" / "batches"

    if enriched_dir_arg:
        enriched_dir = Path(enriched_dir_arg)
    else:
        vol_enriched = ROOT / "work" / f"enriched_{vol_code}"
        if vol_enriched.exists() or vol_code != "动物_1":
            enriched_dir = vol_enriched
        else:
            enriched_dir = ROOT / "work" / "enriched"

    return batch_dir, enriched_dir


def discover_batch_indices(batch_dir: Path) -> list[int]:
    indices: list[int] = []
    for p in sorted(batch_dir.glob("batch_*.json")):
        m = re.match(r"batch_(\d+)\.json$", p.name)
        if m:
            indices.append(int(m.group(1)))
    return sorted(indices)


def load_catalog_map() -> dict[tuple[str, int], dict]:
    return load_canonical_catalog(ROOT, include_enrichment_titles=True)


def _bigram_containment(needle: str, haystack: str) -> float:
    a = re.sub(r"\s+", "", needle or "")
    b = re.sub(r"\s+", "", haystack or "")
    if not a:
        return 1.0
    if a in b:
        return 1.0
    if len(a) < 2:
        return 1.0 if a in b else 0.0
    grams_a = [a[i : i + 2] for i in range(len(a) - 1)]
    grams_b = {b[i : i + 2] for i in range(len(b) - 1)}
    return sum(1 for g in grams_a if g in grams_b) / len(grams_a)


def validate_moved_deletions(
    vol_code: str,
    articles: list[dict[str, Any]],
    base_by_n: dict[int, dict[str, Any]],
    prefix_label: str = "",
) -> list[str]:
    """Ensure deletion text_fixes claiming a paragraph belongs to another article actually appear there."""
    errors: list[str] = []
    enr_by_n = {int(a["n"]): a for a in articles if isinstance(a, dict) and "n" in a}
    post_text: dict[int, str] = {}
    for n, src in base_by_n.items():
        ea = enr_by_n.get(n, {})
        paras, _ = apply_text_fixes(src.get("paras", []), ea.get("text_fixes", []))
        post_text[n] = "\n".join(paras)

    for a in articles:
        if not isinstance(a, dict) or "n" not in a:
            continue
        n = int(a["n"])
        for fx in a.get("text_fixes") or []:
            if not isinstance(fx, dict) or fx.get("to") != "":
                continue
            frm = str(fx.get("from", ""))
            why = str(fx.get("why", ""))
            m = re.search(r"第\s*(\d+)\s*篇|#(\d+)", why)
            if not m or "标题" in why:
                continue
            if not any(tok in why for tok in ("归", "移", "属", "实为")):
                continue
            target_n = int(m.group(1) or m.group(2))
            if target_n == n or target_n not in post_text:
                continue
            cov = _bigram_containment(frm, post_text[target_n])
            if cov < 0.75:
                errors.append(
                    f"{prefix_label}{vol_code} #{n}: deletion text_fix claims move to #{target_n}, "
                    f"but text is missing there (containment={cov:.2f}): {frm[:40]!r}"
                )
    return errors


def validate_article_entry(
    vol_code: str,
    a: dict[str, Any],
    src: dict[str, Any] | None,
    catalog_map: dict[tuple[str, int], dict],
    prefix: str,
    require_target_title: bool = False,
) -> list[str]:
    errors: list[str] = []
    n = int(a.get("n", -1))

    # Optional title override validation
    if "title" in a and a["title"] is not None:
        if not isinstance(a["title"], str) or len(a["title"].strip()) < 2:
            errors.append(f"{prefix}: invalid title override {a['title']!r}")

    # Guide
    g = a.get("guide")
    if not isinstance(g, dict):
        errors.append(f"{prefix}: missing guide dict")
    else:
        summary = str(g.get("summary", "")).strip()
        if not (15 <= len(summary) <= 160):
            errors.append(f"{prefix}: guide.summary length {len(summary)} out of [15,160]")
        concepts = g.get("concepts", [])
        if not (isinstance(concepts, list) and 2 <= len(concepts) <= 5):
            errors.append(f"{prefix}: guide.concepts must have 2-5 tags")
        lvl = g.get("reading_level", "")
        if lvl not in VALID_LEVELS:
            errors.append(f"{prefix}: invalid reading_level {lvl!r}")

    # Cross links
    links = a.get("cross_links")
    if not (isinstance(links, list) and 3 <= len(links) <= 5):
        errors.append(f"{prefix}: cross_links must have 3-5 items")
    else:
        other_vol_count = 0
        seen_targets = set()
        for idx, lk in enumerate(links):
            if not isinstance(lk, dict):
                errors.append(f"{prefix}: cross_links[{idx}] must be dict")
                continue
            tv = str(lk.get("target_vol", ""))
            try:
                tn = int(lk.get("target_n", -1))
            except (TypeError, ValueError):
                errors.append(f"{prefix}: cross_links[{idx}] invalid target_n {lk.get('target_n')!r}")
                continue
            key = (tv, tn)
            if key not in catalog_map:
                errors.append(f"{prefix}: cross_links[{idx}] invalid target {key}")
            if key == (vol_code, n):
                errors.append(f"{prefix}: cross_links[{idx}] self-link")
            if key in seen_targets:
                errors.append(f"{prefix}: cross_links[{idx}] duplicate target {key}")
            seen_targets.add(key)
            if tv != vol_code:
                other_vol_count += 1

            if key in catalog_map:
                expected_title = catalog_map[key]["title"].strip()
                if "target_title" in lk and lk["target_title"] is not None:
                    got_title = str(lk["target_title"]).strip()
                    if got_title != expected_title:
                        errors.append(
                            f"{prefix}: cross_links[{idx}] target_title mismatch for {key}: "
                            f"{got_title!r} != {expected_title!r}"
                        )
                elif require_target_title:
                    errors.append(f"{prefix}: cross_links[{idx}] missing target_title for {key}")

            if not str(lk.get("bridge_topic", "")).strip():
                errors.append(f"{prefix}: cross_links[{idx}] missing bridge_topic")
            if not str(lk.get("reason", "")).strip():
                errors.append(f"{prefix}: cross_links[{idx}] missing reason")
        if other_vol_count < 2:
            errors.append(f"{prefix}: cross_links has only {other_vol_count} cross-volume links (need >=2)")

    # Modern science
    ms = a.get("modern_science")
    if not isinstance(ms, dict):
        errors.append(f"{prefix}: missing modern_science dict")
    else:
        if ms.get("status") not in VALID_STATUS:
            errors.append(f"{prefix}: invalid modern_science.status {ms.get('status')!r}")
        hl = str(ms.get("headline", "")).strip()
        ut = str(ms.get("update_text", "")).strip()
        ml = str(ms.get("milestone", "")).strip()
        if len(hl) < 4:
            errors.append(f"{prefix}: modern_science.headline too short")
        if len(ut) < 60:
            errors.append(f"{prefix}: modern_science.update_text too short ({len(ut)})")
        if len(ml) < 2:
            errors.append(f"{prefix}: modern_science.milestone missing")

    # Kids edition
    ke = a.get("kids_edition")
    if not isinstance(ke, dict):
        errors.append(f"{prefix}: missing kids_edition dict")
    else:
        intro = str(ke.get("intro", "")).strip()
        kparas = ke.get("paras", [])
        fq = str(ke.get("fun_question", "")).strip()
        if len(intro) < 10:
            errors.append(f"{prefix}: kids_edition.intro too short")
        if not (isinstance(kparas, list) and 2 <= len(kparas) <= 5):
            errors.append(f"{prefix}: kids_edition.paras must have 2-5 paragraphs")
        else:
            total_k = sum(len(str(p).strip()) for p in kparas)
            if total_k < 80:
                errors.append(f"{prefix}: kids_edition.paras total chars {total_k} too short")
        if len(fq) < 6:
            errors.append(f"{prefix}: kids_edition.fun_question too short")

    # Validate text_fixes sequentially per paragraph and reject 1980-orthography false positives
    working_paras = list(src["paras"]) if src is not None else None
    for fx_idx, fx in enumerate(a.get("text_fixes", []) or []):
        if not isinstance(fx, dict):
            errors.append(f"{prefix}: text_fixes[{fx_idx}] must be dict")
            continue
        frm = str(fx.get("from", ""))
        to = str(fx.get("to", ""))
        why = str(fx.get("why", ""))
        if not frm or frm == to:
            errors.append(f"{prefix}: text_fixes[{fx_idx}] empty or noop ({frm!r} -> {to!r})")
            continue
        if to != "":
            is_fp, fp_reason = is_1980_orthography_false_positive(frm, to, why)
            if is_fp:
                errors.append(f"{prefix}: text_fixes[{fx_idx}] 1980-orthography false positive ({fp_reason}): {frm!r} -> {to!r}")
        if working_paras is not None:
            if not any(frm in p for p in working_paras):
                errors.append(f"{prefix}: text_fix target not found in any paragraph: {frm!r}")
            else:
                working_paras = [p.replace(frm, to) for p in working_paras]

    # Validate caption_fixes cover valid srcs and are non-empty and unique
    if src is not None:
        valid_srcs = {it["src"] for it in src.get("illustrations", [])}
        seen_srcs: set[str] = set()
        for cfx in a.get("caption_fixes", []) or []:
            csrc = cfx.get("src")
            if csrc not in valid_srcs:
                errors.append(f"{prefix}: caption_fix unknown src {csrc!r}")
            elif csrc in seen_srcs:
                errors.append(f"{prefix}: caption_fix duplicate src {csrc!r}")
            seen_srcs.add(csrc)
            if not str(cfx.get("caption", "")).strip():
                errors.append(f"{prefix}: caption_fix empty caption for {csrc!r}")

    return errors


def validate_batch(
    vol_code: str,
    batch_idx: int,
    batch_dir: Path,
    enriched_dir: Path,
    catalog_map: dict[tuple[str, int], dict],
) -> list[str]:
    errors: list[str] = []
    in_path = batch_dir / f"batch_{batch_idx:02d}.json"
    out_path = enriched_dir / f"batch_{batch_idx:02d}.json"
    if not in_path.exists():
        return [f"{vol_code} batch_{batch_idx:02d}: missing input batch {in_path}"]
    if not out_path.exists():
        return [f"{vol_code} batch_{batch_idx:02d}: missing enriched file {out_path}"]

    src_items = json.loads(in_path.read_text(encoding="utf-8"))
    src_by_n = {int(a["n"]): a for a in src_items}
    expected_ns = sorted(src_by_n.keys())

    try:
        raw = json.loads(out_path.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"{vol_code} batch_{batch_idx:02d}: invalid JSON: {e}"]

    articles = raw.get("articles") if isinstance(raw, dict) else raw
    if not isinstance(articles, list):
        return [f"{vol_code} batch_{batch_idx:02d}: top-level must be list or {{'articles': [...]}}"]

    got_ns = sorted(int(a["n"]) for a in articles if isinstance(a, dict) and "n" in a)
    if got_ns != expected_ns:
        missing = sorted(set(expected_ns) - set(got_ns))
        extra = sorted(set(got_ns) - set(expected_ns))
        errors.append(f"{vol_code} batch_{batch_idx:02d}: article IDs mismatch (missing={missing}, extra={extra})")

    for a in articles:
        if not isinstance(a, dict):
            errors.append(f"{vol_code} batch_{batch_idx:02d}: article entry is not a dict")
            continue
        n = int(a.get("n", -1))
        src = src_by_n.get(n)
        if not src:
            continue
        errors.extend(
            validate_article_entry(
                vol_code,
                a,
                src,
                catalog_map,
                prefix=f"{vol_code} batch_{batch_idx:02d} #{n}",
                require_target_title=False,
            )
        )

    return errors


def validate_enrichment_file(
    vol_code: str,
    enrichments_dir: Path = ENRICHMENTS_DIR,
    base_dir: Path = BASE_DIR,
    catalog_map: dict[tuple[str, int], dict] | None = None,
    require_target_title: bool = True,
) -> list[str]:
    """Validate canonical enrichments/<vol_code>.json directly against catalog and base text (if available)."""
    enr_path = enrichments_dir / f"{vol_code}.json"
    if not enr_path.exists():
        return [f"{vol_code}: enrichment file not found: {enr_path}"]

    try:
        raw = json.loads(enr_path.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"{vol_code}: invalid JSON in {enr_path}: {e}"]

    if not isinstance(raw, dict) or not isinstance(raw.get("articles"), list):
        return [f"{vol_code}: {enr_path} must be object with 'articles' list"]

    if catalog_map is None:
        catalog_map = load_catalog_map()

    expected_vol_ns = sorted(n for (vc, n) in catalog_map if vc == vol_code)
    articles = raw["articles"]
    errors: list[str] = []

    if int(raw.get("count", -1)) != len(articles):
        errors.append(f"{vol_code}: count={raw.get('count')} != len(articles)={len(articles)}")

    got_ns = [int(a["n"]) for a in articles if isinstance(a, dict) and "n" in a]
    if len(got_ns) != len(set(got_ns)):
        errors.append(f"{vol_code}: duplicate article IDs in {enr_path}")
    if sorted(got_ns) != expected_vol_ns:
        missing = sorted(set(expected_vol_ns) - set(got_ns))
        extra = sorted(set(got_ns) - set(expected_vol_ns))
        errors.append(f"{vol_code}: article IDs mismatch vs catalog (missing={missing}, extra={extra})")

    base_path = base_dir / f"{vol_code}.json"
    base_by_n: dict[int, dict[str, Any]] = {}
    if base_path.exists():
        base_obj = json.loads(base_path.read_text(encoding="utf-8"))
        base_by_n = {int(a["n"]): a for a in base_obj.get("articles", [])}

    for a in articles:
        if not isinstance(a, dict):
            errors.append(f"{vol_code}: article entry is not a dict")
            continue
        n = int(a.get("n", -1))
        src = base_by_n.get(n) if base_by_n else None
        errors.extend(
            validate_article_entry(
                vol_code,
                a,
                src,
                catalog_map,
                prefix=f"{vol_code} #{n}",
                require_target_title=require_target_title,
            )
        )

    if base_by_n:
        errors.extend(validate_moved_deletions(vol_code, articles, base_by_n))

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate enriched batch JSON files or canonical enrichments/<vol>.json")
    ap.add_argument("--vol", default="动物_1", help="Volume code (e.g. 动物_1, 动物_2)")
    ap.add_argument("--enrichment", action="store_true", help="Validate canonical enrichments/<vol>.json directly")
    ap.add_argument("--all", action="store_true", help="Validate all 14 canonical enrichments/*.json files")
    ap.add_argument("--batch-dir", default=None, help="Override input batch directory")
    ap.add_argument("--enriched-dir", default=None, help="Override enriched output batch directory")
    ap.add_argument("batches", nargs="*", type=int, help="Optional specific batch numbers to validate")
    args = ap.parse_args()

    catalog_map = load_catalog_map()

    if args.all:
        all_errors: list[str] = []
        for vc in VOL_ORDER:
            errs = validate_enrichment_file(vc, catalog_map=catalog_map)
            if errs:
                print(f"FAIL {vc}: {len(errs)} errors")
                for e in errs[:25]:
                    print("  -", e)
                all_errors.extend(errs)
            else:
                print(f"PASS {vc} (enrichment)")
        return 1 if all_errors else 0

    batch_dir, enriched_dir = resolve_vol_dirs(args.vol, args.batch_dir, args.enriched_dir)
    use_enrichment = args.enrichment or (
        not args.batches
        and args.batch_dir is None
        and args.enriched_dir is None
        and not batch_dir.exists()
        and (ENRICHMENTS_DIR / f"{args.vol}.json").exists()
    )

    if use_enrichment:
        errs = validate_enrichment_file(args.vol, catalog_map=catalog_map)
        if errs:
            print(f"FAIL {args.vol} (enrichment): {len(errs)} errors")
            for e in errs[:25]:
                print("  -", e)
            return 1
        print(f"PASS {args.vol} (enrichment)")
        return 0

    if not batch_dir.exists():
        print(f"FAIL: batch directory not found: {batch_dir}")
        return 1

    targets = args.batches if args.batches else discover_batch_indices(batch_dir)
    if not targets:
        print(f"FAIL: no batch_*.json found in {batch_dir}")
        return 1

    all_errors = []
    # When validating all batches, verify complete coverage of base & no stale orphan batches
    if not args.batches:
        in_indices = set(targets)
        out_indices = set(discover_batch_indices(enriched_dir)) if enriched_dir.exists() else set()
        orphans = sorted(out_indices - in_indices)
        if orphans:
            all_errors.append(f"{args.vol}: orphan batch files in {enriched_dir}: {orphans}")

        base_file = BASE_DIR / f"{args.vol}.json"
        if base_file.exists():
            base_ns = [int(a["n"]) for a in json.loads(base_file.read_text(encoding="utf-8")).get("articles", [])]
            seen_ns: list[int] = []
            for b in targets:
                p = batch_dir / f"batch_{b:02d}.json"
                seen_ns.extend(int(a["n"]) for a in json.loads(p.read_text(encoding="utf-8")))
            if len(seen_ns) != len(set(seen_ns)) or sorted(seen_ns) != sorted(base_ns):
                all_errors.append(
                    f"{args.vol}: input batches in {batch_dir} do not cleanly partition {base_file}"
                )

    for b in targets:
        errs = validate_batch(args.vol, b, batch_dir, enriched_dir, catalog_map)
        if errs:
            print(f"FAIL {args.vol} batch_{b:02d}: {len(errs)} errors")
            for e in errs[:25]:
                print("  -", e)
            all_errors.extend(errs)
        else:
            print(f"PASS {args.vol} batch_{b:02d}")
    if all_errors and not targets:
        for e in all_errors[:25]:
            print("  -", e)
    elif all_errors:
        for e in all_errors:
            if "orphan batch" in e or "do not cleanly partition" in e:
                print("  -", e)
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
