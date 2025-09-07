import argparse
import csv
from pathlib import Path
import pandas as pd
import numpy as np

ZERO_UUID = "00000000-0000-0000-0000-000000000000"

def sniff_sep(path: Path) -> str:
    try:
        sample = path.read_text(encoding="utf-8", errors="ignore")[:2048]
        return csv.Sniffer().sniff(sample, delimiters=",;|").delimiter
    except Exception:
        return ","

def read_csv(path: Path) -> pd.DataFrame:
    sep = sniff_sep(path)
    df_try = pd.read_csv(path, sep=sep, nrows=0, header=0)
    if df_try.columns.str.startswith("Column").all():
        return pd.read_csv(path, sep=sep, header=None, low_memory=False)
    return pd.read_csv(path, sep=sep, low_memory=False)

def ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)

def to_int(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0).astype("Int64")

def to_float(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").astype(float)

def to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce")

def up2(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.upper()

def normalize_country(col: pd.Series) -> pd.Series:
    return up2(col).replace({"UK":"GB"}) 

def save(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False)


def normalize_fact(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [str(c).strip() for c in df.columns]

    # datetime
    for c in ("first_push_date","first_deposit_ts","first_lead_ts","first_reg_ts"):
        if c in df.columns: df.loc[:, c] = to_date(df[c])

    # int
    for c in ("tag","application_id","campaign_id","was_reg","was_lead","was_deposit","pushes_total","pushes_before_deposit"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])

    # text
    for c in ("gadid","campaign_name","group_name","country","country_resolved"):
        if c in df.columns: df.loc[:, c] = df[c].astype(str).str.strip()

    # numeric 
    if "gadid" in df.columns:
        df = df.loc[(df["gadid"].notna()) & (df["gadid"].str.lower()!=ZERO_UUID)]

    # country
    if "country_resolved" in df.columns:
        df.loc[:, "country_resolved"] = normalize_country(df["country_resolved"])
    elif "country" in df.columns:
        df.loc[:, "country"] = normalize_country(df["country"])

    return df

def normalize_summary_by_country(df: pd.DataFrame) -> pd.DataFrame:
    if "country" not in df.columns and df.shape[1] >= 1:
        df.columns = ["country"] + [f"col{i}" for i in range(2, df.shape[1]+1)]
    if "users_with_push" not in df.columns and "users" in df.columns:
        df = df.rename(columns={"users":"users_with_push"})

    df.loc[:, "country"] = normalize_country(df["country"])
    for c in ("users_with_push","depositors"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])
    if "conversion" in df.columns:
        df.loc[:, "conversion"] = to_float(df["conversion"])
    else:
        df.loc[:, "conversion"] = (df["depositors"].astype(float) / df["users_with_push"].replace(0, np.nan))

    return df

def normalize_summary_by_tag(df: pd.DataFrame) -> pd.DataFrame:
    if "tag" not in df.columns and df.shape[1] >= 1:
        df.columns = ["tag","users_with_push","depositors","pushes_median","conversion"][:df.shape[1]]
    df.loc[:, "tag"] = to_int(df["tag"])
    for c in ("users_with_push","depositors","pushes_median"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])
    if "conversion" in df.columns:
        df.loc[:, "conversion"] = to_float(df["conversion"])
    return df

def normalize_summary_by_group(df: pd.DataFrame) -> pd.DataFrame:
    if "group_name" not in df.columns and df.shape[1] >= 1:
        df.columns = ["group_name","users_with_push","depositors","conversion"][:df.shape[1]]
    df.loc[:, "group_name"] = df["group_name"].astype(str).str.strip()
    for c in ("users_with_push","depositors"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])
    if "conversion" in df.columns:
        df.loc[:, "conversion"] = to_float(df["conversion"])
    return df

def normalize_pbdist(df: pd.DataFrame) -> pd.DataFrame:
    # pushes_before_deposit_distribution
    # ожидаем: tag, pushes_before_deposit, depositors, depositors_total, share
    cols = list(df.columns)
    if cols[0].startswith("Column"):
        cols = ["tag","pushes_before_deposit","depositors","depositors_total","share"][:df.shape[1]]
        df.columns = cols

    for c in ("tag","pushes_before_deposit","depositors","depositors_total"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])
    if "share" in df.columns:
        df.loc[:, "share"] = to_float(df["share"])
    if {"depositors","depositors_total","share"} <= set(df.columns):
        mask = df["depositors_total"]>0
        df.loc[mask, "share"] = df.loc[mask, "depositors"].astype(float) / df.loc[mask, "depositors_total"].astype(float)
    return df

def normalize_optimal(df: pd.DataFrame) -> pd.DataFrame:
    # optimal_pushes_by_tag
    if df.shape[1] >= 4 and "optimal_pushes_before_deposit" not in df.columns:
        df.columns = ["tag","optimal_pushes_before_deposit","depositors","depositors_total","share_of_depositors"][:df.shape[1]]

    for c in ("tag","optimal_pushes_before_deposit","depositors","depositors_total"):
        if c in df.columns: df.loc[:, c] = to_int(df[c])
    if "share_of_depositors" in df.columns:
        df.loc[:, "share_of_depositors"] = to_float(df["share_of_depositors"])
    if "share_of_depositors" in df.columns and {"depositors","depositors_total"} <= set(df.columns):
        mask = df["depositors_total"]>0
        df.loc[mask, "share_of_depositors"] = df.loc[mask, "depositors"].astype(float) / df.loc[mask, "depositors_total"].astype(float)
    return df

def normalize_tier_map(df: pd.DataFrame) -> pd.DataFrame:
    if df.columns.str.startswith("Column").all() or "country" not in df.columns:
        df = df.copy()
        df.columns = ["country","tier"][:df.shape[1]]
    df.loc[:, "country"] = normalize_country(df["country"])
    df.loc[:, "tier"] = df["tier"].astype(str).str.strip().str.title().replace({
        "Tier 1":"Tier1","Tier 2":"Tier2","Tier 3":"Tier3",
        "Tier-1":"Tier1","Tier-2":"Tier2","Tier-3":"Tier3"
    })
    return df[["country","tier"]].drop_duplicates()


def process(in_dir: Path, out_dir: Path, overwrite: bool=False) -> None:
    ensure_dir(out_dir)
    tasks = [
        ("model_fact_users_push_keitaro.csv", normalize_fact),
        ("summary_by_country.csv", normalize_summary_by_country),
        ("summary_by_tag.csv", normalize_summary_by_tag),
        ("summary_by_group.csv", normalize_summary_by_group),
        ("pushes_before_deposit_distribution.csv", normalize_pbdist),
        ("optimal_pushes_by_tag.csv", normalize_optimal),
        ("tier_map.csv", normalize_tier_map),
    ]

    for fname, fn in tasks:
        src = in_dir / fname
        if not src.exists():
            print(f"[i] skip (not found): {src}")
            continue
        df = read_csv(src)
        df_out = fn(df)
        dst = src if overwrite else (out_dir / fname)
        save(df_out, dst)
        print(f"normalized → {dst}")

def main():
    ap = argparse.ArgumentParser(description="Normalize CSVs for Power BI")
    ap.add_argument("--in_dir",  default="out", help="Folder with exported CSVs (default: out)")
    ap.add_argument("--out_dir", default="out_clean", help="Folder to write normalized CSVs (default: out_clean)")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite input files in-place")
    args = ap.parse_args()

    in_dir  = Path(args.in_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    process(in_dir, out_dir, overwrite=args.overwrite)
    print("Done.")

if __name__ == "__main__":
    main()
