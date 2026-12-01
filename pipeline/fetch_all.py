"""Fetch every dashboard series from its primary source and write data/*.csv,
data/meta.json and logs/refresh_log.csv.

Runs on a schedule in GitHub Actions. Each series is fetched independently: if a
source fails, the previously saved CSV is kept and the series is flagged 'stale',
so one unavailable website never blanks the dashboard.

Sources
  FCSC National Summary Data Page (IMF e-GDDS SDMX files): GDP, oil GVA, CPI,
      EIBOR, official reserves, AED/USD rate
  IMF SDMX 3.0 API: CPI history (pre-2021), private-sector credit, Brent
  BIS SDMX API: nominal and real effective exchange rates
  EIA bulk download (keyless): UAE monthly crude oil production
  IMF World Economic Outlook: annual real GDP growth (actuals and projections)
  FRED (Federal Reserve Bank of St. Louis): Fed IOER / IORB
"""
import contextlib
import io
import json
import re
import signal
import time
import pathlib
import sys
import traceback
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlparse

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import SERIES, START  # noqa: E402

DATA = ROOT / "data"
LOGS = ROOT / "logs"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/csv,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
IMF = "https://api.imf.org/external/sdmx/3.0"
IMF_CSV = {**UA, "Accept": "application/vnd.sdmx.data+csv;version=2.0.0"}
FCSC = "https://fcsc.gov.ae/wp-content/uploads"
FCSC_FILES = {
    "NAG": f"{FCSC}/2025/05/NAG_UAE.xml",   # national accounts
    "CPI": f"{FCSC}/2025/05/CPI_UAE.xml",   # consumer prices
    "INR": f"{FCSC}/2025/06/INR.xml",       # interest rates
    "ILV": f"{FCSC}/2025/06/ILV.xml",       # international reserves
    "EXR": f"{FCSC}/2025/06/EXR.xml",       # exchange rates
}
CPI_REBASE_MONTH = "2026-01"   # first month FCSC publishes on the new 2024=100 base
FALLBACK_NOTES = {}            # series id -> note shown on the dashboard when a fallback route was used


# ---------------------------------------------------------------- helpers
@contextlib.contextmanager
def deadline(seconds):
    """Hard wall-clock limit (Linux/macOS): interrupts a download that trickles or hangs."""
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def _raise(signum, frame):
        raise TimeoutError(f"no complete response within {seconds}s")
    old = signal.signal(signal.SIGALRM, _raise)
    signal.alarm(int(seconds))
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


_BLOCKED_HOSTS = {}   # host -> first error this run; a host that failed once is not contacted again


def get(url, headers=UA, timeout=60):
    """GET with a hard wall-clock limit per attempt and one retry for transient errors.

    - A 4xx answer (e.g. 403 from a site that blocks cloud servers) is final.
    - A host that has already failed in this run is skipped, so a site that hangs or blocks
      us costs at most one timeout per run instead of one per file.
    """
    host = urlparse(url).netloc
    if host in _BLOCKED_HOSTS:
        raise _BLOCKED_HOSTS[host]
    last = None
    for attempt in range(2):
        try:
            with deadline(timeout):
                r = requests.get(url, headers=headers, timeout=(10, 30))
            r.raise_for_status()
            return r
        except requests.HTTPError as e:
            last = e
            if e.response is not None and 400 <= e.response.status_code < 500:
                break
        except (requests.RequestException, TimeoutError) as e:
            last = e
    _BLOCKED_HOSTS[host] = last
    raise last


def parse_period(s):
    """2026-10, 2026-M10, 2026-Q2, 2026Q2, 2026-10-31 -> Timestamp (first day of period)."""
    s = str(s).strip()
    if "Q" in s:
        y, q = s.replace("-", "").split("Q")
        return pd.Timestamp(int(y), 3 * int(q) - 2, 1)
    if "-M" in s:
        y, m = s.split("-M")
        return pd.Timestamp(int(y), int(m), 1)
    if len(s) == 7:
        return pd.Timestamp(s + "-01")
    return pd.Timestamp(s)


@lru_cache(maxsize=None)
def fcsc_xml(name):
    """Parse an FCSC NSDP SDMX-ML file into {(INDICATOR, FREQ, BASE_PER): pd.Series}."""
    root = ET.fromstring(get(FCSC_FILES[name]).content)
    out = {}
    for el in root.iter():
        if not el.tag.endswith("Series"):
            continue
        key = (el.get("INDICATOR"), el.get("FREQ"), el.get("BASE_PER"))
        obs = {}
        for o in el:
            if o.tag.endswith("Obs") and o.get("OBS_VALUE") not in (None, "", "N.A", "NaN"):
                try:
                    obs[parse_period(o.get("TIME_PERIOD"))] = float(o.get("OBS_VALUE"))
                except ValueError:
                    pass
        if obs:
            out[key] = pd.Series(obs).sort_index()
    return out


