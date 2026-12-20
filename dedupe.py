#!/usr/bin/env python3
"""Cross-source deduplication for Berlin commercial listings (stdlib only).

Brokers and state landlords sometimes cross-post the same space on portals
(e.g. WBM linking to ImmoScout or a broker also posting on Kleinanzeigen).
Two listings are merged when:
  - distance <= 38 m
  - area_sqm within ±7% (both present)
  - monthly rent or eur_per_sqm within ±10% (if both present)

When merged, commission-free direct landlord sources take priority as primary
URL, while all seen portals are preserved in `listing["sources"]`.
"""
from __future__ import annotations

import math

from sources.common import LANDLORDS, is_landlord


def _dist_m(a: dict, b: dict) -> float | None:
    if a.get("lat") is None or a.get("lon") is None or b.get("lat") is None or b.get("lon") is None:
        return None
    dy = (a["lat"] - b["lat"]) * 111_320.0
    dx = (a["lon"] - b["lon"]) * 111_320.0 * math.cos(math.radians((a["lat"] + b["lat"]) / 2.0))
    return math.hypot(dx, dy)


def _close_pct(x: float | None, y: float | None, tol: float) -> bool:
    if x is None or y is None or max(abs(x), abs(y)) == 0:
        return False
    return abs(x - y) / max(abs(x), abs(y)) <= tol


def _source_entry(l: dict) -> dict:
    prov = l.get("source") or "kleinanzeigen"
    lbl = l.get("source_label") or {"kleinanzeigen": "Kleinanzeigen", **LANDLORDS}.get(prov, prov.title())
    return {
        "provider": prov,
        "label": lbl,
        "url": l.get("url", ""),
        "commission_free": bool(l.get("commission_free")),
    }


def is_duplicate(a: dict, b: dict) -> bool:
    if a["id"] == b["id"]:
        return True
    # A landlord lists each unit once: similar units in one building are separate offers.
    if is_landlord(a) and a.get("source") == b.get("source"):
        return False
    d = _dist_m(a, b)
    if d is None or d > 38.0:
        return False
    if not _close_pct(a.get("area_sqm"), b.get("area_sqm"), 0.07):
        return False
    # If both have eur_per_sqm or price_eur, require close match; if one lacks price, area+38m is enough
    if a.get("eur_per_sqm") is not None and b.get("eur_per_sqm") is not None:
        return _close_pct(a["eur_per_sqm"], b["eur_per_sqm"], 0.10)
    return True


def merge_listings(items: list[dict]) -> list[dict]:
    """Deduplicate normalized listings, preferring commission-free landlord records."""
    # Sort so commission-free state landlords come first and win as canonical record
    ordered = sorted(
        items,
        key=lambda l: (
            0 if is_landlord(l) else 1,
            0 if l.get("commission_free") else 1,
            l.get("id", ""),
        ),
    )
    kept: list[dict] = []
    for cand in ordered:
        cand.setdefault("source", "kleinanzeigen")
        cand_src = _source_entry(cand)
        matched = None
        for existing in kept:
            if is_duplicate(existing, cand):
                matched = existing
                break
        if matched is None:
            cand["sources"] = cand.get("sources") or [cand_src]
            kept.append(cand)
        else:
            srcs = matched.setdefault("sources", [_source_entry(matched)])
            if not any(s["url"] == cand_src["url"] for s in srcs):
                srcs.append(cand_src)
            if not matched.get("image") and cand.get("image"):
                matched["image"] = cand["image"]
            if len(cand.get("description") or "") > len(matched.get("description") or ""):
                matched["description"] = cand["description"]
    return kept
