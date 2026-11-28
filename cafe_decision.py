#!/usr/bin/env python3
"""Café site-selection & rent decision engine (deterministic, stdlib only).

Computes district market benchmarks and evaluates each commercial listing for
opening a café across five transparent dimensions:
  1. Demand & footfall quality (U-/S-Bahn, pedestrian proximity, anchors)
  2. Competition balance (nearby cafés + bakeries, saturation vs proven Kiez)
  3. Space & gastro readiness (ground floor, existing gastro/exhaust/terrace, m²)
  4. Rent economics (monthly rent, €/m² vs district median, VB / days on market)
  5. Planning & zoning orientation (FNP zone + B-Plan status from assess.py)

The output is an orientation aid for deciding which spaces to shortlist, inspect,
and negotiate — never legal or financial advice.
"""


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _median(vals):
    s = sorted(v for v in vals if v is not None)
    return _percentile(s, 0.5)


def monthly_rent_of(listing):
    """Compute effective monthly rent in EUR when available."""
    pk = listing.get("price_kind")
    price = listing.get("price_eur")
    if price is None:
        return None
    if pk == "monthly":
        return price
    if pk == "per_sqm" and listing.get("area_sqm"):
        return price * listing["area_sqm"]
    return None


def _summarize_group(group):
    rents = [monthly_rent_of(l) for l in group]
    eps = sorted(l["eur_per_sqm"] for l in group if l.get("eur_per_sqm") is not None)
    areas = [l.get("area_sqm") for l in group]
    scores = [l.get("foot_traffic") for l in group]
    cafes = [(l.get("nearby") or {}).get("cafes") for l in group]
    med_rent = _median(rents)
    med_eps = _percentile(eps, 0.5)
    p25_eps = _percentile(eps, 0.25)
    p75_eps = _percentile(eps, 0.75)
    med_area = _median(areas)
    med_score = _median(scores)
    med_cafes = _median(cafes)
    return {
        "listing_count": len(group),
        "retail_count": sum(1 for l in group if l.get("space_category") == "retail_gastro"),
        "median_rent_eur": round(med_rent, 2) if med_rent is not None else None,
        "median_eps": round(med_eps, 2) if med_eps is not None else None,
        "p25_eps": round(p25_eps, 2) if p25_eps is not None else None,
        "p75_eps": round(p75_eps, 2) if p75_eps is not None else None,
        "median_area_sqm": round(med_area, 1) if med_area is not None else None,
        "median_foot_traffic": round(med_score, 1) if med_score is not None else None,
        "median_cafes_400m": round(med_cafes, 1) if med_cafes is not None else None,
    }


def compute_district_benchmarks(listings):
    """Compute rent/area/footfall/competition benchmarks per Berlin district."""
    rentals = [l for l in listings if l.get("listing_type") == "rent"]
    by_district = {}
    for l in rentals:
        d = (l.get("district") or "").strip()
        if d:
            by_district.setdefault(d, []).append(l)

    benchmarks = {"_berlin": _summarize_group(rentals)}
    for d, group in sorted(by_district.items()):
        benchmarks[d] = _summarize_group(group)
    return benchmarks


def _clamp(val, lo=0, hi=100):
    return max(lo, min(hi, round(val)))