def fcsc_series(name, indicator, freq, base=None):
    d = fcsc_xml(name)
    hits = [v for (i, f, b), v in d.items() if i == indicator and f == freq and (base is None or b == base)]
    if not hits:
        raise KeyError(f"{indicator} ({freq}, base {base}) not found in FCSC {name} file")
    return max(hits, key=len)


def imf_series(flow, key):
    url = f"{IMF}/data/dataflow/{flow}/+/{key}"
    df = pd.read_csv(io.StringIO(get(url, headers=IMF_CSV).text))
    df = df.dropna(subset=["OBS_VALUE"])
    if df.empty:
        raise ValueError(f"IMF {flow} {key}: no observations")
    s = pd.Series(pd.to_numeric(df["OBS_VALUE"], errors="coerce").values,
                  index=df["TIME_PERIOD"].map(parse_period)).dropna().sort_index()
    return s[~s.index.duplicated(keep="last")], url


def fred_daily(sid):
    df = pd.read_csv(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}").text))
    df.columns = ["date", "v"]
    s = pd.Series(pd.to_numeric(df["v"], errors="coerce").values, index=pd.to_datetime(df["date"]))
    return s.dropna()


def previous(sid):
    p = DATA / f"{sid}.csv"
    return pd.read_csv(p, parse_dates=["date"]) if p.exists() else None


def yoy(s, n):
    return (s / s.shift(n) - 1) * 100


def frame(**cols):
    return pd.DataFrame(cols).rename_axis("date").reset_index()


# ---------------------------------------------------------------- fetchers
# Each returns (DataFrame with 'date' + value columns, human-readable source detail)

def fetch_gdp():
    total = fcsc_series("NAG", "NGDP_PA_R_XDC", "Q")
    oil = fcsc_series("NAG", "NGDPVA_R_ISIC4_B_XDC", "Q")
    nonoil = total - oil
    df = frame(gdp_real_aed_mn=total, nonoil_real_aed_mn=nonoil,
               gdp_total_yoy=yoy(total, 4), gdp_nonoil_yoy=yoy(nonoil, 4))
    return df, f"{FCSC_FILES['NAG']} (NGDP_PA_R_XDC, NGDPVA_R_ISIC4_B_XDC; quarterly, AED mn, 2010 prices)"


EIA_INTL = "https://www.eia.gov/opendata/bulk/INTL.zip"
EIA_CRUDE = "INTL.57-1-ARE-TBPD.M"   # crude oil incl. lease condensate production, UAE, kb/d, monthly


def eia_bulk_series(url, series_id):
    """Stream EIA's keyless bulk ZIP (one JSON object per line) and return one series."""
    with zipfile.ZipFile(io.BytesIO(get(url, timeout=240).content)) as z:
        with z.open(z.namelist()[0]) as fh:
            for line in io.TextIOWrapper(fh, encoding="utf-8"):
                if series_id not in line:
                    continue
                obj = json.loads(line)
                if obj.get("series_id") != series_id:
                    continue
                pts = {parse_period(f"{p[:4]}-{p[4:6]}"): float(v) for p, v in obj["data"]
                       if v not in (None, "", "NA", "--")}
                return pd.Series(pts).sort_index(), obj.get("last_updated", "")
    raise KeyError(f"{series_id} not found in {url}")


def fetch_crude():
    s, updated = eia_bulk_series(EIA_INTL, EIA_CRUDE)
    return frame(crude_kbd=s), f"{EIA_INTL} ({EIA_CRUDE}; EIA last updated {updated[:10]})"


def fetch_weo():
    url = f"{IMF}/data/dataflow/IMF.RES/WEO/+/ARE.NGDP_RPCH.A"
    df = pd.read_csv(io.StringIO(get(url, headers=IMF_CSV).text)).dropna(subset=["OBS_VALUE"])
    years = df["TIME_PERIOD"].astype(int)
    vintage = pd.to_datetime(df.get("COUNTRY_UPDATE_DATE"), errors="coerce").dt.year.max()
    vintage = int(vintage) if pd.notna(vintage) else datetime.now(timezone.utc).year
    out = pd.DataFrame({"date": pd.to_datetime(years.astype(str) + "-07-01"),
                        "weo_gdp_growth": pd.to_numeric(df["OBS_VALUE"], errors="coerce").values,
                        "projection": (years >= vintage).values})
    return out, f"{url} (WEO vintage {vintage}; years >= {vintage} are projections)"


