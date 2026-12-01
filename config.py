"""Single source of truth for series metadata, shared by the pipeline and the app."""

START = "2015-01-01"          # sample start shown in every chart
PEG_AED_PER_USD = 3.6725      # CBUAE fixed peg since 1997 (AED per 1 USD)

# Events annotated on oil / rates charts
EVENTS = [
    ("2026-02-28", "Iran conflict / Hormuz closure"),
    ("2026-05-01", "UAE exits OPEC"),
]

# Categorical palette (validated default, light mode): slots used in fixed order
C1, C2, C3 = "#257de0", "#f47230", "#00b894"

FCSC_NSDP = "https://fcsc.gov.ae/national-summary-data/"

SERIES = {
    "gdp": {
        "title": "Real GDP growth: total vs non-oil",
        "section": "Oil shock and growth",
        "units": "% change year on year, constant 2010 prices",
        "freq": "Quarterly",
        "source": "FCSC, National Summary Data Page (quarterly national accounts); IMF World Economic Outlook (annual)",
        "source_url": FCSC_NSDP,
        "transform": "Bars: year-on-year % change of quarterly real GDP (AED mn, constant 2010 prices): "
                     "100 × (Q_t / Q_t−4 − 1). Non-oil GDP = total real GDP minus real gross value added of mining "
                     "and quarrying (ISIC section B, which is crude oil and natural gas extraction in the UAE). "
                     "Dots: IMF World Economic Outlook annual real GDP growth (plotted at mid-year), updated "
                     "automatically each WEO round; years from the WEO vintage year onward are IMF projections.",
        "kind": "bar",
        "plot": [("gdp_total_yoy", "Total real GDP", C1), ("gdp_nonoil_yoy", "Non-oil real GDP", C2)],
        "overlay": ("weo", "weo_gdp_growth", "IMF WEO, annual (hollow = projection)", C3),
        "kpi": ("gdp_nonoil_yoy", "Non-oil GDP, % y/y", "{:+.1f}%"),
    },
    "crude": {
        "title": "UAE crude oil production",
        "section": "Oil shock and growth",
        "units": "Thousand barrels per day (kb/d), crude oil including lease condensate",
        "freq": "Monthly",
        "source": "U.S. Energy Information Administration (EIA), International Energy Statistics",
        "source_url": "https://www.eia.gov/international/data/country/ARE",
        "transform": "None: EIA monthly estimates in kb/d (series INTL.57-1-ARE-TBPD.M), read from EIA's bulk "
                     "download file. The UAE does not publish official monthly crude volumes: it has not reported "
                     "crude production to the JODI-Oil database since 2019, and its OPEC figures end with its exit "
                     "on 1 May 2026. EIA figures are published with a lag of about four months.",
        "kind": "line",
        "plot": [("crude_kbd", "Crude production", C1)],
        "kpi": ("crude_kbd", "Crude output, kb/d", "{:,.0f}"),
        "events": True,
    },
    "brent": {
        "title": "Brent crude oil price",
        "section": "Oil shock and growth",
        "units": "US dollars per barrel, monthly average",
        "freq": "Monthly",
        "source": "IMF Primary Commodity Price System (PCPS), series POILBRE",
        "source_url": "https://data.imf.org/en/datasets/IMF.RES:PCPS",
        "transform": "None: published monthly average price, shown as levels.",
        "kind": "line",
        "plot": [("brent", "Brent", C1)],
        "kpi": ("brent", "Brent, $/bbl", "${:.0f}"),
        "events": True,
    },
    "cpi": {
        "title": "Consumer price inflation",
        "section": "Prices and monetary policy",
        "units": "% change year on year",
        "freq": "Monthly",
        "source": "FCSC, National Summary Data Page (CPI); IMF CPI dataset for 2015–2020 history",
        "source_url": FCSC_NSDP,
        "transform": "Year-on-year % change of the all-items CPI: 100 × (I_t / I_t−12 − 1). Index is 2021 = 100. "
                     "FCSC moved the CPI to a new base (2024 = 100) from January 2026 without publishing an overlap; "
                     "2026 values are linked to the 2021 base by multiplying by the 2024 average of the old index "
                     "(÷100). 2026 inflation rates are therefore approximate (shown dashed).",
        "kind": "line",
        "plot": [("cpi_yoy", "CPI inflation", C1)],
        "kpi": ("cpi_yoy", "CPI, % y/y", "{:+.1f}%"),
        "zero_line": True,
    },
    "rates": {
        "title": "UAE interbank rate vs US Fed policy rate",
        "section": "Prices and monetary policy",
        "units": "% per annum, end of month",
        "freq": "Monthly",
        "source": "EIBOR: CBUAE via FCSC National Summary Data Page; IORB: Federal Reserve Board via FRED",
        "source_url": FCSC_NSDP,
        "transform": "3-month EIBOR, end of month. Fed rate is IOER until 28 Jul 2021 and IORB thereafter (the Fed "
                     "replaced IOER with IORB on 29 Jul 2021), daily data sampled at month end. The CBUAE Base Rate is "
                     "anchored to IORB under the dirham peg; CBUAE does not publish it as a downloadable series, "
                     "so IORB stands in for the policy anchor.",
        "kind": "step",
        "plot": [("eibor_3m", "3-month EIBOR (UAE)", C1), ("fed_iorb", "Fed IOER/IORB (US)", C2)],
        "kpi": ("eibor_3m", "3M EIBOR", "{:.2f}%"),
        "events": True,
    },
    "credit": {
        "title": "Bank credit to the private sector",
        "section": "Prices and monetary policy",
        "units": "% change year on year",
        "freq": "Monthly",
        "source": "CBUAE monetary statistics, via IMF Monetary and Financial Statistics (depository corporations)",
        "source_url": "https://data.imf.org/en/datasets/IMF.STA:MFS_DC",
        "transform": "Year-on-year % change of depository corporations' claims on the private sector (AED): "
                     "100 × (X_t / X_t−12 − 1).",
        "kind": "line",
        "plot": [("private_credit_yoy", "Private credit growth", C1)],
        "zero_line": True,
    },
    "eer": {
        "title": "Dirham nominal and real effective exchange rates",
        "section": "External position",
        "units": "Index, 2020 = 100. A rise means the AED has appreciated against trading partners",
        "freq": "Monthly",
        "source": "Bank for International Settlements (BIS), broad indices (64 economies)",
        "source_url": "https://data.bis.org/topics/EER",
        "transform": "None: BIS indices, 2020 = 100. NEER is a trade-weighted geometric average of bilateral rates; "
                     "REER adjusts NEER for relative consumer prices. AED/USD is fixed at 3.6725 AED per USD, so "
                     "movements reflect the US dollar against the UAE's other trading partners.",
        "kind": "line",
        "plot": [("neer", "Nominal (NEER)", C1), ("reer", "Real, CPI-based (REER)", C2)],
    },
    "reserves": {
        "title": "Official reserve assets",
        "section": "External position",
        "units": "US$ billion, end of month",
        "freq": "Monthly",
        "source": "CBUAE, via FCSC National Summary Data Page (international reserves)",
        "source_url": FCSC_NSDP,
        "transform": "Reserve assets excluding gold plus gold, converted from US$ mn to US$ bn.",
        "kind": "area",
        "plot": [("reserves_usd_bn", "Official reserve assets", C1)],
        "kpi": ("reserves_usd_bn", "Reserves, US$ bn", "${:.0f}bn"),
    },
    "weo": {
        "title": "Real GDP growth, annual (IMF WEO)",
        "chart": False,
        "units": "% change year on year",
        "freq": "Annual",
        "source": "IMF World Economic Outlook (NGDP_RPCH)",
        "source_url": "https://data.imf.org/en/datasets/IMF.RES:WEO",
        "transform": "None.",
        "plot": [("weo_gdp_growth", "Real GDP growth", C3)],
    },
    "fx": {
        "title": "AED per USD (official rate)",
        "chart": False,
        "units": "AED per 1 USD, end of month",
        "freq": "Monthly",
        "source": "CBUAE, via FCSC National Summary Data Page (exchange rates)",
        "source_url": FCSC_NSDP,
        "transform": "None.",
        "plot": [("aed_per_usd", "AED per USD", C1)],
    },
}

SECTIONS = ["Oil shock and growth", "Prices and monetary policy", "External position"]
