# Prompts used to build the dashboard

The dashboard was built with Claude (Anthropic) acting as an AI coding agent. The work ran in two phases: first agreeing the design, then building. Below are the prompts I gave, in order, followed by the consolidated specification the agent built from.

## 1. Prompts (verbatim)

**Prompt 1: task and approach**

> I need to build an international finance country dashboard. Below are the specifications:
> Choose one country whose economy you would like to monitor. Use ChatGPT Codex, Claude Code, or another AI coding agent to build a dashboard that helps answer your question and updates automatically as new data become available.
>
> 1. Select and present your data. Choose 4–8 relevant indicators that will help you visualize the country's performance. Use reliable primary sources, such as central banks, national statistical agencies, or international organizations. Avoid secondary sources such as social media. For each chart, report the units, data frequency, source, and latest observation date. Specify exchange rate quotation conventions and explain any transformations, such as growth rates or rebasing an index. Choose a sample period that provides enough context to interpret recent developments.
> 2. Automate and verify the refresh. Configure the dashboard to retrieve data and update its charts on a regular schedule. Display the date and time of the last successful refresh separately from the latest observation date. Check at least one observation from each series against its original source. Demonstrate a successful refresh using a screenshot or log. A successful refresh need not produce different values if the source has released no new data.
> 3. Submit your work: the dashboard, the prompt, and evidence of verification.
>
> As the country, I want to use UAE. Let's approach it step by step. I want you to first help me finalize stuff like metrics to be included, data sources, rough alignment on layout/UI, sample period etc, platform for development (e.g., Streamlit with GitHub, in-app artifact or something else). Then, after we are aligned on everything, I want you to build the actual dashboard.

**Prompt 2: add an oil-volume indicator**

> I agree with most things. For the indicator, can we add another thing on oil – something that tracks the impact of the current oil crisis in the Middle East, something like UAE crude oil production or exports?

**Prompt 3: platform**

> Let's use GitHub + Streamlit as the platform.

**Prompt 4: hand-off**

> Why don't you just create the files and I'll add them on GitHub myself.

## 2. Consolidated build specification (agreed in the design phase)

- **Country and question:** UAE. "How is the UAE absorbing the 2026 regional oil shock, given that its dollar peg makes it import US Federal Reserve policy?"
- **Indicators (8):** real GDP growth (total vs non-oil); an oil-volume measure; Brent price; CPI inflation; UAE short rates vs the Fed's policy rate; private-sector credit growth; BIS nominal and real effective exchange rates; official reserve assets. The AED/USD peg is shown as a KPI tile, not a chart, because it is a flat line.
- **Sources:** primary only. FCSC (national statistics office), CBUAE (central bank), IMF, BIS, US Federal Reserve. Machine-readable, keyless endpoints so the refresh runs unattended.
- **Every chart shows:** units, frequency, source with a link, latest observation date, and a "method" note with transformations and quotation conventions.
- **Sample:** January 2015 to latest, with 2Y, 5Y and since-2015 range toggles.
- **Layout:** header with the guiding question and last-successful-refresh timestamp; KPI strip; three sections (oil shock and growth; prices and monetary policy; external position); data notes table; refresh log.
- **Platform:** Python pipeline run by a daily GitHub Actions schedule, which commits CSVs plus a refresh log to the repo; Streamlit Community Cloud front end.
- **Robustness:** each series fetched independently; a failed fetch keeps the last good data and flags the chart "stale"; every run appends to `logs/refresh_log.csv`.

## 3. Decisions the agent made during the build (and why)

- **Oil volumes:** the UAE has not reported crude production or exports to the JODI-Oil database since 2019 (2019 onward is blank), and its OPEC figures end with its exit on 1 May 2026. The chart uses EIA's monthly UAE crude production estimates from EIA's keyless bulk file. (A first version used FCSC's quarterly oil-sector GVA; it was replaced after FCSC proved unreachable from GitHub.)
- **Quarterly GDP:** only FCSC publishes it as an original source (IMF quarterly datasets have no UAE data; WEO and World Bank are annual; GCC-Stat republishes with a long lag). The chart keeps FCSC's quarterly series and adds IMF WEO annual growth, which refreshes automatically.
- **Policy rate:** the CBUAE Base Rate is anchored to the Fed's IORB but isn't published as a downloadable series. The chart shows CBUAE's 3-month EIBOR (via FCSC) against IOER/IORB.
- **CPI rebasing:** FCSC switched the CPI to a 2024 = 100 base in January 2026 without an overlap. 2026 values are linked using the 2024 average of the old index, and 2026 inflation is flagged as an estimate (dashed line).
- **FCSC access from the cloud:** FCSC's site blocks GitHub's servers (Cloudflare bot protection, HTTP 403). The pipeline falls back to IMF datasets carrying the same CBUAE/FCSC data where they exist. FCSC-only series keep the last successfully fetched values and are flagged on the dashboard. See VERIFICATION.md §3.

## 4. Follow-up prompts during the build (verbatim)

> uploaded — streamlit link … it doesn't show any data

> done – it now says 4/9 series fetched successfully

> why can't we replace GDP and oil output with different sources? I do not believe that FCSC can be the only source for GDP data specifically

