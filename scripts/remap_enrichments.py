#!/usr/bin/env python3
"""Backfill target_title on cross_links and safely remap enrichment article IDs/links
when a volume's numbering changes via old_to_new mappings."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ENRICHMENTS_DIR = ROOT / "enrichments"
OVERRIDES_DIR = ROOT / "overrides"
BASE_DIR = ROOT / "work" / "base"

sys.path.insert(0, str(ROOT / "scripts"))
from prepare_base import ANIMAL_1_TOC, ANIMAL_2_TOC, VOLUMES  # noqa: E402


def _norm_title(s: str) -> str:
    return re.sub(r"[\s，。！？；：、“”‘’\"'（）()《》〈〉—…⋯·．\-\?\!\.,]", "", s or "")


def load_canonical_catalog(
    root: Path = ROOT,
    include_enrichment_titles: bool = True,
) -> dict[tuple[str, int], dict[str, Any]]:
    """Build master catalog map from overrides + hardcoded Animal TOCs (or work/base/all_catalog.json)."""
    vol_meta = {vc: (vn, subj) for vc, vn, subj in VOLUMES}
    cat_map: dict[tuple[str, int], dict[str, Any]] = {}

    base_cat = root / "work" / "base" / "all_catalog.json"
    if base_cat.exists():
        for item in json.loads(base_cat.read_text(encoding="utf-8")):
            cat_map[(item["vol_code"], int(item["n"]))] = dict(item)
    else:
        for vc, toc in [("动物_1", ANIMAL_1_TOC), ("动物_2", ANIMAL_2_TOC)]:
            vn, subj = vol_meta[vc]
            for idx, (n, pg, title) in enumerate(toc):
                next_pg = toc[idx + 1][1] if idx + 1 < len(toc) else pg
                cat_map[(vc, int(n))] = {
                    "vol_code": vc,
                    "vol_name": vn,
                    "subject": subj,
                    "n": int(n),
                    "page": int(pg),
                    "end_page": max(int(pg), int(next_pg)),
                    "title": str(title),
                }
        for ov_path in sorted((root / "overrides").glob("*.json")):
            vc = ov_path.stem
            vn, subj = vol_meta[vc]
            ov = json.loads(ov_path.read_text(encoding="utf-8"))
            toc = ov["toc"]
            total_pages = int(ov.get("total_pages") or max((int(pg) for _, pg, _ in toc), default=0))
            scan_ov = {int(k): v for k, v in ov.get("scan_overrides", {}).items()}
            for idx, (n, pg, title) in enumerate(toc):
                n_int = int(n)
                sov = scan_ov.get(n_int, {})
                page_out = int(sov["page"]) if sov.get("page") is not None else int(pg)
                next_pg = int(toc[idx + 1][1]) if idx + 1 < len(toc) else total_pages
                cat_map[(vc, n_int)] = {
                    "vol_code": vc,
                    "vol_name": vn,
                    "subject": subj,
                    "n": n_int,
                    "page": page_out,
                    "end_page": max(page_out, next_pg),
                    "title": str(title),
                }

    if include_enrichment_titles:
        enr_dir = root / "enrichments"
        if enr_dir.exists():
            for ep in sorted(enr_dir.glob("*.json")):
                obj = json.loads(ep.read_text(encoding="utf-8"))
                vc = obj.get("vol_code", ep.stem)
                for a in obj.get("articles", []):
                    ov_title = (a.get("title") or "").strip()
                    key = (vc, int(a["n"]))
                    if ov_title and key in cat_map:
                        cat_map[key]["title"] = ov_title

    return cat_map


def _order_cross_link(lk: dict[str, Any], target_title: str) -> dict[str, Any]:
    ordered: dict[str, Any] = {
        "target_vol": str(lk["target_vol"]),
        "target_n": int(lk["target_n"]),
        "target_title": target_title,
        "bridge_topic": lk.get("bridge_topic", ""),
        "reason": lk.get("reason", ""),
    }
    for k, v in lk.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def backfill_target_titles(
    enrichments_dir: Path = ENRICHMENTS_DIR,
    catalog_map: dict[tuple[str, int], dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Ensure every cross_link in enrichments/*.json carries canonical target_title."""
    if catalog_map is None:
        catalog_map = load_canonical_catalog(enrichments_dir.parent)

    stats = {"files_updated": 0, "links_updated": 0, "total_links": 0}
    for ep in sorted(enrichments_dir.glob("*.json")):
        raw_text = ep.read_text(encoding="utf-8")
        trailing_nl = "\n" if raw_text.endswith("\n") else ""
        obj = json.loads(raw_text)
        vc = obj.get("vol_code", ep.stem)
        changed = False

        for art in obj.get("articles", []):
            art_n = int(art["n"])
            new_links: list[dict[str, Any]] = []
            for lk in art.get("cross_links", []):
                stats["total_links"] += 1
                tv = str(lk.get("target_vol", ""))
                tn = int(lk.get("target_n", -1))
                key = (tv, tn)
                if key not in catalog_map:
                    raise ValueError(f"{vc} #{art_n}: broken cross_link target {key}")
                if key == (vc, art_n):
                    raise ValueError(f"{vc} #{art_n}: self-link {key}")
                expected_title = catalog_map[key]["title"].strip()
                existing_title = lk.get("target_title")
                if existing_title is not None and str(existing_title).strip() != expected_title:
                    raise ValueError(
                        f"{vc} #{art_n}: existing target_title {existing_title!r} disagrees with "
                        f"catalog title {expected_title!r} for {key}"
                    )
                updated = _order_cross_link(lk, expected_title)
                if lk != updated:
                    changed = True
                    stats["links_updated"] += 1
                new_links.append(updated)
            art["cross_links"] = new_links

        if changed:
            stats["files_updated"] += 1
            if not dry_run:
                ep.write_text(
                    json.dumps(obj, ensure_ascii=False, indent=2) + trailing_nl,
                    encoding="utf-8",
                )
    return stats