def fetch_brent():
    s, url = imf_series("IMF.RES/PCPS", "G001.POILBRE.USD.M")
    return frame(brent=s), url


def fetch_cpi():
    # 2021 onward: FCSC (2021=100). Before 2021: IMF CPI dataset (same 2021=100 base, IMF-linked history).
    imf, imf_url = imf_series("IMF.STA/CPI", "ARE.CPI._T.IX.M")
    try:
        fc = fcsc_series("CPI", "PCPI_IX", "M", base="2021")
    except Exception as e:
        # FCSC unreachable: IMF index, plus any newer FCSC observations saved by an earlier successful fetch
        idx = imf.copy()
        note = f"FCSC unavailable ({type(e).__name__}); IMF CPI dataset used"
        old = previous("cpi")
        if old is not None and "cpi_index_2021" in old:
            o = old.set_index("date")
            newer = o[o.index > idx.index.max()]
            if not newer.empty:
                # previously saved (FCSC-based) values take precedence; IMF fills anything they lack
                idx = o["cpi_index_2021"].dropna().combine_first(imf).sort_index()
                linked = o["linked_estimate"].astype(bool).reindex(idx.index, fill_value=False)
                note += f"; FCSC observations after {imf.index.max():%b %Y} carried forward from the last FCSC fetch"
                FALLBACK_NOTES["cpi"] = note + "."
                df = frame(cpi_index_2021=idx, cpi_yoy=yoy(idx, 12), linked_estimate=linked)
                return df, imf_url + " (fallback) + saved FCSC observations"
        FALLBACK_NOTES["cpi"] = note + "."
        return frame(cpi_index_2021=idx, cpi_yoy=yoy(idx, 12),
                     linked_estimate=pd.Series(False, index=idx.index)), imf_url + " (fallback)"
    hist = imf[imf.index < fc.index.min()]
    idx = pd.concat([hist, fc]).sort_index()
    # Link the new-base (2024=100) 2026 observations to the 2021 base.
    cut = pd.Timestamp(CPI_REBASE_MONTH)
    linked = pd.Series(False, index=idx.index)
    if (idx.index >= cut).any() and (idx.index < cut).any():
        prev, first = idx[idx.index < cut].iloc[-1], idx[idx.index >= cut].iloc[0]
        if first / prev < 0.97:          # a level break of this size is a rebasing, not inflation
            factor = idx[str(cut.year - 2)].mean() / 100   # 2024 average on the 2021 base
            idx[idx.index >= cut] *= factor
            linked[idx.index >= cut] = True
    df = frame(cpi_index_2021=idx, cpi_yoy=yoy(idx, 12), linked_estimate=linked)
    return df, f"{FCSC_FILES['CPI']} (PCPI_IX, base 2021) + {imf_url} (pre-2021)"


def cbuae_eibor_3m():
    """Fallback: CBUAE's own yearly EIBOR spreadsheets (daily fixings), 3-month tenor, end of month."""
    page = get("https://www.centralbank.ae/en/forex-eibor/eibor-rates/").text
    links = sorted(set(re.findall(r'href="(/media/[^"]+eibor[^"]*\.xlsx?)"', page, flags=re.I)))
    vals = {}
    for link in links:
        m = re.search(r"(20\d\d)", link)
        if not m or int(m.group(1)) < 2014:
            continue
        raw = pd.read_excel(io.BytesIO(get("https://www.centralbank.ae" + link).content), sheet_name=None, header=None)
        for sheet in raw.values():
            hdr_row = next((i for i, r in sheet.iterrows()
                            if r.astype(str).str.contains(r"\b3\s*-?\s*M(?:onths?)?\b", case=False, regex=True).any()), None)
            if hdr_row is None:
                continue
            hdr = sheet.iloc[hdr_row].astype(str)
            col3m = hdr[hdr.str.contains(r"\b3\s*-?\s*M(?:onths?)?\b", case=False, regex=True)].index[0]
            body = sheet.iloc[hdr_row + 1:]
            dates = pd.to_datetime(body.iloc[:, 0], errors="coerce", dayfirst=True)
            v = pd.to_numeric(body[col3m], errors="coerce")
            for d, x in zip(dates, v):
                if pd.notna(d) and pd.notna(x):
                    vals[d] = x
    if not vals:
        raise ValueError("could not parse CBUAE EIBOR spreadsheets")
    return pd.Series(vals).sort_index().resample("MS").last().dropna()


