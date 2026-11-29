#!/usr/bin/env python3
"""Universal 4-pillar Founder Decision Engine across all 14 business uses.

Rates every commercial listing for any chosen business concept (Café, Fitness
Studio, CrossFit, Yoga/Pilates, Restaurant, Retail Shop, Medical Practice, etc.)
on four simple, founder-friendly dimensions (0–100):
  1. neighborhood  — Kiez demand, resident density, purchasing power & transit
  2. style_fit     — How well the Kiez's Style / Vibe matches this business
  3. competition   — Direct sub-sector rivals & per-capita white-space gap
  4. capability    — Space category, floor, m² sweet spot, ALKIS building type,
                     zoning compatibility, commission-free status & rent fairness
"""
from __future__ import annotations

import cafe_decision


USE_PROFILES: dict[str, dict] = {
    "cafe": {
        "label": "Café / Bäckerei",
        "ideal_sqm": (35, 160),
        "ok_sqm": (18, 250),
        "needs_ground": True,
        "res_above_penalty": 6,
        "good_cats": {"retail_gastro"},
        "bad_cats": {"industrial": -36, "office": -24},
        "comp_kind": "cafe",
        "break_even": {"unit": "Kaffees/Tag", "ticket": 4.2, "period": "day", "hint": "Ø 4,20 € Bon nur für Kaltmiete"},
    },
    "restaurant": {
        "label": "Restaurant / Bistro",
        "ideal_sqm": (65, 280),
        "ok_sqm": (40, 420),
        "needs_ground": True,
        "res_above_penalty": 12,
        "good_cats": {"retail_gastro"},
        "bad_cats": {"industrial": -34, "office": -26},
        "comp_kind": "gastro",
        "break_even": {"unit": "Gäste/Tag", "ticket": 24.0, "period": "day", "hint": "Ø 24 € Umsatz/Gast nur für Kaltmiete"},
    },
    "bar": {
        "label": "Bar / Weinbar",
        "ideal_sqm": (45, 220),
        "ok_sqm": (30, 320),
        "needs_ground": True,
        "res_above_penalty": 20,
        "good_cats": {"retail_gastro"},
        "bad_cats": {"industrial": -20, "office": -28},
        "comp_kind": "gastro",
        "break_even": {"unit": "Gäste/Abend", "ticket": 14.0, "period": "day", "hint": "Ø 14 € Bon nur für Kaltmiete"},
    },
    "fitness_studio": {
        "label": "Fitnessstudio",
        "ideal_sqm": (180, 950),
        "ok_sqm": (110, 1800),
        "needs_ground": False,
        "res_above_penalty": 14,
        "good_cats": {"retail_gastro", "industrial", "office"},
        "bad_cats": {},
        "comp_kind": "fitness",
        "break_even": {"unit": "Mitglieder", "ticket": 55.0, "period": "month", "hint": "Ø 55 €/Monat Beitrag nur für Kaltmiete"},
    },
    "gym_crossfit": {
        "label": "CrossFit / Kraft-Gym",
        "ideal_sqm": (200, 1200),
        "ok_sqm": (120, 2200),
        "needs_ground": True,
        "res_above_penalty": 26,
        "good_cats": {"industrial", "retail_gastro"},
        "bad_cats": {"office": -20},
        "comp_kind": "fitness",
        "break_even": {"unit": "Mitglieder", "ticket": 115.0, "period": "month", "hint": "Ø 115 €/Monat Box-Beitrag nur für Kaltmiete"},
    },
    "yoga_pilates": {
        "label": "Yoga- / Pilates-Studio",
        "ideal_sqm": (65, 240),
        "ok_sqm": (40, 350),
        "needs_ground": False,
        "res_above_penalty": 0,
        "good_cats": {"retail_gastro", "office", "other"},
        "bad_cats": {"industrial": -20},
        "comp_kind": "fitness",
        "break_even": {"unit": "Mitglieder", "ticket": 95.0, "period": "month", "hint": "Ø 95 €/Monat Mitgliedschaft nur für Kaltmiete"},
    },
    "retail": {
        "label": "Laden / Boutique",
        "ideal_sqm": (30, 220),
        "ok_sqm": (16, 450),
        "needs_ground": True,
        "res_above_penalty": 0,
        "good_cats": {"retail_gastro"},
        "bad_cats": {"industrial": -34, "office": -24},
        "comp_kind": "retail_synergy",
        "break_even": {"unit": "Verkäufe/Tag", "ticket": 38.0, "period": "day", "hint": "Ø 38 € Warenkorb nur für Kaltmiete"},
    },
    "medical_practice": {
        "label": "Arzt- / Heilpraxis",
        "ideal_sqm": (70, 280),
        "ok_sqm": (40, 450),
        "needs_ground": False,
        "res_above_penalty": 0,
        "good_cats": {"office", "retail_gastro"},
        "bad_cats": {"industrial": -36},
        "comp_kind": "low_sensitivity",
        "break_even": {"unit": "Patienten/Tag", "ticket": 65.0, "period": "day", "hint": "Ø 65 € Honorar nur für Kaltmiete"},
    },
    "physiotherapy": {
        "label": "Physiotherapie",
        "ideal_sqm": (75, 300),
        "ok_sqm": (45, 450),
        "needs_ground": False,
        "res_above_penalty": 0,
        "good_cats": {"office", "retail_gastro"},
        "bad_cats": {"industrial": -30},
        "comp_kind": "fitness",
        "break_even": {"unit": "Termine/Tag", "ticket": 55.0, "period": "day", "hint": "Ø 55 € pro Behandlung nur für Kaltmiete"},
    },
    "beauty_salon": {
        "label": "Beauty / Friseur / Barber",
        "ideal_sqm": (30, 140),
        "ok_sqm": (18, 220),
        "needs_ground": True,
        "res_above_penalty": 0,
        "good_cats": {"retail_gastro"},
        "bad_cats": {"industrial": -36, "office": -16},
        "comp_kind": "retail_synergy",
        "break_even": {"unit": "Termine/Tag", "ticket": 52.0, "period": "day", "hint": "Ø 52 € pro Termin nur für Kaltmiete"},
    },
    "office": {
        "label": "Büro / Agentur",
        "ideal_sqm": (50, 600),
        "ok_sqm": (20, 2500),
        "needs_ground": False,
        "res_above_penalty": 0,
        "good_cats": {"office", "other"},
        "bad_cats": {"industrial": -18},
        "comp_kind": "low_sensitivity",
        "break_even": {"unit": "Arbeitsplätze", "ticket": 350.0, "period": "month", "hint": "Ø 350 € Mietkosten pro Platz/Monat"},
    },
    "warehouse_storage": {
        "label": "Lager / Logistik",
        "ideal_sqm": (100, 3000),
        "ok_sqm": (30, 10000),
        "needs_ground": True,
        "res_above_penalty": 20,
        "good_cats": {"industrial"},
        "bad_cats": {"office": -28, "retail_gastro": -12},
        "comp_kind": "low_sensitivity",
        "break_even": {"unit": "€/Tag Fixmiete", "ticket": 1.0, "period": "day", "hint": "Tägliche Kaltmietbelastung"},
    },
    "workshop": {
        "label": "Werkstatt / Manufaktur",
        "ideal_sqm": (60, 800),
        "ok_sqm": (25, 2500),
        "needs_ground": True,
        "res_above_penalty": 20,
        "good_cats": {"industrial", "other"},
        "bad_cats": {"office": -24},
        "comp_kind": "low_sensitivity",
        "break_even": {"unit": "Aufträge/Tag", "ticket": 85.0, "period": "day", "hint": "Ø 85 € Deckungsbeitrag nur für Kaltmiete"},
    },
    "childcare": {
        "label": "Kita / Kinderbetreuung",
        "ideal_sqm": (120, 450),
        "ok_sqm": (75, 700),
        "needs_ground": True,
        "res_above_penalty": 0,
        "good_cats": {"retail_gastro", "office", "other"},
        "bad_cats": {"industrial": -40},
        "comp_kind": "education",
        "break_even": {"unit": "Betreuungsplätze", "ticket": 180.0, "period": "month", "hint": "Mietanteil Ø 180 €/Platz/Monat"},
    },
}