def remap_volume_enrichments(
    vol_code: str,
    old_to_new: dict[int, int],
    enrichments_dir: Path = ENRICHMENTS_DIR,
    catalog_map: dict[tuple[str, int], dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Remap article IDs in enrichments/<vol_code>.json and all cross_links targeting vol_code."""
    if catalog_map is None:
        catalog_map = load_canonical_catalog(enrichments_dir.parent)

    # Ensure mapping is injective (two old numbers cannot collapse onto one new number)
    reverse: dict[int, int] = {}
    for old_n, new_n in old_to_new.items():
        if new_n in reverse:
            raise ValueError(f"{vol_code} old_to_new collision: {reverse[new_n]} and {old_n} both map to {new_n}")
        reverse[new_n] = old_n

    vol_norm_index: dict[str, list[dict[str, Any]]] = {}
    for (vc, _n), meta in catalog_map.items():
        if vc == vol_code:
            vol_norm_index.setdefault(_norm_title(meta["title"]), []).append(meta)

    pending_writes: list[tuple[Path, str]] = []
    stats = {"articles_remapped": 0, "links_remapped": 0, "files_updated": 0}

    for ep in sorted(enrichments_dir.glob("*.json")):
        raw_text = ep.read_text(encoding="utf-8")
        trailing_nl = "\n" if raw_text.endswith("\n") else ""
        obj = json.loads(raw_text)
        cur_vc = obj.get("vol_code", ep.stem)
        changed = False

        # 1. Remap owning article numbers if this file is vol_code
        if cur_vc == vol_code:
            remapped_arts: list[dict[str, Any]] = []
            seen_new_ns: set[int] = set()
            for art in obj.get("articles", []):
                old_n = int(art["n"])
                if old_n not in old_to_new:
                    raise ValueError(f"{vol_code}: article #{old_n} missing from old_to_new mapping")
                new_n = int(old_to_new[old_n])
                if (vol_code, new_n) not in catalog_map:
                    raise ValueError(f"{vol_code}: remapped article #{old_n} -> #{new_n} not found in catalog")
                if new_n in seen_new_ns:
                    raise ValueError(f"{vol_code}: duplicate remapped article #{new_n}")
                seen_new_ns.add(new_n)
                if new_n != old_n:
                    stats["articles_remapped"] += 1
                    changed = True
                art_copy = dict(art)
                art_copy["n"] = new_n
                remapped_arts.append(art_copy)
            remapped_arts.sort(key=lambda a: int(a["n"]))
            obj["articles"] = remapped_arts
            obj["count"] = len(remapped_arts)

        # 2. Remap any cross_links pointing to vol_code
        for art in obj.get("articles", []):
            art_n = int(art["n"])
            seen_targets: set[tuple[str, int]] = set()
            new_links: list[dict[str, Any]] = []
            for lk in art.get("cross_links", []):
                tv = str(lk.get("target_vol", ""))
                tn = int(lk.get("target_n", -1))
                lk_copy = dict(lk)

                if tv == vol_code:
                    stored_title = (lk.get("target_title") or "").strip()
                    mapped_n = old_to_new.get(tn)
                    resolved_meta: dict[str, Any] | None = None

                    if mapped_n is not None and (vol_code, mapped_n) in catalog_map:
                        cand = catalog_map[(vol_code, mapped_n)]
                        if not stored_title or _norm_title(stored_title) == _norm_title(cand["title"]):
                            resolved_meta = cand

                    if resolved_meta is None and stored_title:
                        title_hits = vol_norm_index.get(_norm_title(stored_title), [])
                        if len(title_hits) == 1:
                            resolved_meta = title_hits[0]

                    if resolved_meta is None:
                        raise ValueError(
                            f"{cur_vc} #{art_n}: cannot safely remap link ({tv}, {tn}, {stored_title!r})"
                        )

                    new_tn = int(resolved_meta["n"])
                    new_title = resolved_meta["title"].strip()
                    if new_tn != tn or lk.get("target_title") != new_title:
                        stats["links_remapped"] += 1
                        changed = True
                    lk_copy["target_n"] = new_tn
                    lk_copy = _order_cross_link(lk_copy, new_title)

                tgt_key = (str(lk_copy["target_vol"]), int(lk_copy["target_n"]))
                if tgt_key == (cur_vc, art_n):
                    raise ValueError(f"{cur_vc} #{art_n}: remapping produced self-link {tgt_key}")
                if tgt_key in seen_targets:
                    raise ValueError(f"{cur_vc} #{art_n}: remapping produced duplicate target {tgt_key}")
                seen_targets.add(tgt_key)
                new_links.append(lk_copy)

            art["cross_links"] = new_links

        if changed:
            stats["files_updated"] += 1
            pending_writes.append((ep, json.dumps(obj, ensure_ascii=False, indent=2) + trailing_nl))

    if not dry_run:
        for path, text in pending_writes:
            path.write_text(text, encoding="utf-8")

    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill target_title or remap enrichments using old_to_new")
    ap.add_argument("--backfill-titles", action="store_true", help="Populate target_title on all cross_links")
    ap.add_argument("--vol", default=None, help="Volume code whose numbering changed")
    ap.add_argument("--map", type=Path, default=None, help="JSON file mapping old_n -> new_n")
    ap.add_argument("--from-override", action="store_true", help="Load old_to_new from overrides/<vol>.json")
    ap.add_argument("--dry-run", action="store_true", help="Validate without modifying files")
    args = ap.parse_args()

    if args.backfill_titles:
        st = backfill_target_titles(dry_run=args.dry_run)
        print(
            f"Backfill target_title ({'dry-run' if args.dry_run else 'written'}): "
            f"{st['links_updated']}/{st['total_links']} links across {st['files_updated']} files"
        )
        return 0

    if not args.vol:
        ap.error("Specify --backfill-titles or --vol <vol_code>")

    if args.map:
        raw_map = json.loads(args.map.read_text(encoding="utf-8"))
        if "old_to_new" in raw_map and isinstance(raw_map["old_to_new"], dict):
            raw_map = raw_map["old_to_new"]
        old_to_new = {int(k): int(v) for k, v in raw_map.items()}
    elif args.from_override:
        ov_path = OVERRIDES_DIR / f"{args.vol}.json"
        if not ov_path.exists():
            raise FileNotFoundError(f"Override not found: {ov_path}")
        ov = json.loads(ov_path.read_text(encoding="utf-8"))
        old_to_new = {int(k): int(v) for k, v in ov["old_to_new"].items()}
    else:
        ap.error("Specify --map <json> or --from-override with --vol")

    st = remap_volume_enrichments(args.vol, old_to_new, dry_run=args.dry_run)
    print(
        f"Remap {args.vol} ({'dry-run' if args.dry_run else 'written'}): "
        f"{st['articles_remapped']} articles, {st['links_remapped']} links across {st['files_updated']} files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