FED_PRATES = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=PRATES&series="
              "c27939ee810cb2e929a920a6bd77d9f6&lastobs=&from=&to=&filetype=csv&label=include"
              "&layout=seriescolumn&type=package")


def fed_policy_rate():
    """Fed IOER (to 28 Jul 2021) then IORB, daily. Primary: Federal Reserve Board Data Download Program
    (PRATES package). Fallback: FRED. Returns (series, source description)."""
    try:
        raw = pd.read_csv(io.StringIO(get(FED_PRATES).text), skiprows=5)
        raw.columns = ["date"] + list(raw.columns[1:])
        raw["date"] = pd.to_datetime(raw["date"], errors="coerce")
        raw = raw.dropna(subset=["date"]).set_index("date")
        ioer = pd.to_numeric(raw["RESBME_N.D"], errors="coerce").dropna()
        iorb = pd.to_numeric(raw["RESBM_N.D"], errors="coerce").dropna()
        src = "Federal Reserve Board DDP (PRATES: RESBME_N.D, RESBM_N.D)"
    except Exception as e:
        iorb, ioer = fred_daily("IORB"), fred_daily("IOER")
        src = f"FRED IOER/IORB (fallback; Fed Board DDP unavailable: {type(e).__name__})"
    fed = pd.concat([ioer[ioer.index < iorb.index.min()], iorb]).sort_index()
    return fed, src


def fetch_rates():
    fed, fed_src = fed_policy_rate()
    fed_m = fed.resample("MS").last()
    detail = fed_src
    try:
        eibor = fcsc_series("INR", "ARE_EIBOR_ENDE_PA", "M")
        detail = f"{FCSC_FILES['INR']} (ARE_EIBOR_ENDE_PA) + " + detail
    except Exception as e1:
        try:
            eibor = cbuae_eibor_3m()
            detail = "CBUAE EIBOR spreadsheets (fallback) + " + detail
            FALLBACK_NOTES["rates"] = f"FCSC unavailable ({type(e1).__name__}); EIBOR taken from CBUAE's own files."
        except Exception as e2:
            eibor = pd.Series(dtype=float)
            FALLBACK_NOTES["rates"] = (f"EIBOR sources unavailable (FCSC: {type(e1).__name__}; CBUAE: "
                                       f"{type(e2).__name__}); Fed rate updated, EIBOR carried forward from "
                                       "the last successful fetch.")
    df = frame(eibor_3m=eibor, fed_iorb=fed_m)
    return df, detail


def fetch_credit():
    s, url = imf_series("IMF.STA/MFS_DC", "ARE.DCORP_A_ACO_PS.XDC.M")
    df = frame(private_credit_aed_bn=s / 1e9, private_credit_yoy=yoy(s, 12))
    return df, url


def fetch_eer():
    out = {}
    for code, col in [("N", "neer"), ("R", "reer")]:
        url = f"https://stats.bis.org/api/v1/data/WS_EER/M.{code}.B.AE/all?format=csv&startPeriod=2014-01"
        d = pd.read_csv(io.StringIO(get(url).text))
        out[col] = pd.Series(pd.to_numeric(d["OBS_VALUE"], errors="coerce").values,
                             index=d["TIME_PERIOD"].map(parse_period))
    return frame(**out), "BIS SDMX API: WS_EER M.N.B.AE and M.R.B.AE"


def fetch_reserves():
    try:
        exg = fcsc_series("ILV", "RAXG_USD", "M")
        gold = fcsc_series("ILV", "RAFAGOLDNV_USD", "M")
        tot = (exg + gold.reindex(exg.index).fillna(0)) / 1000
        return frame(reserves_usd_bn=tot), f"{FCSC_FILES['ILV']} (RAXG_USD + RAFAGOLDNV_USD)"
    except Exception as e:
        s, url = imf_series("IMF.STA/IL", "ARE.TRGMV_REVS.USD.M")       # fallback: IMF International Liquidity
        FALLBACK_NOTES["reserves"] = (f"FCSC unavailable ({type(e).__name__}); used the same CBUAE data as "
                                      "published in the IMF International Liquidity dataset.")
        return frame(reserves_usd_bn=s / 1e9), url + " (fallback)"