VERDICT_CODE = {
    "recommended": "r",
    "worth_checking": "w",
    "challenging": "c",
    "unsuitable": "u",
}


def _clamp(v: float) -> int:
    return max(0, min(100, round(v)))


def _neighborhood_score(listing: dict, kiez: dict | None, use_id: str) -> int:
    nb = listing.get("nearby") or {}
    dist = listing.get("distances") or {}
    rail = nb.get("rail_stations", 0)
    tram = nb.get("tram_stops", 0)
    bus = nb.get("bus_stops", 0)
    retail = nb.get("retail", 0)
    supers = nb.get("supermarkets", 0)
    unis = nb.get("unis_colleges", 0)
    schools = nb.get("schools_kitas", 0)

    dens = (kiez or {}).get("density_per_km2") or 6000
    pp_raw = (kiez or {}).get("social_status_raw") or "mittel"
    trend_raw = (kiez or {}).get("trend_raw") or "stabil"
    has_center = bool((kiez or {}).get("center_name"))

    pp_pts = {"hoch": 22, "mittel": 16, "niedrig": 9, "sehr niedrig": 5}.get(pp_raw, 13)
    dens_pts = min(24.0, (dens / 16000.0) * 24.0)
    transit_pts = min(24.0, rail * 8.0 + tram * 2.2 + bus * 0.9)
    if dist.get("nearest_rail_m") is not None and dist["nearest_rail_m"] <= 280:
        transit_pts = min(28.0, transit_pts + 6.0)

    anchor_pts = min(18.0, retail * 0.22 + supers * 3.0 + unis * 3.5 + schools * 1.2)
    if listing.get("pedestrian_zone") and use_id in ("cafe", "restaurant", "retail", "beauty_salon"):
        anchor_pts += 8.0
    if has_center and use_id in ("cafe", "restaurant", "retail", "beauty_salon", "medical_practice"):
        anchor_pts += 5.0
    if trend_raw == "positiv":
        anchor_pts += 4.0

    # Industrial/storage cares mostly about access, not residential density
    if use_id in ("warehouse_storage", "workshop", "gym_crossfit"):
        return _clamp(38.0 + transit_pts * 1.2 + min(22.0, dens_pts * 0.6) + (8.0 if use_id == "gym_crossfit" and unis else 0.0))

    return _clamp(10.0 + pp_pts + dens_pts + transit_pts + anchor_pts)


