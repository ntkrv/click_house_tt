import argparse
import sys
from pathlib import Path
import pandas as pd
import numpy as np
import csv
import warnings


warnings.simplefilter("ignore", category=FutureWarning)

ZERO_UUID = "00000000-0000-0000-0000-000000000000"


def sniff_sep(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as f:
        sample = f.read(2048)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;|")
        return dialect.delimiter
    except Exception:
        return ","  # fallback

def read_csv_safe(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {path}")
    sep = sniff_sep(path)
    return pd.read_csv(path, sep=sep, low_memory=False)

def normalize_gadid(df: pd.DataFrame, col="gadid") -> pd.DataFrame:
    if col in df.columns:
        df[col] = (df[col].astype(str).str.strip().str.lower()
                   .replace({"nan": np.nan}))
    return df

def build_datasets(input_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1) Load inputs (required)
    pbd_path = input_dir / "pushes_by_days.csv"
    ku_path  = input_dir / "keitaro_users.csv"
    cmap_path = input_dir / "keitaro_adv_map.csv"

    print(f"[i] reading: {pbd_path}")
    pbd = read_csv_safe(pbd_path)
    print(f"[i] reading: {ku_path}")
    ku  = read_csv_safe(ku_path)
    cmap = read_csv_safe(cmap_path) if cmap_path.exists() else pd.DataFrame()
    if cmap.empty:
        print("[i] keitaro_adv_map.csv not found — skip campaign/group mapping")

    # 2) Parse dates
    for c in ("dt", "first_push_ts"):
        if c in pbd.columns:
            pbd[c] = pd.to_datetime(pbd[c], errors="coerce")
    for c in ("first_reg_ts", "first_lead_ts", "first_deposit_ts"):
        if c in ku.columns:
            ku[c] = pd.to_datetime(ku[c], errors="coerce")

    # 3) Normalize / filter
    pbd = normalize_gadid(pbd, "gadid")
    ku  = normalize_gadid(ku,  "gadid")
    if "tag" in pbd.columns:
        pbd["tag"] = pd.to_numeric(pbd["tag"], errors="coerce").astype("Int64")

    if "gadid" in pbd.columns:
        before = len(pbd)
        pbd = pbd[(pbd["gadid"].notna()) & (pbd["gadid"] != ZERO_UUID)]
        print(f"[i] filtered bad GAIDs: {before - len(pbd)} rows dropped")

    # 4) Aggregate per user (app×gadid×tag)
    agg = (
        pbd.groupby(["application_id","gadid","tag"], as_index=False)
           .agg(pushes_total=("pushes_day","sum"),
                first_push_date=("dt","min"))
    )
    print(f"[i] user-level rows: {len(agg):,}")

    # 5) Pushes-before-deposit
    if "first_deposit_ts" in ku.columns:
        ku["deposit_date"] = ku["first_deposit_ts"].dt.date
    else:
        ku["deposit_date"] = pd.NaT

    merged_day = pbd.merge(ku[["gadid","deposit_date"]], on="gadid", how="left")
    cond = (merged_day["deposit_date"].notna()) & (merged_day["dt"] < pd.to_datetime(merged_day["deposit_date"]))
    pushes_before = (
        merged_day.loc[cond]
                  .groupby(["application_id","gadid","tag"], as_index=False)
                  .agg(pushes_before_deposit=("pushes_day","sum"))
    )

    # 6) Build FACT
    fact = (
        agg.merge(ku, on="gadid", how="left")
           .merge(pushes_before, on=["application_id","gadid","tag"], how="left")
    )
    if not cmap.empty and "campaign_id" in fact.columns:
        fact = fact.merge(cmap, on="campaign_id", how="left")

    if "country" in fact.columns:
        fact["country_resolved"] = fact["country"]
    fact["has_deposit"] = fact.get("was_deposit", pd.Series(0, index=fact.index)).fillna(0).astype(int)

    # 7) Save FACT
    fact_cols = [
        "application_id","gadid","tag","pushes_total","first_push_date",
        "was_reg","was_lead","was_deposit","first_reg_ts","first_lead_ts","first_deposit_ts",
        "campaign_id","campaign_name","group_id","group_name","country","country_resolved",
        "pushes_before_deposit"
    ]
    fact_out = output_dir / "model_fact_users_push_keitaro.csv"
    fact[[c for c in fact_cols if c in fact.columns]].to_csv(fact_out, index=False)
    print(f"Processed saved FACT → {fact_out}")

    # 8) Summary by tag
    by_tag = (
        fact.groupby("tag", dropna=False).agg(
            users_with_push=("gadid","nunique"),
            depositors=("has_deposit","sum"),
            pushes_median=("pushes_total","median")
        ).reset_index()
    )
    by_tag["conversion"] = (by_tag["depositors"] / by_tag["users_with_push"]).round(4)
    by_tag_out = output_dir / "summary_by_tag.csv"
    by_tag.to_csv(by_tag_out, index=False)
    print(f"Processed {by_tag_out}")

    # 9) Distribution: pushes_before_deposit among depositors
    pbdist = (
        fact[fact["has_deposit"] == 1]
            .groupby(["tag","pushes_before_deposit"], dropna=True)
            .agg(depositors=("gadid","nunique"))
            .reset_index()
    )
    totals = pbdist.groupby("tag")["depositors"].sum().rename("depositors_total").reset_index()
    pbdist = pbdist.merge(totals, on="tag", how="left")
    pbdist["share"] = (pbdist["depositors"] / pbdist["depositors_total"]).round(4)
    pbdist_out = output_dir / "pushes_before_deposit_distribution.csv"
    pbdist.to_csv(pbdist_out, index=False)
    print(f"Processed {pbdist_out}")

    # 10) By group
    if "group_name" in fact.columns:
        by_group = (
            fact.groupby("group_name").agg(
                users_with_push=("gadid","nunique"),
                depositors=("has_deposit","sum")
            ).reset_index()
        )
        by_group["conversion"] = (by_group["depositors"] / by_group["users_with_push"]).round(4)
        out = output_dir / "summary_by_group.csv"
        by_group.to_csv(out, index=False)
        print(f"Processed {out}")

    # 11) By country
    if "country_resolved" in fact.columns:
        by_country = (
            fact.groupby("country_resolved").agg(
                users_with_push=("gadid","nunique"),
                depositors=("has_deposit","sum")
            ).reset_index().rename(columns={"country_resolved":"country"})
        )
        by_country["conversion"] = (by_country["depositors"] / by_country["users_with_push"]).round(4)
        out = output_dir / "summary_by_country.csv"
        by_country.to_csv(out, index=False)
        print(f"Processed {out}")


    # 12) Optimal pushes per tag (modal value among depositors)
    opt = (pbdist.sort_values(["tag","depositors"], ascending=[True, False])
                 .groupby("tag").first()[["pushes_before_deposit","depositors","depositors_total","share"]]
                 .reset_index()
                 .rename(columns={"pushes_before_deposit":"optimal_pushes_before_deposit",
                                  "share":"share_of_depositors"}))
    out = output_dir / "optimal_pushes_by_tag.csv"
    opt.to_csv(out, index=False)
    print(f"Processed {out}")

def main(argv=None):
    # defaults: ./raw_data -> ./out (relative to script)
    script_dir = Path(__file__).resolve().parent
    default_in  = script_dir / "raw_data"
    default_out = script_dir / "out"

    parser = argparse.ArgumentParser(description="Build clean datasets for Power BI")
    parser.add_argument("--input_dir", default=str(default_in), help="Folder with exported CSVs (default: ./raw_data)")
    parser.add_argument("--output_dir", default=str(default_out), help="Folder to write cleaned datasets (default: ./out)")
    args = parser.parse_args(argv)

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    print(f"[i] using input_dir={input_dir}")
    print(f"[i] using output_dir={output_dir}")
    build_datasets(input_dir, output_dir)
    print("Done.")

if __name__ == "__main__":
    sys.exit(main())
