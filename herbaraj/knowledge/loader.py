"""Product knowledge loader, grounded artifact retrieval, and comparison."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from herbaraj.data.models import Product
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.artifacts_indexer import search_artifacts

DEFAULT_PRODUCTS_JSON = Path(__file__).resolve().parent / "products.json"


def seed_products_if_empty(repo: HerbaRepository, json_path: Optional[Path] = None) -> int:
    """Seed the SQLite products table from products.json if it is currently empty."""
    if repo.list_products():
        return 0
    path = Path(json_path) if json_path else DEFAULT_PRODUCTS_JSON
    if not path.exists():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    count = 0
    for item in data:
        repo.upsert_product(Product(
            name=item.get("name", ""),
            category=item.get("category", ""),
            short_description=item.get("short_description", ""),
            detailed_description=item.get("detailed_description", ""),
            ingredients=item.get("ingredients", ""),
            preparation=item.get("preparation", ""),
            usage_guidance=item.get("usage_guidance", ""),
            allergen_information=item.get("allergen_information", ""),
            storage_information=item.get("storage_information", ""),
            faqs=item.get("faqs", []),
            source_reference=item.get("source_reference", ""),
            last_reviewed_at=item.get("last_reviewed_at", ""),
        ))
        count += 1
    return count


def format_product_explanation(product: Optional[Product], style: str = "customer") -> str:
    """Format a verified, non-medical product explanation. Never invents missing fields."""
    if not product:
        return (
            "I don't have verified information about that product detail. "
            "Please check the approved product information or the official product label before sharing it with a customer."
        )

    def _val(text: str) -> str:
        return text.strip() if text and text.strip() else "Not recorded in the verified knowledge base."

    if style.lower() == "coach":
        lines = [
            f"[From approved document / KB] {product.name} ({product.category or 'Uncategorized'})",
            f"Summary: {_val(product.detailed_description or product.short_description)}",
            f"Ingredients: {_val(product.ingredients)}",
            f"Preparation: {_val(product.preparation)}",
            f"Usage Guidance: {_val(product.usage_guidance)}",
            f"Allergens / Limitations: {_val(product.allergen_information)}",
            f"Storage: {_val(product.storage_information)}",
            f"Source: {_val(product.source_reference)} (Reviewed: {product.last_reviewed_at or 'N/A'})",
        ]
        return "\n".join(lines)

    lines = [
        f"{product.name}",
        _val(product.short_description or product.detailed_description),
        "",
        f"How to prepare: {_val(product.preparation)}",
        f"How to enjoy: {_val(product.usage_guidance)}",
        f"Allergen note: {_val(product.allergen_information)}",
    ]
    return "\n".join(lines)


def search_grounded_product_knowledge(
    query: str,
    repo: Optional[HerbaRepository] = None,
    limit: int = 5,
) -> Dict[str, Any]:
    """Search both the Artifacts FTS5 index (with exact page numbers) and the editable products KB."""
    r = repo or HerbaRepository()
    seed_products_if_empty(r)
    db_path = r.db_path

    artifact_hits = search_artifacts(query, limit=limit, db_path=db_path)
    kb_hits = r.list_products(query)

    citations = [f"{h['filename']}, page {h['page_number']}" for h in artifact_hits]
    passages = [
        {
            "label": "From approved document",
            "source": f"{h['filename']}, page {h['page_number']}",
            "heading": h.get("heading", ""),
            "excerpt": h["content"][:900],
        }
        for h in artifact_hits
    ]

    return {
        "query": query,
        "artifact_hits": passages,
        "kb_products": kb_hits,
        "citations": citations,
        "found": bool(passages or kb_hits),
    }


def compare_products_from_sources(
    product_a: str,
    product_b: str,
    repo: Optional[HerbaRepository] = None,
) -> Dict[str, Any]:
    """Compare two products strictly from indexed Artifacts & KB sources."""
    r = repo or HerbaRepository()
    res_a = search_grounded_product_knowledge(product_a, r, limit=3)
    res_b = search_grounded_product_knowledge(product_b, r, limit=3)

    if not res_a["found"] or not res_b["found"]:
        missing = []
        if not res_a["found"]:
            missing.append(product_a)
        if not res_b["found"]:
            missing.append(product_b)
        return {
            "status": "unverified",
            "summary": (
                f"Cannot complete a verified comparison because source information is missing for: "
                f"{', '.join(missing)}. Check the Artifacts catalog or add the product details."
            ),
            "citations": res_a["citations"] + res_b["citations"],
        }

    return {
        "status": "done",
        "product_a": {"name": product_a, "sources": res_a["artifact_hits"], "kb": res_a["kb_products"]},
        "product_b": {"name": product_b, "sources": res_b["artifact_hits"], "kb": res_b["kb_products"]},
        "citations": list(dict.fromkeys(res_a["citations"] + res_b["citations"])),
    }