def _demand_pillar(listing):
    nb = listing.get("nearby") or {}
    dist = listing.get("distances") or {}
    if not nb and listing.get("foot_traffic") is None:
        return 35

    rail = nb.get("rail_stations", 0)
    tram = nb.get("tram_stops", 0)
    bus = nb.get("bus_stops", 0)
    retail = nb.get("retail", 0)
    supers = nb.get("supermarkets", 0)
    unis = nb.get("unis_colleges", 0)
    schools = nb.get("schools_kitas", 0)
    culture = nb.get("culture", 0)
    rest_bars = nb.get("restaurants_bars", 0)

    n_rail_m = dist.get("nearest_rail_m")
    n_ped_m = dist.get("nearest_pedestrian_m")

    score = 22.0
    # Rail / S-/U-Bahn proximity is the #1 anchor for café commuters
    score += min(24.0, rail * 9.0)
    if n_rail_m is not None:
        if n_rail_m <= 250:
            score += 10
        elif n_rail_m <= 500:
            score += 6
        elif n_rail_m <= 800:
            score += 2
    score += min(10.0, tram * 2.5 + bus * 1.0)
    if listing.get("pedestrian_zone") or (n_ped_m is not None and n_ped_m <= 150):
        score += 12
    elif n_ped_m is not None and n_ped_m <= 350:
        score += 5
    score += min(14.0, retail * 0.3 + supers * 3.5)
    score += min(10.0, unis * 4.5 + schools * 1.5)
    score += min(8.0, culture * 1.5 + rest_bars * 0.25)
    return _clamp(score)


def _competition_pillar(listing):
    nb = listing.get("nearby") or {}
    dist = listing.get("distances") or {}
    if not nb:
        return 50, "unbekannt"

    cafes = nb.get("cafes", 0)
    cafes_150 = nb.get("cafes_150m", 0)
    bakeries = nb.get("bakeries", 0)
    nearest_cafe = dist.get("nearest_cafe_m")

    # Effective competition: bakeries compete strongly for morning coffee
    eff = cafes + 0.6 * bakeries
    if eff == 0:
        score, density = 56, "niedrig"
    elif eff <= 4.5:
        score, density = 86, "ausgewogen"
    elif eff <= 9.0:
        score, density = 72, "ausgewogen"
    elif eff <= 15.0:
        score, density = 50, "hoch"
    else:
        score, density = max(18, 46 - (eff - 15.0) * 1.6), "sehr hoch"

    if cafes_150 >= 4:
        score -= 16
        density = "sehr hoch"
    elif cafes_150 >= 2:
        score -= 6
    if nearest_cafe is not None and nearest_cafe < 45:
        score -= 8
    return _clamp(score), density


def _space_pillar(listing):
    cat = listing.get("space_category") or "other"
    floor = listing.get("floor_hint") or "unknown"
    sig = listing.get("signals") or {}
    area = listing.get("area_sqm")

    if sig.get("no_gastro"):
        return 8

    score = 52.0
    if cat == "retail_gastro":
        score += 20
    elif cat == "office":
        score -= 26
    elif cat == "industrial":
        score -= 36

    if floor == "ground":
        score += 14
    elif floor == "upper_or_basement":
        score -= 28

    if sig.get("existing_gastro"):
        score += 16
    if sig.get("has_exhaust"):
        score += 8
    if sig.get("has_terrace"):
        score += 7
    if sig.get("has_shopfront"):
        score += 6

    if area is not None:
        if 35 <= area <= 160:
            score += 8
        elif 20 <= area < 35 or 160 < area <= 250:
            score += 2
        elif area < 15 or area > 350:
            score -= 14

    return _clamp(score)


