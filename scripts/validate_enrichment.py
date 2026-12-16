#!/usr/bin/env python3
"""Validate enriched batch JSON files against strict schema and 14-volume catalog integrity.
Supports any volume via --vol <vol_code> with isolated work/batches_<vol> and work/enriched_<vol> dirs."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "work" / "base"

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
    cat = json.loads((BASE_DIR / "all_catalog.json").read_text(encoding="utf-8"))
    return {(item["vol_code"], int(item["n"])): item for item in cat}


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
        prefix = f"{vol_code} batch_{batch_idx:02d} #{n}"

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

        # Validate text_fixes actually match base text
        joined_paras = "\n".join(src["paras"])
        for fx in a.get("text_fixes", []) or []:
            frm = fx.get("from", "")
            if frm and frm not in joined_paras:
                errors.append(f"{prefix}: text_fix target not found in base paras: {frm!r}")

        # Validate caption_fixes cover valid srcs
        valid_srcs = {it["src"] for it in src.get("illustrations", [])}
        for cfx in a.get("caption_fixes", []) or []:
            if cfx.get("src") not in valid_srcs:
                errors.append(f"{prefix}: caption_fix unknown src {cfx.get('src')!r}")

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate enriched batch JSON files for a volume")
    ap.add_argument("--vol", default="动物_1", help="Volume code (e.g. 动物_1, 动物_2)")
    ap.add_argument("--batch-dir", default=None, help="Override input batch directory")
    ap.add_argument("--enriched-dir", default=None, help="Override enriched output batch directory")
    ap.add_argument("batches", nargs="*", type=int, help="Optional specific batch numbers to validate")
    args = ap.parse_args()

    batch_dir, enriched_dir = resolve_vol_dirs(args.vol, args.batch_dir, args.enriched_dir)
    if not batch_dir.exists():
        print(f"FAIL: batch directory not found: {batch_dir}")
        return 1

    targets = args.batches if args.batches else discover_batch_indices(batch_dir)
    if not targets:
        print(f"FAIL: no batch_*.json found in {batch_dir}")
        return 1

    catalog_map = load_catalog_map()
    all_errors: list[str] = []
    for b in targets:
        errs = validate_batch(args.vol, b, batch_dir, enriched_dir, catalog_map)
        if errs:
            print(f"FAIL {args.vol} batch_{b:02d}: {len(errs)} errors")
            for e in errs[:25]:
                print("  -", e)
            all_errors.extend(errs)
        else:
            print(f"PASS {args.vol} batch_{b:02d}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