def _competition_score(listing: dict, kiez: dict | None, comp_kind: str) -> tuple[int, str, int]:
    nb = listing.get("nearby") or {}
    dist = listing.get("distances") or {}
    pop = max(800, (kiez or {}).get("population") or 4000)

    if comp_kind == "cafe":
        n_cafes = nb.get("cafes", 0)
        c_word = "Café" if n_cafes == 1 else "Cafés"
        rivals = n_cafes + round(0.6 * nb.get("bakeries", 0))
        close = nb.get("cafes_150m", 0)
        per_5k = rivals / (pop / 5000.0)
        if rivals == 0:
            sc, lbl = (64, "Marktlücke (0 Cafés)") if pop >= 3000 else (48, "Wenig Frequenz")
        elif rivals <= 4 and close <= 1:
            sc, lbl = 88, f"Optimal ({n_cafes} {c_word})"
        elif rivals <= 9:
            sc, lbl = 72, f"Moderat ({n_cafes} {c_word})"
        elif rivals <= 15:
            sc, lbl = 50, f"Hoch ({n_cafes} {c_word})"
        else:
            sc, lbl = max(20, 46 - (rivals - 15) * 1.5), f"Übersättigt ({n_cafes} {c_word})"
        if close >= 4:
            sc -= 14
        if dist.get("nearest_cafe_m") is not None and dist["nearest_cafe_m"] < 45:
            sc -= 6
        if per_5k <= 2.2 and pop >= 4500:
            sc += 6
        return _clamp(sc), lbl, nb.get("cafes", 0) + nb.get("bakeries", 0)

    if comp_kind == "fitness":
        rivals = nb.get("fitness", 0)
        if rivals == 0:
            return 90, "Keine Studios in 400 m", 0
        if rivals <= 2:
            return 78, f"Wenig Konkurrenz ({rivals})", rivals
        if rivals <= 4:
            return 58, f"Spürbar ({rivals} Studios)", rivals
        return 38, f"Dicht ({rivals} Studios)", rivals

    if comp_kind == "gastro":
        rivals = nb.get("restaurants_bars", 0)
        if rivals == 0:
            return 54, "Kein Gastro-Cluster", 0
        if rivals <= 14:
            return 84, f"Gutes Umfeld ({rivals})", rivals
        if rivals <= 30:
            return 72, f"Belebter Kiez ({rivals})", rivals
        return 52, f"Sehr hohe Dichte ({rivals})", rivals

    if comp_kind == "retail_synergy":
        shops = nb.get("retail", 0)
        if shops >= 20:
            return 88, f"Starke Lauflage ({shops} Shops)", shops
        if shops >= 6:
            return 74, f"Solide ({shops} Shops)", shops
        return 52, "Einzellage", shops

    if comp_kind == "education":
        rivals = nb.get("schools_kitas", 0)
        return (82 if rivals <= 3 else 64), f"{rivals} Kitas/Schulen nah", rivals

    return 78, "Geringe Konkurrenz-Sensitivität", 0


