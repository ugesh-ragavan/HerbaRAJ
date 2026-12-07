"""Catalog-driven product parser extracting structured cards from indexed Artifacts + KB."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from herbaraj.data.database import DEFAULT_DB_PATH, get_connection, init_db
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.loader import seed_products_if_empty

CATEGORY_ORDER = [
    "All",
    "Core Nutrition",
    "Healthy Weight",
    "Protein & Snacks",
    "Digestive Health",
    "Heart Health",
    "Sleep & Immune",
    "Sports & Fitness",
    "Energy & Hydration",
    "Skin & Body Care",
]

# Catalog seeds map verified product names + page ranges to search hints inside artifact_chunks.
# Every displayed description/excerpt comes from the indexed document pages or editable KB;
# nothing is fabricated if a page is absent from the local database.
_CATALOG_SEED_SPECS: List[Tuple[str, str, Tuple[int, int], List[str]]] = [
    ("Formula 1 Healthy Meal Nutritional Shake Mix", "Core Nutrition", (8, 11), ["Formula 1", "CORE NUTRITION", "glycemic"]),
    ("Total Control", "Healthy Weight", (11, 14), ["Total Control", "caffeine", "metabolism"]),
    ("Protein Drink Mix", "Protein & Snacks", (16, 17), ["Protein Drink Mix", "15 g of soy protein"]),
    ("Beverage Mix", "Protein & Snacks", (18, 18), ["Beverage Mix", "Peach Mango", "Wild Berry"]),
    ("Roasted Soy Nuts", "Protein & Snacks", (18, 18), ["Roasted Soy Nuts", "9 g of protein"]),
    ("Protein Bar", "Protein & Snacks", (19, 19), ["Protein Bar", "12 g of protein"]),
    ("Formula 1 + PDM On The Go", "Healthy Weight", (20, 21), ["Formula 1 + PDM On The Go", "Cookies"]),
    ("Simply Probiotic", "Digestive Health", (22, 23), ["Simply Probiotic", "GanedenBC30"]),
    ("Herbal Aloe Concentrate / Powder", "Digestive Health", (24, 25), ["Herbal Aloe", "Powder", "Ready-to-Drink"]),
    ("Active Fiber Complex", "Digestive Health", (26, 26), ["Active Fiber Complex", "5 g of balanced"]),
    ("21-Day Herbal Balancing Program", "Digestive Health", (27, 27), ["21-Day Herbal", "Balancing Program"]),
    ("Core Complex", "Heart Health", (28, 30), ["Core Complex", "Plant Sterols"]),
    ("Herbalifeline", "Heart Health", (5, 30), ["Herbalifeline", "Omega-3"]),
    ("Tri-Shield", "Heart Health", (5, 30), ["Tri-Shield"]),
    ("CoQ10 Plus", "Heart Health", (5, 30), ["CoQ10 Plus"]),
    ("Schizandra Plus", "Sleep & Immune", (34, 36), ["Schizandra Plus", "antioxidant"]),
    ("Kids Shake", "Core Nutrition", (37, 37), ["Kids Shake", "Essential Nutrition"]),
    ("Herbalife SKIN Collagen Beauty Booster", "Skin & Body Care", (39, 55), ["Collagen Beauty Booster", "Verisol"]),
    ("Herbalife24 Sports Nutrition", "Sports & Fitness", (40, 44), ["Herbalife24", "Rebuild", "CR7", "Hydrate", "Prolong"]),
    ("Herbal Tea Concentrate & Green Tea", "Energy & Hydration", (45, 47), ["Green Tea", "Herbal Tea", "caffeine"]),
    ("Herbalife SKIN Regimen", "Skin & Body Care", (48, 54), ["Soothing Aloe Cleanser", "Purifying Mint Clay Mask", "Daily Glow"]),
    ("Herbal Aloe Bath & Hair Care", "Skin & Body Care", (58, 59), ["Strengthening Shampoo", "Strengthening Conditioner", "Soothing"]),
]

_DISCLAIMER_NOISE = re.compile(
    r"\*?These statements have not been evaluated by the Food and Drug Administration\.|"
    r"This product is not intended to diagnose, treat, cure or prevent any disease\.",
    re.IGNORECASE,
)


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _infer_category(page_num: int, text: str) -> str:
    low = (text or "").lower()
    if 8 <= page_num <= 9 or "core nutrition" in low or "kids shake" in low:
        return "Core Nutrition"
    if 10 <= page_num <= 15 or "weight loss" in low or "weight" in low and "program" in low:
        return "Healthy Weight"
    if 16 <= page_num <= 21 or "protein drink mix" in low or "protein bar" in low or "soy nuts" in low:
        return "Protein & Snacks"
    if 22 <= page_num <= 27 or "digestive health" in low or "probiotic" in low or "fiber complex" in low:
        return "Digestive Health"
    if 28 <= page_num <= 30 or "heart health" in low or "cholesterol" in low or "coq10" in low:
        return "Heart Health"
    if 31 <= page_num <= 38 or "sleep" in low or "immune" in low or "schizandra" in low or "healthy aging" in low:
        return "Sleep & Immune"
    if 40 <= page_num <= 44 or "sports" in low or "fitness" in low or "herbalife24" in low:
        return "Sports & Fitness"
    if 45 <= page_num <= 47 or "hydration" in low or "green tea" in low or "energy" in low:
        return "Energy & Hydration"
    if 48 <= page_num <= 59 or "skin" in low or "shampoo" in low or "bath and body" in low:
        return "Skin & Body Care"
    return "Core Nutrition"


def _clean_excerpt_lines(text: str) -> List[str]:
    lines: List[str] = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or s.isdigit():
            continue
        if _DISCLAIMER_NOISE.search(s):
            continue
        lines.append(s)
    return lines


def _extract_matching_lines(text: str, keywords: Tuple[str, ...], max_lines: int = 4) -> str:
    hits: List[str] = []
    for line in _clean_excerpt_lines(text):
        low = line.lower()
        if any(k in low for k in keywords):
            if line not in hits:
                hits.append(line)
            if len(hits) >= max_lines:
                break
    return " | ".join(hits)


def _extract_product_summary(text: str, name: str) -> Tuple[str, str]:
    lines = _clean_excerpt_lines(text)
    if not lines:
        return "", ""
    # Skip repeated page category headers and pick concise benefit/body lines
    filtered = [
        ln for ln in lines
        if len(ln) > 12 and not ln.lower().startswith(("specialized nutrition |", "healthy weight |", "skin and hair care |"))
    ]
    if not filtered:
        filtered = lines
    # Try anchoring around the product name if present
    anchor = 0
    low_name = name.lower().split()[0]
    for idx, ln in enumerate(filtered):
        if low_name in ln.lower():
            anchor = idx
            break
    window = filtered[anchor: anchor + 8] if anchor < len(filtered) else filtered[:8]
    short_desc = " ".join(window[:2])[:260].strip()
    detail_desc = "\n".join(window[:7])[:900].strip()
    return short_desc, detail_desc


def _extract_catalog_entries_from_chunks(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    if not path.exists():
        return []
    init_db(path)
    with get_connection(path) as conn:
        rows = conn.execute(
            "SELECT filename, page_number, heading, content FROM artifact_chunks "
            "ORDER BY CASE WHEN filename='Herbalife Product Catalog.pdf' THEN 0 ELSE 1 END, filename, page_number"
        ).fetchall()

    if not rows:
        return []

    by_page: Dict[int, List[Any]] = {}
    for row in rows:
        if row["filename"] == "Herbalife Product Catalog.pdf":
            by_page.setdefault(int(row["page_number"]), []).append(row)

    entries: List[Dict[str, Any]] = []
    seen_keys = set()

    for name, category, (p_start, p_end), hints in _CATALOG_SEED_SPECS:
        matched_rows: List[Any] = []
        for p in range(p_start, p_end + 1):
            for r in by_page.get(p, []):
                txt = (r["content"] or "")
                if any(h.lower() in txt.lower() for h in hints):
                    matched_rows.append(r)
        if not matched_rows:
            continue

        primary = matched_rows[0]
        combined_text = "\n".join(r["content"] for r in matched_rows[:2])
        pages = sorted({int(r["page_number"]) for r in matched_rows})
        page_label = ", ".join(str(p) for p in pages)
        source_ref = f"{primary['filename']}, page {page_label}"

        short_desc, detail_desc = _extract_product_summary(combined_text, name)
        nutrition_bits = _extract_matching_lines(
            combined_text,
            ("protein", "calorie", "fiber", "carb", "caffeine", "vitamin", "mineral", "mg", "g of ", "kcal"),
            max_lines=4,
        )
        ingredients_bits = _extract_matching_lines(
            combined_text,
            ("soy", "aloe", "probiotic", "ganeden", "tea", "sterol", "coq10", "collagen", "verisol", "salicylic", "garlic", "omega", "milk thistle"),
            max_lines=4,
        )
        usage_bits = _extract_matching_lines(
            combined_text,
            ("mix", "scoop", "blend", "once a day", "twice a day", "serving", "enjoy", "consume", "add to", "hot or cold", "step "),
            max_lines=4,
        )
        warning_bits = _extract_matching_lines(
            combined_text,
            ("not intended to diagnose", "see product packaging", "caffeine", "allergen", "warnings", "sensitivity"),
            max_lines=3,
        )

        key = _norm_key(name)
        seen_keys.add(key)
        entries.append({
            "id": f"catalog:{key.replace(' ', '-')}",
            "kb_id": None,
            "name": name,
            "category": category or _infer_category(int(primary["page_number"]), combined_text),
            "short_description": short_desc or f"Catalog entry from {source_ref}",
            "detailed_description": detail_desc,
            "nutrition_highlights": nutrition_bits or "Not specified on extracted catalog page; check official label.",
            "ingredients": ingredients_bits or "Check full ingredient panel on official product packaging.",
            "usage_guidance": usage_bits or "Use as directed on product label or with coach guidance.",
            "preparation": usage_bits or "",
            "allergen_information": warning_bits or "Verify allergen & caffeine notes on official product packaging.",
            "storage_information": "Check product label for storage instructions.",
            "source_reference": source_ref,
            "filename": primary["filename"],
            "page_number": pages[0],
            "is_editable_kb": False,
            "raw_excerpt": combined_text[:1200],
        })

    # Discover any additional SKU-numbered sections in Herbalife Product Catalog.pdf not in seed list
    sku_pat = re.compile(r"#\d{4}")
    for p in sorted(by_page.keys()):
        if p < 8 or p > 59:
            continue
        for r in by_page[p]:
            txt = r["content"] or ""
            if not sku_pat.search(txt):
                continue
            heading = (r["heading"] or "").strip()
            if not heading or len(heading) < 4 or len(heading) > 48 or heading.startswith("*"):
                continue
            if heading.endswith((",", ".", "!", "?", ":")) or "|" in heading:
                continue
            h_key = _norm_key(heading)
            if not h_key or h_key in seen_keys:
                continue
            # Avoid noisy generic/editorial headings
            if any(
                bad in h_key
                for bad in (
                    "results applicable",
                    "clinical",
                    "these statements",
                    "what you ll need",
                    "find the right",
                    "set your goal",
                    "eating right",
                    "protein based snack",
                    "essential nutrients",
                    "tube",
                    "tablet",
                    "ml",
                    "pack",
                    "story",
                    "success",
                    "day results",
                    "healthy aging",
                    "boosts the",
                    "specialized nutrition",
                )
            ):
                continue
            if any(h_key in k or k in h_key for k in seen_keys):
                continue
            seen_keys.add(h_key)
            short_desc, detail_desc = _extract_product_summary(txt, heading)
            entries.append({
                "id": f"catalog:p{p}-{h_key.replace(' ', '-')[:32]}",
                "kb_id": None,
                "name": heading,
                "category": _infer_category(p, txt),
                "short_description": short_desc or f"Catalog highlight ({r['filename']}, page {p})",
                "detailed_description": detail_desc or txt[:700],
                "nutrition_highlights": _extract_matching_lines(txt, ("protein", "calorie", "fiber", "carb", "caffeine", "vitamin", "mg", "g "), 3) or "Not specified on page; verify label.",
                "ingredients": _extract_matching_lines(txt, ("soy", "aloe", "tea", "protein", "botanical", "extract"), 3) or "Verify product packaging.",
                "usage_guidance": _extract_matching_lines(txt, ("mix", "scoop", "serving", "use", "apply", "consume"), 3) or "Use as directed on packaging.",
                "preparation": "",
                "allergen_information": "Check official packaging for allergens, warnings, and ingredient notes.",
                "storage_information": "Check official packaging.",
                "source_reference": f"{r['filename']}, page {p}",
                "filename": r["filename"],
                "page_number": p,
                "is_editable_kb": False,
                "raw_excerpt": txt[:1000],
            })

    return entries


def list_catalog_products(
    repo: Optional[HerbaRepository] = None,
    category: str = "All",
    query: str = "",
) -> List[Dict[str, Any]]:
    """Return merged structured product cards from editable KB + Artifacts catalog PDFs."""
    r = repo or HerbaRepository()
    seed_products_if_empty(r)
    kb_items = r.list_products()
    catalog_entries = _extract_catalog_entries_from_chunks(r.db_path)

    merged: List[Dict[str, Any]] = []
    by_norm: Dict[str, int] = {}

    for p in kb_items:
        norm = _norm_key(p.name)
        card = {
            "id": f"kb:{p.id}",
            "kb_id": p.id,
            "name": p.name,
            "category": p.category or "Core Nutrition",
            "short_description": p.short_description or "",
            "detailed_description": p.detailed_description or p.short_description or "",
            "nutrition_highlights": p.preparation or p.short_description or "See product label.",
            "ingredients": p.ingredients or "Not recorded in local KB.",
            "usage_guidance": p.usage_guidance or "Not recorded in local KB.",
            "preparation": p.preparation or "",
            "allergen_information": p.allergen_information or "Verify official label.",
            "storage_information": p.storage_information or "",
            "source_reference": p.source_reference or "Editable Product KB",
            "filename": "",
            "page_number": None,
            "is_editable_kb": True,
            "kb_product": p,
            "raw_excerpt": "",
        }
        by_norm[norm] = len(merged)
        merged.append(card)

    for cat_entry in catalog_entries:
        c_norm = _norm_key(cat_entry["name"])
        matched_idx: Optional[int] = None
        for kb_norm, idx in by_norm.items():
            if kb_norm == c_norm or kb_norm in c_norm or c_norm in kb_norm:
                matched_idx = idx
                break
        if matched_idx is not None:
            existing = merged[matched_idx]
            if not existing.get("filename") and cat_entry.get("filename"):
                existing["filename"] = cat_entry["filename"]
                existing["page_number"] = cat_entry["page_number"]
                existing["raw_excerpt"] = cat_entry.get("raw_excerpt", "")
                if cat_entry["source_reference"] not in existing["source_reference"]:
                    existing["source_reference"] = f"{existing['source_reference']} | {cat_entry['source_reference']}"
        else:
            merged.append(cat_entry)

    cat_filter = (category or "All").strip().lower()
    q_filter = (query or "").strip().lower()
    filtered: List[Dict[str, Any]] = []
    for item in merged:
        if cat_filter and cat_filter != "all":
            if item["category"].lower() != cat_filter and cat_filter not in item["category"].lower():
                continue
        if q_filter:
            hay = " ".join([
                item.get("name", ""),
                item.get("category", ""),
                item.get("short_description", ""),
                item.get("detailed_description", ""),
                item.get("ingredients", ""),
                item.get("usage_guidance", ""),
                item.get("source_reference", ""),
            ]).lower()
            if q_filter not in hay:
                continue
        filtered.append(item)

    filtered.sort(key=lambda x: (0 if x.get("is_editable_kb") else 1, x.get("page_number") or 999, x.get("name", "")))
    return filtered


def list_catalog_categories(items: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """Return ordered category chips relevant to current product list."""
    if not items:
        return list(CATEGORY_ORDER)
    present = {item.get("category", "") for item in items if item.get("category")}
    ordered = ["All"] + [c for c in CATEGORY_ORDER[1:] if c in present]
    for c in sorted(present):
        if c not in ordered:
            ordered.append(c)
    return ordered


def format_catalog_card_detail(entry: Dict[str, Any], audience: str = "coach") -> str:
    """Format a structured, grounded product briefing for Coach or Customer."""
    if not entry:
        return "Select a product card to view verified details."
    name = entry.get("name", "Product")
    cat = entry.get("category", "General")
    src = entry.get("source_reference", "Local Product Knowledge")
    desc = entry.get("detailed_description") or entry.get("short_description") or "No summary extracted."
    nutr = entry.get("nutrition_highlights") or "Check official nutrition facts panel."
    ing = entry.get("ingredients") or "Check official product label."
    use = entry.get("usage_guidance") or "Use as directed on label."
    prep = entry.get("preparation") or ""
    allergens = entry.get("allergen_information") or "Verify product packaging."

    if audience == "customer":
        lines = [
            f"Product Overview for Customer — {name} ({cat})",
            "",
            entry.get("short_description") or desc,
            "",
            f"Nutrition Highlights: {nutr}",
        ]
        if prep:
            lines.append(f"How to Prepare: {prep}")
        lines.extend([
            f"Daily Usage Tip: {use}",
            f"Important Label & Allergen Note: {allergens}",
            "",
            "Disclaimer: General wellness nutrition information only — not intended to diagnose, treat, cure, or prevent any disease. Always follow official packaging instructions.",
        ])
        return "\n".join(lines)

    lines = [
        f"[Grounded Reference: {src}]",
        f"{name}  |  Category: {cat}",
        "",
        "Overview & Benefits:",
        desc,
        "",
        f"Nutrition / Key Figures: {nutr}",
        f"Key Ingredients Mentioned: {ing}",
        f"Preparation & Usage: {prep + ' — ' if prep and prep != use else ''}{use}",
        f"Warnings / Allergens / Notes: {allergens}",
    ]
    if entry.get("storage_information"):
        lines.append(f"Storage: {entry['storage_information']}")
    return "\n".join(lines)
