#!/usr/bin/env python3
"""Merge enriched batches into canonical enrichments/<vol>.json and build full 14-volume
offline Web bundles (web/data/*.js) plus clean JSON exports (work/built/*.json)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from pinyin_util import paragraph_pinyin  # noqa: E402

BASE_DIR = ROOT / "work" / "base"
LEGACY_ENRICHED_BATCH_DIR = ROOT / "work" / "enriched"
ENRICHMENTS_DIR = ROOT / "enrichments"
BUILT_DIR = ROOT / "work" / "built"
WEB_DATA_DIR = ROOT / "web" / "data"
WEB_VOLS_DIR = WEB_DATA_DIR / "vols"
UPSTREAM_ILLUS_DIR = ROOT / "source" / "upstream" / "assets" / "illus"
WEB_ILLUS_DIR = ROOT / "web" / "assets" / "illus"

VOL_ORDER = [
    "动物_1",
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


def resolve_enriched_batch_dir(vol_code: str) -> Path:
    vol_dir = ROOT / "work" / f"enriched_{vol_code}"
    if vol_dir.exists() or vol_code != "动物_1":
        return vol_dir
    return LEGACY_ENRICHED_BATCH_DIR


def sync_volume_illus(vol_code: str) -> int:
    src_dir = UPSTREAM_ILLUS_DIR / vol_code
    if not src_dir.exists():
        return 0
    dst_dir = WEB_ILLUS_DIR / vol_code
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for img in src_dir.glob("*.jpg"):
        target = dst_dir / img.name
        if not target.exists():
            target.write_bytes(img.read_bytes())
            copied += 1
    return copied


def merge_batches_to_enrichment(vol_code: str) -> Path:
    """Consolidate work/enriched_<vol_code>/batch_*.json into tracked enrichments/<vol_code>.json."""
    ENRICHMENTS_DIR.mkdir(parents=True, exist_ok=True)
    batch_dir = resolve_enriched_batch_dir(vol_code)
    batch_files = sorted(batch_dir.glob("batch_*.json")) if batch_dir.exists() else []
    if not batch_files:
        existing = ENRICHMENTS_DIR / f"{vol_code}.json"
        if existing.exists():
            return existing
        raise FileNotFoundError(f"No enriched batches in {batch_dir} and no {existing}")

    merged: dict[int, dict] = {}
    for bf in batch_files:
        raw = json.loads(bf.read_text(encoding="utf-8"))
        items = raw.get("articles") if isinstance(raw, dict) else raw
        for item in items:
            n = int(item["n"])
            if n in merged:
                raise ValueError(f"{vol_code}: duplicate article #{n} across batches (conflict in {bf.name})")
            merged[n] = item

    base_path = BASE_DIR / f"{vol_code}.json"
    if base_path.exists():
        base_ns = {int(a["n"]) for a in json.loads(base_path.read_text(encoding="utf-8")).get("articles", [])}
        got_ns = set(merged.keys())
        if got_ns != base_ns:
            missing = sorted(base_ns - got_ns)
            extra = sorted(got_ns - base_ns)
            raise ValueError(
                f"{vol_code}: merged batches do not cover base articles (missing={missing}, extra={extra})"
            )

    ordered = [merged[n] for n in sorted(merged.keys())]
    out_path = ENRICHMENTS_DIR / f"{vol_code}.json"
    out_path.write_text(
        json.dumps({"vol_code": vol_code, "count": len(ordered), "articles": ordered}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Merged {len(ordered)} enriched articles from {batch_dir} -> {out_path}")
    return out_path


def apply_text_fixes(paras: list[str], fixes: list[dict]) -> tuple[list[str], list[dict]]:
    applied: list[dict] = []
    out = list(paras)
    for fx in fixes or []:
        frm = fx.get("from", "")
        to = fx.get("to", "")
        if not frm or frm == to:
            continue
        hit = False
        for i, p in enumerate(out):
            if frm in p:
                out[i] = p.replace(frm, to)
                hit = True
        if hit:
            applied.append({"from": frm, "to": to, "why": fx.get("why", "")})
    out = [p.strip() for p in out if p.strip()]
    return out, applied


def build_all(vols_to_merge: list[str] | None = None) -> None:
    for vc in vols_to_merge or []:
        bdir = resolve_enriched_batch_dir(vc)
        if bdir.exists() and list(bdir.glob("batch_*.json")):
            merge_batches_to_enrichment(vc)

    BUILT_DIR.mkdir(parents=True, exist_ok=True)
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    WEB_VOLS_DIR.mkdir(parents=True, exist_ok=True)

    # Load all enrichments available in enrichments/*.json
    enrich_by_vol: dict[str, dict[int, dict]] = {}
    for ep in sorted(ENRICHMENTS_DIR.glob("*.json")):
        obj = json.loads(ep.read_text(encoding="utf-8"))
        vc = obj.get("vol_code", ep.stem)
        enrich_by_vol[vc] = {int(a["n"]): a for a in obj.get("articles", [])}

    # Load master catalog map and overlay any enrichment-corrected titles
    all_catalog = json.loads((BASE_DIR / "all_catalog.json").read_text(encoding="utf-8"))
    cat_map = {(c["vol_code"], int(c["n"])): dict(c) for c in all_catalog}
    for vc, emap in enrich_by_vol.items():
        for n, enr in emap.items():
            ov_title = (enr.get("title") or "").strip()
            if ov_title and (vc, n) in cat_map:
                cat_map[(vc, n)]["title"] = ov_title

    manifest_vols: list[dict] = []
    catalog_for_web: dict[str, dict] = {}
    search_entries: list[dict] = []
    total_articles = 0
    total_enriched = 0
    total_pages = 0

    for vol_code in VOL_ORDER:
        base_path = BASE_DIR / f"{vol_code}.json"
        if not base_path.exists():
            continue
        vol = json.loads(base_path.read_text(encoding="utf-8"))
        sync_volume_illus(vol_code)
        enr_map = enrich_by_vol.get(vol_code, {})
        is_vol_enriched = len(enr_map) == len(vol["articles"]) and len(enr_map) > 0

        # Check rendered scan pages availability
        scans_dir = ROOT / "web" / "scans" / vol_code
        has_scans = scans_dir.exists() and len(list(scans_dir.glob("p*.jpg"))) > 0

        built_articles: list[dict] = []
        toc_compact: list[list] = []

        for art in vol["articles"]:
            n = int(art["n"])
            enr = enr_map.get(n)
            paras = list(art["paras"])
            proof_notes: list[dict] = []
            illustrations = [dict(it) for it in art.get("illustrations", [])]

            if enr:
                paras, proof_notes = apply_text_fixes(paras, enr.get("text_fixes", []))
                cfix_map = {c["src"]: c["caption"] for c in (enr.get("caption_fixes") or []) if c.get("src")}
                for it in illustrations:
                    if it["src"] in cfix_map and cfix_map[it["src"]].strip():
                        it["caption"] = cfix_map[it["src"]].strip()
                author = (enr["author"] if enr.get("author") is not None else (art.get("author") or "")).strip()
                ov_title = (enr.get("title") or "").strip()
                title = ov_title or art["title"].strip()

                # Resolve cross links against master catalog
                resolved_links: list[dict] = []
                for lk in enr.get("cross_links", []):
                    tv = lk["target_vol"]
                    tn = int(lk["target_n"])
                    meta = cat_map.get((tv, tn))
                    if not meta:
                        continue
                    resolved_links.append(
                        {
                            "target_vol": tv,
                            "target_vol_name": meta["vol_name"],
                            "target_subject": meta["subject"],
                            "target_n": tn,
                            "target_page": meta["page"],
                            "target_title": meta["title"],
                            "target_enriched": tv in enrich_by_vol and tn in enrich_by_vol[tv],
                            "bridge_topic": lk["bridge_topic"].strip(),
                            "reason": lk["reason"].strip(),
                        }
                    )

                guide = enr["guide"]
                modern_science = enr["modern_science"]
                kids_raw = enr["kids_edition"]
                kids_paras = [str(p).strip() for p in kids_raw["paras"]]
                kids_edition = {
                    "intro": str(kids_raw["intro"]).strip(),
                    "intro_py": paragraph_pinyin(str(kids_raw["intro"]).strip()),
                    "paras": kids_paras,
                    "paras_py": [paragraph_pinyin(p) for p in kids_paras],
                    "fun_question": str(kids_raw["fun_question"]).strip(),
                }
                title_py = paragraph_pinyin(title)
                paras_py = [paragraph_pinyin(p) for p in paras]
                enriched_flag = True
                total_enriched += 1
            else:
                author = (art.get("author") or "").strip()
                title = art["title"].strip()
                resolved_links = []
                guide = None
                modern_science = None
                kids_edition = None
                title_py = paragraph_pinyin(title)
                # Compute clean pinyin for base volumes too so toggle works across all 14 volumes!
                paras_py = [paragraph_pinyin(p) for p in paras]
                enriched_flag = False

            built_art = {
                "n": n,
                "title": title,
                "title_py": title_py,
                "raw_title": art.get("raw_title", title),
                "page": art["page"],
                "end_page": art["end_page"],
                "author": author,
                "enriched": enriched_flag,
                "paras": paras,
                "paras_py": paras_py,
                "illustrations": illustrations,
                "guide": guide,
                "cross_links": resolved_links,
                "modern_science": modern_science,
                "kids_edition": kids_edition,
                "proof_notes": proof_notes,
                "char_count": sum(len(p) for p in paras),
            }
            built_articles.append(built_art)

            lvl = guide["reading_level"] if guide else ""
            ms_status = modern_science["status"] if modern_science else ""
            toc_compact.append([n, title, art["page"], 1 if enriched_flag else 0, lvl, ms_status])

            # Compact search entry
            concepts_str = " ".join(guide["concepts"]) if guide else ""
            summary_str = guide["summary"] if guide else (paras[0][:70] if paras else "")
            body_snippet = "".join(paras)[:260] if enriched_flag else ""
            search_entries.append(
                {
                    "v": vol_code,
                    "vn": vol["vol_name"],
                    "n": n,
                    "p": art["page"],
                    "t": title,
                    "c": concepts_str,
                    "s": summary_str,
                    "b": body_snippet,
                    "e": 1 if enriched_flag else 0,
                    "lvl": lvl,
                    "ms": ms_status,
                }
            )

        total_articles += len(built_articles)
        total_pages += int(vol["total_pages"])

        built_vol = {
            "vol_code": vol_code,
            "vol_name": vol["vol_name"],
            "subject": vol["subject"],
            "pdf_file": vol["pdf_file"],
            "pdf_offset": vol["pdf_offset"],
            "total_pages": vol["total_pages"],
            "article_count": len(built_articles),
            "enriched": is_vol_enriched,
            "enriched_count": sum(1 for a in built_articles if a["enriched"]),
            "has_scans": has_scans,
            "cover": f"assets/covers/{vol_code}.jpg",
            "articles": built_articles,
        }

        # Save JSON for exporters & tests
        (BUILT_DIR / f"{vol_code}.json").write_text(
            json.dumps(built_vol, ensure_ascii=False), encoding="utf-8"
        )
        # Save JS bundle for offline file:// and http:// Web reader
        js_payload = f'window.SWHY_VOL=window.SWHY_VOL||{{}};window.SWHY_VOL[{json.dumps(vol_code, ensure_ascii=False)}]={json.dumps(built_vol, ensure_ascii=False)};\n'
        (WEB_VOLS_DIR / f"{vol_code}.js").write_text(js_payload, encoding="utf-8")

        manifest_vols.append(
            {
                "vol_code": vol_code,
                "vol_name": vol["vol_name"],
                "subject": vol["subject"],
                "pdf_file": vol["pdf_file"],
                "pdf_offset": vol["pdf_offset"],
                "total_pages": vol["total_pages"],
                "article_count": len(built_articles),
                "enriched": is_vol_enriched,
                "enriched_count": sum(1 for a in built_articles if a["enriched"]),
                "has_scans": has_scans,
                "cover": f"assets/covers/{vol_code}.jpg",
            }
        )
        catalog_for_web[vol_code] = {
            "vol_name": vol["vol_name"],
            "subject": vol["subject"],
            "total_pages": vol["total_pages"],
            "enriched": is_vol_enriched,
            "toc": toc_compact,
        }

    stamp = hashlib.sha1(json.dumps(manifest_vols, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    manifest = {
        "edition": "1980年版（第四版·全14册）",
        "stamp": stamp,
        "default_vol": "动物_1",
        "default_article": 22,
        "stats": {
            "volumes": len(manifest_vols),
            "total_articles": total_articles,
            "enriched_articles": total_enriched,
            "total_pages": total_pages,
        },
        "volumes": manifest_vols,
    }

    (WEB_DATA_DIR / "manifest.js").write_text(
        f"window.SWHY_MANIFEST={json.dumps(manifest, ensure_ascii=False)};\n", encoding="utf-8"
    )
    (WEB_DATA_DIR / "catalog.js").write_text(
        f"window.SWHY_CATALOG={json.dumps(catalog_for_web, ensure_ascii=False)};\n", encoding="utf-8"
    )
    (WEB_DATA_DIR / "search_index.js").write_text(
        f"window.SWHY_SEARCH={json.dumps(search_entries, ensure_ascii=False)};\n", encoding="utf-8"
    )
    print(
        f"Built {len(manifest_vols)} volumes: {total_articles} total articles, "
        f"{total_enriched} fully enriched, {total_pages} pages (stamp={stamp})."
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Merge enrichments and build offline Web + JSON datasets")
    ap.add_argument(
        "--merge-vol",
        action="append",
        default=None,
        help="Volume(s) whose work/enriched_<vol>/batch_*.json to merge into enrichments/<vol>.json (repeatable)",
    )
    ap.add_argument("--no-merge", action="store_true", help="Use existing enrichments/*.json without merging batches")
    args = ap.parse_args()
    vols = [] if args.no_merge else (args.merge_vol or [])
    build_all(vols)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
