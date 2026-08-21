from safe_reroute import generate_safe_reroute

result = generate_safe_reroute()

print("\n========================================")
print("VARUNA - SAFE REROUTE TEST")
print("========================================")

print("Distance:", result["distance_km"], "km")
print("ETA:", result["eta_hours"], "hours")
print("Risk:", result["risk_score"])
print("Safety:", result["safety_score"])

print("\nFirst five waypoints:")

for wp in result["waypoints"][:5]:
    print(wp)