def fetch_fx():
    try:
        s = fcsc_series("EXR", "ENDE_XDC_USD_RATE", "M")
        return frame(aed_per_usd=s), f"{FCSC_FILES['EXR']} (ENDE_XDC_USD_RATE)"
    except Exception as e:
        s, url = imf_series("IMF.STA/ER", "ARE.XDC_USD.EOP_RT.M")      # fallback: IMF Exchange Rates
        FALLBACK_NOTES["fx"] = f"FCSC unavailable ({type(e).__name__}); used IMF Exchange Rates dataset."
        return frame(aed_per_usd=s), url + " (fallback)"


FETCHERS = {
    "gdp": fetch_gdp, "crude": fetch_crude, "brent": fetch_brent, "weo": fetch_weo, "cpi": fetch_cpi,
    "rates": fetch_rates, "credit": fetch_credit, "eer": fetch_eer, "reserves": fetch_reserves,
    "fx": fetch_fx,
}
assert set(FETCHERS) == set(SERIES), "config.SERIES and FETCHERS must list the same series"


# ---------------------------------------------------------------- runner
def main(only=None):
    DATA.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    run_ts = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    meta_p = DATA / "meta.json"
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {"series": {}}
    meta["series"] = {k: v for k, v in meta["series"].items() if k in FETCHERS}   # drop retired series
    log_rows = []
    for sid, fn in FETCHERS.items():
        if only and sid not in only:
            continue
        m = meta["series"].get(sid, {})
        t0 = time.monotonic()
        print(f"[....]  {sid:9s} fetching", flush=True)
        try:
            df, detail = fn()
            df["date"] = pd.to_datetime(df["date"])
            # keep one pre-sample year so y/y rates exist from the first sample month
            df = df[df["date"] >= pd.Timestamp(START) - pd.DateOffset(years=1)]
            df = df.sort_values("date").drop_duplicates("date", keep="last")
            # keep observations from the previous file that this fetch did not return (e.g. a column whose
            # source was unreachable today); values fetched now always take precedence
            old = previous(sid)
            if old is not None:
                df = df.set_index("date").combine_first(old.set_index("date")).reset_index()
            value_cols = [c for c in df.columns if c not in ("date", "linked_estimate", "projection")]
            df = df.dropna(subset=value_cols, how="all")
            if df.empty:
                raise ValueError("source returned no observations in the sample period")
            df.to_csv(DATA / f"{sid}.csv", index=False, float_format="%.4f")
            latest = (df[~df["projection"].astype(bool)] if "projection" in df else df)["date"].max()
            m.update(status="ok", last_ok_utc=run_ts, latest_obs=f"{latest:%Y-%m-%d}",
                     rows=int(len(df)), source_detail=detail, message="", note=FALLBACK_NOTES.get(sid, ""))
            log_rows.append([run_ts, sid, "ok", len(df), f"{latest:%Y-%m-%d}", ""])
            print(f"[ok]    {sid:9s} rows={len(df):4d} latest={latest:%Y-%m-%d} ({time.monotonic()-t0:.0f}s)  {detail}",
                  flush=True)
        except Exception as e:
            had = (DATA / f"{sid}.csv").exists()
            msg = f"{type(e).__name__}: {e}".replace("\n", " ")[:300]
            m.update(status="stale" if had else "error", message=msg,
                     note="Automatic fetch failed; showing the data from the last successful fetch." if had else "")
            log_rows.append([run_ts, sid, m["status"], m.get("rows", 0), m.get("latest_obs", ""), msg])
            print(f"[FAIL]  {sid:9s} ({time.monotonic()-t0:.0f}s) {msg}", flush=True)
            traceback.print_exc()
        meta["series"][sid] = m

    n_ok = sum(r[2] == "ok" for r in log_rows)
    meta["last_run_utc"] = run_ts
    meta["last_run_summary"] = f"{n_ok}/{len(log_rows)} series updated"
    if n_ok > 0:                       # the run completed and refreshed data; per-series status is shown on each chart
        meta["last_successful_refresh_utc"] = run_ts
    meta_p.write_text(json.dumps(meta, indent=2))

    log_p = LOGS / "refresh_log.csv"
    pd.DataFrame(log_rows, columns=["run_utc", "series", "status", "rows", "latest_obs", "message"]) \
        .to_csv(log_p, mode="a", header=not log_p.exists(), index=False)
    print(meta["last_run_summary"])


if __name__ == "__main__":
    main(sys.argv[1:] or None)
