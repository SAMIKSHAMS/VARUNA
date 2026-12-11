def normalize(values):
    lo = min(values)
    hi = max(values)

    if abs(hi - lo) < 1e-12:
        return [0.0 for _ in values]

    return [(v - lo) / (hi - lo) for v in values]


def rank_routes(routes):
    if not routes:
        return {
            "recommended": None,
            "safest": None,
            "fastest": None,
            "fuel_efficient": None,
            "all_routes": [],
        }

    fuels = normalize([r["metrics"]["fuel_tons"] for r in routes])
    times = normalize([r["metrics"]["time_hours"] for r in routes])
    risks = normalize([r["metrics"]["risk_score"] for r in routes])
    ciis = normalize([r["metrics"]["cii_proxy"] for r in routes])

    for i, route in enumerate(routes):
        # Balanced decision score.
        # These are prototype decision weights; calibrate with stakeholders/data.
        route["decision_score"] = (
            0.35 * fuels[i]
            + 0.25 * times[i]
            + 0.25 * risks[i]
            + 0.15 * ciis[i]
        )

    recommended = min(routes, key=lambda r: r["decision_score"])
    safest = min(routes, key=lambda r: r["metrics"]["risk_score"])
    fastest = min(routes, key=lambda r: r["metrics"]["time_hours"])
    fuel_efficient = min(routes, key=lambda r: r["metrics"]["fuel_tons"])

    return {
        "recommended": recommended,
        "safest": safest,
        "fastest": fastest,
        "fuel_efficient": fuel_efficient,
        "all_routes": routes,
    }