def _economics_pillar(listing, benchmarks):
    district = (listing.get("district") or "").strip()
    d_bench = benchmarks.get(district) or {}
    b_bench = benchmarks.get("_berlin") or {}
    ref_eps = (
        d_bench.get("median_eps")
        if (d_bench.get("listing_count", 0) >= 5 and d_bench.get("median_eps"))
        else b_bench.get("median_eps")
    )

    eps = listing.get("eur_per_sqm")
    rent = monthly_rent_of(listing)
    days = listing.get("days_on_market") or 0
    neg = bool(listing.get("negotiable"))

    eps_vs_pct = None
    score = 52.0
    if eps is not None and ref_eps:
        eps_vs_pct = round(((eps - ref_eps) / ref_eps) * 100, 1)
        if eps_vs_pct <= -20:
            score = 90.0
        elif eps_vs_pct <= -5:
            score = 80.0
        elif eps_vs_pct <= 12:
            score = 68.0
        elif eps_vs_pct <= 35:
            score = 48.0
        else:
            score = 26.0

    if rent is not None:
        if rent > 5500:
            score -= 14
        elif rent > 3800:
            score -= 6
        elif rent <= 2200:
            score += 4

    if neg:
        score += 6
    if days >= 30:
        score += 6
    elif days >= 14:
        score += 3

    leverage = "hoch" if (neg and days >= 21) or days >= 45 else "mittel" if (neg or days >= 14) else "gering"
    daily_rent = round(rent / 30.0, 1) if rent is not None else None
    # Orientation: ~4.20 € gross café check just to cover cold rent
    coffees_be = max(1, round(daily_rent / 4.2)) if daily_rent is not None else None

    return _clamp(score), {
        "monthly_rent_eur": round(rent, 2) if rent is not None else None,
        "district_median_eps": ref_eps,
        "eps_vs_district_pct": eps_vs_pct,
        "daily_rent_eur": daily_rent,
        "coffees_per_day_breakeven": coffees_be,
        "negotiation_leverage": leverage,
    }


def _zoning_pillar(cafe_assessment, planning):
    status = (cafe_assessment or {}).get("status") or "insufficient_information"
    zone_cls = (cafe_assessment or {}).get("zone_class")
    base = {
        "potentially_suitable": 90,
        "further_investigation_required": 62 if zone_cls == "W" else 48,
        "potential_change_of_use_required": 30,
        "insufficient_information": 45,
        "likely_unsuitable": 10,
    }.get(status, 45)
    if (planning or {}).get("bplan_fest") and status == "potentially_suitable":
        base -= 8  # binding B-Plan must still be checked
    return _clamp(base), status


