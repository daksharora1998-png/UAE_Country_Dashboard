# Verification

## 1. Data checks: one observation per series against its original source

Each row compares the value stored in `data/<series>.csv` with the value in the original source. Where a separate official publication exists (for example an FCSC press release), the check uses that too, so the transformation is verified and not just the download. Checked on 30 Nov 2026.

| Series | Observation checked | Dashboard value (`data/`) | Original source value | Source checked | Match |
|---|---|---|---|---|---|
| Real GDP, total | 2026 Q2 level and y/y | 476,911 AED mn; −2.10% y/y | FCSC: real GDP AED 476.9 bn in Q2 2026, −2.1% y/y | FCSC NSDP file `NAG_UAE.xml` (NGDP_PA_R_XDC) and FCSC H1 2026 GDP release (WAM / Gulf News, 9 Oct 2026) | ✅ |
| Real GDP, non-oil | 2026 Q1 y/y | +4.82% | FCSC: non-oil GDP +4.8% in Q1 2026 (total +3.0%; dashboard +2.99%) | FCSC Q1 2026 GDP release (WAM, 4 Aug 2026) | ✅ |
| Non-oil split (oil GVA) | 2026 H1 (Q1+Q2) | Oil GVA 199.8 AED bn → non-oil share 79.2% of 961.9 bn | FCSC: H1 2026 real GDP AED 961.9 bn, non-oil share 79.2% | FCSC NSDP `NAG_UAE.xml` (NGDPVA_R_ISIC4_B_XDC) and FCSC H1 2026 release | ✅ |
| Real GDP growth, annual (IMF WEO) | 2026 (projection) | −3.90% | −3.904117 (WEO vintage 29 Sep 2026) | IMF WEO API, ARE.NGDP_RPCH.A | ✅ |
| UAE crude oil production | Jul 2026; Mar and Jun 2026 | 4,210 kb/d (Mar 2,150; Jun 4,170) | EIA: 4,210 (Mar 2,150; Jun 4,170). Consistent with reports of record UAE output of about 4.1 mb/d in June 2026, nearly double March | EIA bulk file `INTL.zip`, series INTL.57-1-ARE-TBPD.M (updated 9 Nov 2026) | ✅ (confirm after first run) |
| Brent | Oct 2026 | 108.41 US$/bbl | 108.4127 | IMF PCPS API, series G001.POILBRE.USD.M | ✅ |
| CPI inflation | Dec 2025 y/y (last month on the published 2021 base) | +2.04% (index 111.08) | +2.04% y/y, index 111.08 | FCSC NSDP `CPI_UAE.xml` (PCPI_IX, base 2021); FCSC Dec 2025 CPI release as reported by Trading Economics | ✅ |
| 3-month EIBOR | Sep 2026, end of month | 4.318% | 4.31829 | FCSC NSDP `INR.xml` (ARE_EIBOR_ENDE_PA, CBUAE data) | ✅ |
| Fed IORB | Sep 2026 change and latest | 3.65% → 3.90% from Sep 2026; 3.90% in Dec 2026 | IORB 3.65 on 16 Sep, 3.90 from 17 Sep 2026; 3.90 on 1 Dec 2026 | Federal Reserve Board Data Download Program, PRATES (RESBM_N.D). Consistent with CBUAE raising its Base Rate on 16 Sep 2026 and holding it at 3.9% on 28 Oct 2026 | ✅ |
| Private credit | Aug 2026 stock | 1,666.12 AED bn (+12.4% y/y) | 1,666,116,901,023 AED | IMF MFS_DC API, ARE.DCORP_A_ACO_PS.XDC.M (CBUAE data) | ✅ |
| NEER | Oct 2026 | 109.35 | 109.35 | BIS API, WS_EER M.N.B.AE | ✅ |
| REER | Oct 2026 | 95.07 | 95.07 | BIS API, WS_EER M.R.B.AE | ✅ |
| Official reserves | Sep 2026 | 264.23 US$ bn | 264.227 US$ bn (IMF International Liquidity, TRGMV); FCSC: 254,203.6 + gold 10,023.5 = 264,227.1 US$ mn | IMF IL API, ARE.TRGMV_REVS.USD.M; FCSC NSDP `ILV.xml` | ✅ |
| AED per USD | Sep/Oct 2026 | 3.6725 | 3.6725 (AED per 1 USD) | FCSC NSDP `EXR.xml` (ENDE_XDC_USD_RATE); IMF ER ARE.XDC_USD.EOP_RT.M | ✅ |

## 2. Refresh evidence

- **Schedule:** `.github/workflows/refresh.yml` runs daily at 02:00 UTC (06:00 GST), and on demand from **Actions → refresh-data → Run workflow**.
- **Log:** every run appends one row per series to [`logs/refresh_log.csv`](logs/refresh_log.csv) (run time, status, rows, latest observation, error message). The dashboard shows this log at the bottom of the page.
- **Run history:** [GitHub Actions → refresh-data](../../actions/workflows/refresh.yml). Each successful run ends with a commit by `github-actions[bot]` titled `data: scheduled refresh <timestamp>`.
- **Screenshot:** *(add a screenshot of a green refresh-data run and the matching bot commit here)*

A run counts as successful when it completes and updates the data. A run can succeed without changing any values if no source has published new data since the last run.

## 3. Known limitation: FCSC blocks automated requests from cloud servers

FCSC's website sits behind Cloudflare bot protection, and it returns `403 Forbidden` to GitHub's servers. The first scheduled run (30 Nov 2026, 23:37 UTC) updated 4 of 9 series for this reason. The pipeline handles it in three ways, all visible on the dashboard:

1. **Official fallbacks, where they exist:** reserves (IMF International Liquidity), the AED/USD rate (IMF Exchange Rates) and CPI history (IMF CPI). These carry the same CBUAE/FCSC data, republished by the IMF.
2. **FCSC-only series** (quarterly GDP and its non-oil split, EIBOR, 2026 CPI): the series were seeded by running the same pipeline code on FCSC's files fetched through a normal browser on 30 Nov 2026. Each scheduled run still tries FCSC first. While it is blocked, the chart shows a "latest automatic fetch failed; showing data fetched <date>" notice instead of silently presenting old data as fresh.
3. **Alternatives checked for quarterly GDP:** the IMF's quarterly national accounts datasets (QNEA, QGDP_WCA) carry no UAE data. The IMF WEO and World Bank publish annual figures only. GCC-Stat republishes FCSC's quarterly GDP months later, and its data portal returned errors (HTTP 502) on 30 Nov 2026. FCSC is the only original quarterly source, so the GDP chart adds the automatically refreshed IMF WEO annual growth series alongside it.
4. **Nothing goes blank:** values fetched in a run always take precedence, and anything a source didn't return is carried forward from the last successful fetch.
