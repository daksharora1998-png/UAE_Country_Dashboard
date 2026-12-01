# UAE macro monitor

An auto-refreshing Streamlit dashboard tracking the UAE economy, built for an international finance course.

**Guiding question:** How is the UAE absorbing the 2026 regional oil shock, given that its dollar peg makes it import US Federal Reserve policy?

## What it shows

| # | Chart | Units | Frequency | Source |
|---|---|---|---|---|
| 1 | Real GDP growth: total vs non-oil (+ IMF WEO annual) | % y/y, constant 2010 prices | Quarterly (WEO annual) | FCSC National Summary Data Page; IMF WEO |
| 2 | UAE crude oil production | kb/d | Monthly | U.S. EIA International Energy Statistics (bulk file) |
| 3 | Brent crude oil price | US$/bbl, monthly average | Monthly | IMF Primary Commodity Price System |
| 4 | CPI inflation | % y/y | Monthly | FCSC (IMF CPI dataset for pre-2021 history) |
| 5 | 3-month EIBOR vs Fed IOER/IORB | % p.a., end of month | Monthly | CBUAE via FCSC; Federal Reserve via FRED |
| 6 | Bank credit to the private sector | % y/y | Monthly | CBUAE via IMF Monetary and Financial Statistics |
| 7 | Nominal and real effective exchange rates | Index 2020 = 100, rise = AED appreciation | Monthly | BIS |
| 8 | Official reserve assets | US$ bn | Monthly | CBUAE via FCSC National Summary Data Page |

KPI strip: AED per USD (official CBUAE rate via FCSC; quoted as AED per 1 USD, fixed at 3.6725), plus the latest value of the main series.

Sample period: January 2015 onward.

## How the refresh works

```
GitHub Actions (daily 02:00 UTC = 06:00 GST, or "Run workflow")
  └─ pipeline/fetch_all.py
       ├─ downloads each series from its primary source
       ├─ writes data/<series>.csv and data/meta.json (per-series status, latest observation, fetch time)
       └─ appends one row per series to logs/refresh_log.csv
  └─ commits data/ and logs/ back to the repo
Streamlit Community Cloud redeploys on the new commit → app.py reads the files
```

- FCSC's website blocks GitHub's servers (Cloudflare, HTTP 403). Reserves, the AED/USD rate and CPI history fall back to IMF datasets carrying the same CBUAE/FCSC data. FCSC-only series keep their last successfully fetched values and are flagged on the chart. See `VERIFICATION.md`.
- Each series is fetched independently. If a source is down, the previous data are kept and the chart is flagged "stale". One failing site can't blank the dashboard.
- The header shows the **last successful refresh** (when the data were fetched). Each chart separately shows its **latest observation date** (the period the newest data point refers to).

## Files

| Path | Purpose |
|---|---|
| `app.py` | Streamlit dashboard |
| `config.py` | Series metadata: titles, units, sources, transformations |
| `pipeline/fetch_all.py` | Data fetcher, run by GitHub Actions |
| `.github/workflows/refresh.yml` | Scheduled refresh job |
| `data/`, `logs/` | Written by the pipeline; don't edit by hand |
| `PROMPT.md` | Prompts used to build the dashboard with an AI coding agent |
| `VERIFICATION.md` | Data checks against original sources and refresh evidence |

## Run locally

```bash
pip install -r requirements.txt
python pipeline/fetch_all.py      # fetch data
streamlit run app.py
```