def _capability_score(
    listing: dict,
    use_id: str,
    profile: dict,
    zoning_assess: dict | None,
    building: dict | None,
    benchmarks: dict,
    kiez: dict | None,
) -> tuple[int, dict]:
    sig = listing.get("signals") or {}
    cat = listing.get("space_category") or "other"
    floor = listing.get("floor_hint") or "unknown"
    area = listing.get("area_sqm")

    if use_id in ("cafe", "restaurant", "bar") and sig.get("no_gastro"):
        return 8, {"eps_vs_ref_pct": None, "breakeven_units": None}

    title_lc = (listing.get("title") or "").lower()
    if use_id != "warehouse_storage" and any(
        kw in title_lc
        for kw in ("stellplatz", "parkplatz", "tiefgarage", "standplatz", "promo-aktionen", "einzelgarage")
    ):
        return 14, {"eps_vs_ref_pct": None, "breakeven_units": None}

    score = 54.0
    if cat in profile["good_cats"]:
        score += 16
    elif cat in profile["bad_cats"]:
        score += profile["bad_cats"][cat]

    if profile["needs_ground"]:
        if floor == "ground":
            score += 12
        elif floor == "upper_or_basement":
            score -= 24
    else:
        if floor == "ground" or sig.get("barrier_free"):
            score += 8

    # Official ALKIS building type check
    bfn = ((building or {}).get("function") or "").lower()
    if bfn:
        if "wohngebäude" == bfn and profile["res_above_penalty"]:
            score -= profile["res_above_penalty"]
        elif any(k in bfn for k in ("geschäfts", "gewerbe", "industrie")) and use_id in ("gym_crossfit", "fitness_studio", "workshop", "warehouse_storage", "cafe", "restaurant"):
            score += 8

    # Use-specific signal boosts
    if use_id in ("cafe", "restaurant", "bar"):
        if sig.get("existing_gastro"):
            score += 12
        if sig.get("has_exhaust"):
            score += 7
        if sig.get("has_terrace"):
            score += 5
    if use_id in ("gym_crossfit", "fitness_studio") and sig.get("high_ceiling"):
        score += 10
    if use_id in ("medical_practice", "physiotherapy", "childcare") and sig.get("barrier_free"):
        score += 10
    if listing.get("commission_free") or sig.get("commission_free"):
        score += 5

    # Footprint fit
    lo_id, hi_id = profile["ideal_sqm"]
    lo_ok, hi_ok = profile["ok_sqm"]
    if area is not None:
        if lo_id <= area <= hi_id:
            score += 10
        elif lo_ok <= area <= hi_ok:
            score += 2
        else:
            score -= 15
    else:
        score -= 10 if lo_id >= 100 else 4

    # Zoning adjustment
    z_status = (zoning_assess or {}).get("status") or "insufficient_information"
    score += {
        "potentially_suitable": 10,
        "further_investigation_required": 0,
        "potential_change_of_use_required": -14,
        "insufficient_information": -4,
        "likely_unsuitable": -35,
    }.get(z_status, 0)

    # Rent fairness vs Kiez / District median
    eps = listing.get("eur_per_sqm")
    district = (listing.get("district") or "").strip()
    ref_eps = (
        (kiez or {}).get("median_eps")
        or (benchmarks.get(district) or {}).get("median_eps")
        or (benchmarks.get("_berlin") or {}).get("median_eps")
    )
    eps_vs_pct = None
    if eps is not None and ref_eps:
        eps_vs_pct = round(((eps - ref_eps) / ref_eps) * 100.0, 1)
        if eps_vs_pct <= -12:
            score += 8
        elif eps_vs_pct >= 30:
            score -= 10
        elif eps_vs_pct >= 15:
            score -= 4

    rent = cafe_decision.monthly_rent_of(listing)
    be_cfg = profile["break_even"]
    be_units = None
    if rent is not None and be_cfg["ticket"] > 0:
        if be_cfg["period"] == "day":
            be_units = max(1, round((rent / 30.0) / be_cfg["ticket"]))
        else:
            be_units = max(1, round(rent / be_cfg["ticket"]))

    return _clamp(score), {
        "eps_vs_ref_pct": eps_vs_pct,
        "ref_eps": ref_eps,
        "monthly_rent_eur": round(rent, 2) if rent is not None else None,
        "breakeven_units": be_units,
        "breakeven_unit_label": be_cfg["unit"],
        "breakeven_hint": be_cfg["hint"],
    }


