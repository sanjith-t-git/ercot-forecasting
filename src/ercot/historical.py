"""Download ERCOT's public yearly history files and convert them to Parquet.

Sources (no login needed):
- Report 13060, "Historical DAM Load Zone and Hub Prices": hourly day-ahead prices.
- Report 13061, "Historical RTM Load Zone and Hub Prices": 15-minute real-time prices.
- ercot.com/gridinfo/load/load_hist: hourly native load by weather zone.

Raw zips are deleted after conversion to save disk.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import requests

from .timeutil import hour_ending_to_utc

MIS_LIST = "https://www.ercot.com/misapp/servlets/IceDocListJsonWS?reportTypeId={rid}"
MIS_GET = "https://www.ercot.com/misdownload/servlets/mirDownload?doclookupId={doc}"
LOAD_PAGE = "https://www.ercot.com/gridinfo/load/load_hist"
HEADERS = {"User-Agent": "ercot-forecasting research script"}

# Hubs only: they are the traded reference prices. Load zones are kept for
# Houston and North because they map onto the weather zones we model.
POINTS = ["HB_HOUSTON", "HB_NORTH", "HB_WEST", "HB_SOUTH", "HB_BUSAVG",
          "LZ_HOUSTON", "LZ_NORTH", "LZ_WEST", "LZ_SOUTH"]


def _get(url: str, timeout: int = 300) -> bytes:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.content


def list_mis_docs(report_type_id: int) -> dict[str, str]:
    """FriendlyName -> DocID for every document of a MIS report."""
    js = requests.get(MIS_LIST.format(rid=report_type_id), headers=HEADERS, timeout=60).json()
    docs = js["ListDocsByRptTypeRes"]["DocumentList"] or []
    if isinstance(docs, dict):
        docs = [docs]
    return {d["Document"]["FriendlyName"]: d["Document"]["DocID"] for d in docs}


def _read_zip_xlsx(blob: bytes) -> dict[str, pd.DataFrame]:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
        return pd.read_excel(io.BytesIO(z.read(name)), sheet_name=None)


def parse_dam(sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df[df["Settlement Point"].isin(POINTS)]
    ts = hour_ending_to_utc(df["Delivery Date"], df["Hour Ending"], df["Repeated Hour Flag"])
    out = pd.DataFrame({"ts_utc": ts.values, "point": df["Settlement Point"].values,
                        "dam_price": df["Settlement Point Price"].astype(float).values})
    return out.dropna(subset=["ts_utc"]).drop_duplicates(["ts_utc", "point"])


def parse_rtm(sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """15-minute real-time prices averaged to the hour (the hourly settlement basis)."""
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df[df["Settlement Point Name"].isin(POINTS)]
    he = df["Delivery Hour"].astype(int).map(lambda h: f"{h:02d}:00")
    ts = hour_ending_to_utc(df["Delivery Date"], he, df["Repeated Hour Flag"])
    tmp = pd.DataFrame({"ts_utc": ts.values, "point": df["Settlement Point Name"].values,
                        "rtm_price": df["Settlement Point Price"].astype(float).values})
    return (tmp.dropna(subset=["ts_utc"])
               .groupby(["ts_utc", "point"], as_index=False)["rtm_price"].mean())


def parse_native_load(df: pd.DataFrame) -> pd.DataFrame:
    """Hourly native load by weather zone, long format."""
    col = next(c for c in df.columns if str(c).lower().startswith("hour"))
    # A few cells arrive as Excel datetimes instead of "MM/DD/YYYY HH:MM" text.
    s = df[col].map(lambda v: v.strftime("%m/%d/%Y %H:%M") if hasattr(v, "strftime") else str(v))
    s = s.str.strip()
    rep = s.str.contains("DST")
    s = s.str.replace(" DST", "", regex=False)
    parts = s.str.extract(r"(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2})")
    ts = hour_ending_to_utc(parts[0], parts[1], rep.map({True: "Y", False: "N"}))
    zones = [c for c in df.columns if c != col]
    wide = df[zones].copy()
    wide.columns = [str(c).upper().replace("FAR_WEST", "FWEST").replace("NORTH_C", "NCENT")
                    .replace("SOUTHERN", "SOUTH").replace("SOUTH_C", "SCENT") for c in zones]
    wide["ts_utc"] = ts.values
    wide = wide.dropna(subset=["ts_utc"])
    long = wide.melt(id_vars="ts_utc", var_name="zone", value_name="load_mw")
    long["load_mw"] = pd.to_numeric(long["load_mw"], errors="coerce")
    return long.dropna().drop_duplicates(["ts_utc", "zone"])


def load_history_links() -> dict[int, str]:
    html = requests.get(LOAD_PAGE, headers=HEADERS, timeout=60).text
    links = re.findall(r'href="([^"]*[Nn]ative_[Ll]oad_(\d{4})\.zip)"', html)
    return {int(y): (u if u.startswith("http") else "https://www.ercot.com" + u) for u, y in links}


def download_prices(years: list[int], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for rid, kind, parser in [(13060, "dam", parse_dam), (13061, "rtm", parse_rtm)]:
        docs = list_mis_docs(rid)
        for y in years:
            name = f"{'DAM' if kind == 'dam' else 'RTM'}LZHBSPP_{y}"
            if name not in docs:
                print(f"  missing {name}")
                continue
            target = out_dir / f"{kind}_{y}.parquet"
            if target.exists() and y < pd.Timestamp.now().year:
                continue
            print(f"  {name}")
            df = parser(_read_zip_xlsx(_get(MIS_GET.format(doc=docs[name]))))
            df.to_parquet(target, compression="zstd", index=False)


def download_load(years: list[int], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    links = load_history_links()
    for y in years:
        if y not in links:
            print(f"  missing native load {y}")
            continue
        target = out_dir / f"load_{y}.parquet"
        if target.exists() and y < pd.Timestamp.now().year:
            continue
        print(f"  native load {y}")
        sheets = _read_zip_xlsx(_get(links[y]))
        df = parse_native_load(next(iter(sheets.values())))
        df.to_parquet(target, compression="zstd", index=False)