def evaluate_cafe(listing, planning, cafe_assessment, benchmarks):
    """Build full café decision assessment for one listing."""
    demand = _demand_pillar(listing)
    competition, comp_density = _competition_pillar(listing)
    space = _space_pillar(listing)
    economics, econ_metrics = _economics_pillar(listing, benchmarks)
    zoning, zoning_status = _zoning_pillar(cafe_assessment, planning)

    score = _clamp(
        0.30 * demand
        + 0.15 * competition
        + 0.25 * space
        + 0.15 * economics
        + 0.15 * zoning
    )

    sig = listing.get("signals") or {}
    cat = listing.get("space_category") or "other"
    ltype = listing.get("listing_type") or "rent"

    if (
        sig.get("no_gastro")
        or zoning_status == "likely_unsuitable"
        or cat == "industrial"
        or ltype in ("virtual_office", "coworking", "other")
        or score < 36
    ):
        verdict = "unsuitable"
    elif score >= 72 and cat == "retail_gastro":
        verdict = "recommended"
    elif score >= 54:
        verdict = "worth_checking"
    else:
        verdict = "challenging"

    nb = listing.get("nearby") or {}
    dist = listing.get("distances") or {}
    pros, risks, questions = [], [], []

    # Pros
    if dist.get("nearest_rail_m") is not None and dist["nearest_rail_m"] <= 350:
        pros.append(f"S-/U-Bahn nur {dist['nearest_rail_m']} m entfernt ({nb.get('rail_stations', 0)} Stationen im 500-m-Umfeld)")
    elif nb.get("rail_stations", 0) >= 1:
        pros.append(f"{nb['rail_stations']} S-/U-Bahn-Station(en) im 500-m-Umfeld")
    if listing.get("pedestrian_zone"):
        pros.append("Fußgängerzone direkt im Umfeld (≤150 m)")
    if cat == "retail_gastro" or listing.get("floor_hint") == "ground":
        pros.append("Laden-/Erdgeschoss-Charakter im Inserat")
    if sig.get("existing_gastro"):
        pros.append("Gastronomie-/Café-Vornutzung erwähnt")
    if sig.get("has_terrace"):
        pros.append("Außenbereich / Terrasse erwähnt")
    if sig.get("has_exhaust"):
        pros.append("Abluft / Fettabscheider im Text genannt")
    if econ_metrics["eps_vs_district_pct"] is not None and econ_metrics["eps_vs_district_pct"] <= -10:
        pros.append(f"{abs(econ_metrics['eps_vs_district_pct']):.0f} % unter Ortsteil-Median ({econ_metrics['district_median_eps']:.1f} €/m²)")
    if comp_density == "ausgewogen":
        pros.append(f"Ausgewogenes Café-Umfeld ({nb.get('cafes', 0)} Cafés, {nb.get('bakeries', 0)} Bäckereien in 400 m)")
    if econ_metrics["negotiation_leverage"] == "hoch":
        pros.append("Gute Verhandlungsposition (VB / längere Standzeit)")

    # Risks
    if sig.get("no_gastro"):
        risks.append("Inserat schließt Gastronomie explizit aus")
    if cat == "office":
        risks.append("Fläche als Büro/Praxis/Studio inseriert — Nutzungsänderung & Erdgeschoss prüfen")
    elif cat == "industrial":
        risks.append("Lager-/Hallen-/Werkstattfläche — für Publikums-Café meist ungeeignet")
    if listing.get("floor_hint") == "upper_or_basement":
        risks.append("Hinweis auf Obergeschoss/Souterrain — eingeschränkte Laufkundschaft")
    if comp_density in ("hoch", "sehr hoch"):
        risks.append(f"Hohe Sättigung: {nb.get('cafes', 0)} Cafés ({nb.get('cafes_150m', 0)} in 150 m) & {nb.get('bakeries', 0)} Bäckereien")
    if econ_metrics["eps_vs_district_pct"] is not None and econ_metrics["eps_vs_district_pct"] >= 20:
        risks.append(f"+{econ_metrics['eps_vs_district_pct']:.0f} % über Ortsteil-Median ({econ_metrics['district_median_eps']:.1f} €/m²)")
    if econ_metrics["monthly_rent_eur"] is None:
        risks.append("Keine belastbare Monatsmiete angegeben (Kalkulation offen)")
    if zoning_status == "further_investigation_required":
        risks.append("Planungsrecht prüfen (z. B. Wohnbaufläche / Gewerbegebiet / B-Plan)")
    elif zoning_status in ("potential_change_of_use_required", "likely_unsuitable"):
        risks.append("Planungsrechtliche Hürde bzw. Nutzungsänderung wahrscheinlich")
    if not sig.get("has_exhaust"):
        risks.append("Keine Angaben zu Abluft / Fettabscheider (für Küche/Rösten/Warmküche entscheidend)")

    # Actionable landlord / viewing questions
    questions.append("Welche baurechtlich genehmigte Nutzung liegt für die Einheit aktuell vor?")
    if not sig.get("has_exhaust"):
        questions.append("Ist eine gewerbliche Abluftführung / ein Fettabscheider vorhanden oder nachrüstbar (oder nur kalte Küche/Backwaren)?")
    if not sig.get("has_terrace"):
        questions.append("Ist vor dem Laden eine Außengastronomie / Sondernutzung auf dem Gehweg möglich?")
    if econ_metrics["negotiation_leverage"] in ("hoch", "mittel"):
        questions.append("Sind 2–3 mietfreie Monate für Ausbau und Konzessions-/Genehmigungsdauer verhandelbar?")
    questions.append("Wie hoch sind die Nebenkosten (Heizung/Betriebskosten) sowie Mindestlaufzeit und Staffelmiete?")

    return {
        "score": score,
        "verdict": verdict,
        "pillars": {
            "demand": demand,
            "competition": competition,
            "space": space,
            "economics": economics,
            "zoning": zoning,
        },
        "metrics": {
            **econ_metrics,
            "competition_density": comp_density,
        },
        "pros": pros[:5],
        "risks": risks[:5],
        "landlord_questions": questions[:5],
    }
