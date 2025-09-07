import sys
import csv
from pathlib import Path
import pandas as pd

# ISO country codes by tiers
# Source: https://en.wikipedia.org/wiki/List_of_countries_by_income_economy
TIER1 = {
    "US","CA","GB","UK","IE",
    "DE","FR","NL","BE","LU","AT","CH",
    "DK","NO","SE","FI","IS",
    "IT","ES","PT",
    "AU","NZ",
    "JP","KR","SG","IL",
}
TIER2 = {
    # Central & Eastern Europe
    "PL","CZ","SK","HU","RO","BG","HR","SI","GR","EE","LV","LT",
    # LatAm (upper-middle income)
    "MX","BR","CL","AR","UY","CR","PA","PE","CO",
    # Middle East / others
    "AE","SA","KW","QA","BH","TR",
    # APAC upper-mid
    "MY","TH","PH","CN",
}

def assign_tier(code: str) -> str:
    code = (code or "").strip().upper()
    if code in TIER1:
        return "Tier1"
    if code in TIER2:
        return "Tier2"
    return "Tier3"

def sniff_sep(path: Path) -> str:
    try:
        sample = path.read_text(encoding="utf-8", errors="ignore")[:2048]
        return csv.Sniffer().sniff(sample, delimiters=",;|").delimiter
    except Exception:
        return ","

def main() -> int:
    # route paths
    script_dir = Path(__file__).resolve().parent
    in_path = script_dir / "out" / "summary_by_country.csv"
    out_path = script_dir / "out" / "tier_map.csv"

    if not in_path.exists():
        print(f"No such file in dir: {in_path}")
        return 1

    sep = sniff_sep(in_path)
    df = pd.read_csv(in_path, sep=sep, low_memory=False)

    # alias country_resolved -> country
    if "country" not in df.columns:
        if "country_resolved" in df.columns:
            df = df.rename(columns={"country_resolved": "country"})
        else:
            raise ValueError("Input file must contain 'country' or 'country_resolved' column")

    countries = (
        df["country"].astype(str).str.upper().str.strip()
        .replace({"UK":"GB"})   # UK -> GB
        .dropna().unique()
    )

    out = pd.DataFrame({"country": sorted(countries)})
    out["tier"] = out["country"].map(assign_tier)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_path, index=False)
    print(f"Done: {out_path}  (countries: {len(out)})")
    print(out["tier"].value_counts().rename("countries_per_tier").to_string())
    return 0

if __name__ == "__main__":
    sys.exit(main())