def evaluate_for_use(
    use_id: str,
    listing: dict,
    zoning_assess: dict | None,
    kiez: dict | None,
    building: dict | None,
    benchmarks: dict,
) -> dict:
    """Return 4-pillar Founder Scorecard + plain-German guidance for (listing, use_id)."""
    profile = USE_PROFILES.get(use_id, USE_PROFILES["retail"])
    nb_score = _neighborhood_score(listing, kiez, use_id)
    vibe = (kiez or {}).get("vibe") or {}
    style_score = (vibe.get("fit") or {}).get(use_id, 68)
    comp_score, comp_label, rival_count = _competition_score(listing, kiez, profile["comp_kind"])
    cap_score, econ = _capability_score(listing, use_id, profile, zoning_assess, building, benchmarks, kiez)

    overall = _clamp(
        0.30 * nb_score
        + 0.20 * style_score
        + 0.18 * comp_score
        + 0.32 * cap_score
    )

    z_status = (zoning_assess or {}).get("status")
    ltype = listing.get("listing_type") or "rent"
    sig = listing.get("signals") or {}

    if (
        z_status == "likely_unsuitable"
        or (use_id in ("cafe", "restaurant", "bar") and sig.get("no_gastro"))
        or ltype in ("virtual_office", "coworking", "other")
        or overall < 40
        or cap_score < 25
    ):
        verdict = "unsuitable"
    elif overall >= 72 and cap_score >= 60:
        verdict = "recommended"
    elif overall >= 55:
        verdict = "worth_checking"
    else:
        verdict = "challenging"

    # Build crisp, founder-readable summary sentence + bullet highlights
    kiez_name = (kiez or {}).get("name") or listing.get("district") or "dieser Lage"
    vibe_lbl = f"{vibe.get('emoji', '🏘️')} {vibe.get('label', 'Nachbarschafts-Lage')}"
    pp = (kiez or {}).get("purchasing_power", "Solide")

    highlights, cautions = [], []
    if kiez:
        highlights.append(f"Kiez „{kiez_name}“ ({vibe_lbl}) · Kaufkraft: {pp} · {(kiez.get('density_per_km2') or 0):,}".replace(",", ".") + " Einw./km²")
    if (kiez or {}).get("center_name"):
        highlights.append(f"Offizielles Berliner Zentrum: {kiez['center_name']} ({kiez.get('center_type')})")
    if listing.get("commission_free") or sig.get("commission_free"):
        highlights.append("Provisionsfrei / Direktangebot ohne Maklercourtage")
    if (building or {}).get("function"):
        bfn = building["function"]
        fl = f" ({building['floors']} Geschosse)" if building.get("floors") else ""
        if bfn == "Wohngebäude" and profile["res_above_penalty"] >= 12:
            cautions.append(f"ALKIS-Gebäudetyp: reines {bfn}{fl} — Schallschutz/Abluft zu Nachbarn besonders prüfen")
        else:
            highlights.append(f"ALKIS-Gebäude: {bfn}{fl}")
    if comp_score >= 78:
        highlights.append(f"Wettbewerbsvorteil: {comp_label}")
    elif comp_score <= 52:
        cautions.append(f"Starker Wettbewerb im Umfeld: {comp_label}")

    lo_id, hi_id = profile["ideal_sqm"]
    area = listing.get("area_sqm")
    if area is not None:
        if lo_id <= area <= hi_id:
            highlights.append(f"Ideale Flächengröße ({area:g} m²) für {profile['label']}")
        elif area < profile["ok_sqm"][0] or area > profile["ok_sqm"][1]:
            cautions.append(f"Fläche ({area:g} m²) liegt außerhalb der typischen Größe ({lo_id}–{hi_id} m²)")

    if profile["needs_ground"] and listing.get("floor_hint") == "upper_or_basement":
        cautions.append("Hinweis auf Obergeschoss/Untergeschoss — Laufkundschaft eingeschränkt")
    if econ["eps_vs_ref_pct"] is not None:
        if econ["eps_vs_ref_pct"] <= -10:
            highlights.append(f"Faire Miete: {abs(econ['eps_vs_ref_pct']):.0f} % unter Kiez-/Bezirksmedian")
        elif econ["eps_vs_ref_pct"] >= 20:
            cautions.append(f"Mietniveau +{econ['eps_vs_ref_pct']:.0f} % über Kiez-/Bezirksmedian")
    if z_status in ("further_investigation_required", "potential_change_of_use_required"):
        cautions.append("Nutzungsgenehmigung / B-Plan vor Mietvertrag beim Bezirksamt prüfen")

    headline = (
        f"Starker Standort in {kiez_name} ({vibe.get('label', 'gutes Umfeld')}) mit stimmiger Fläche."
        if verdict == "recommended"
        else f"Solide Option in {kiez_name} — Details (Fläche/Genehmigung/Miete) vor Ort prüfen."
        if verdict == "worth_checking"
        else f"Standort in {kiez_name} hat spürbare Hürden für {profile['label']}."
        if verdict == "challenging"
        else f"Für {profile['label']} voraussichtlich unpassend (Gebäude, Lage oder Nutzung)."
    )

    return {
        "use_id": use_id,
        "score": overall,
        "verdict": verdict,
        "headline": headline,
        "pillars": {
            "neighborhood": nb_score,
            "style_fit": style_score,
            "competition": comp_score,
            "capability": cap_score,
        },
        "competition_label": comp_label,
        "rival_count": rival_count,
        "economics": econ,
        "highlights": highlights[:5],
        "cautions": cautions[:5],
    }


def compact_tuple(ev: dict) -> list:
    """Compact 7-item array for assess_summary.json:
    [overall, neighborhood, style_fit, competition, capability, verdict_code, breakeven_units]
    """
    p = ev["pillars"]
    return [
        ev["score"],
        p["neighborhood"],
        p["style_fit"],
        p["competition"],
        p["capability"],
        VERDICT_CODE.get(ev["verdict"], "u"),
        ev["economics"].get("breakeven_units"),
    ]
