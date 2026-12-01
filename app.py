"""UAE macro monitor: Streamlit dashboard.

Data are fetched on a schedule by GitHub Actions (pipeline/fetch_all.py) and
committed to data/. This app only reads those files, so it always shows the
result of the last refresh.
"""
import json
import pathlib
from datetime import datetime, timezone, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import SERIES, SECTIONS, EVENTS, PEG_AED_PER_USD

ROOT = pathlib.Path(__file__).parent
DATA = ROOT / "data"
GST = timezone(timedelta(hours=4))
REPO = "https://github.com/daksharora1998-png/UAE_Country_Dashboard"

st.set_page_config(page_title="UAE macro monitor", page_icon="📈", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 3rem; max-width: 1500px;}
      .meta {font-size: 0.78rem; opacity: 0.75; line-height: 1.5; margin-top: -0.5rem;}
      .meta a {color: inherit;}
      .warn {color: #b5651d; font-weight: 600;}
      .err {color: #c0392b; font-weight: 600;}
      .refresh {text-align: right; font-size: 0.85rem; line-height: 1.5;}
      .refresh b {font-size: 1.05rem;}
      h3 {margin-bottom: 0 !important; font-size: 1.1rem !important;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------- data loading ----------
@st.cache_data(ttl=600)
def load_meta():
    p = DATA / "meta.json"
    return json.loads(p.read_text()) if p.exists() else {}


@st.cache_data(ttl=600)
def load_series(sid):
    p = DATA / f"{sid}.csv"
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p, parse_dates=["date"]).sort_values("date")


@st.cache_data(ttl=600)
def load_log():
    p = ROOT / "logs" / "refresh_log.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def fmt_ts(iso):
    if not iso:
        return "not yet"
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{t.astimezone(GST):%d %b %Y, %H:%M} GST ({t:%H:%M} UTC)"


def fmt_obs(sid, ts):
    if ts is None or pd.isna(ts):
        return "n/a"
    f = SERIES[sid]["freq"]
    if f.startswith("Quarterly"):
        return f"{ts.year} Q{(ts.month - 1) // 3 + 1}"
    if f.startswith("Annual"):
        return f"{ts.year}"
    if f.startswith("Monthly"):
        return f"{ts:%b %Y}"
    return f"{ts:%d %b %Y}"


def latest_obs(sid, col=None):
    df = load_series(sid)
    if df.empty:
        return None
    if col:
        df = df[df[col].notna()]
    if "projection" in df:
        df = df[~df["projection"].astype(bool)]
    return df["date"].max() if not df.empty else None


meta = load_meta()
smeta = meta.get("series", {})

# ---------- header ----------
left, right = st.columns([2.6, 1.4])
with left:
    st.title("UAE macro monitor")
    st.markdown(
        "**Guiding question:** How is the UAE absorbing the 2026 regional oil shock, given that its "
        "dollar peg makes it import US Federal Reserve policy?"
    )
with right:
    summary = meta.get("last_run_summary", "")
    n_stale = sum(smeta.get(k, {}).get("status") != "ok" for k in SERIES)
    st.markdown(
        f"<div class='refresh'>Last successful data refresh<br><b>{fmt_ts(meta.get('last_successful_refresh_utc'))}</b><br>"
        f"Latest run: {fmt_ts(meta.get('last_run_utc'))} · {summary}"
        f"{f' · <span class=warn>{n_stale} shown from an earlier fetch</span>' if n_stale else ''}<br>"
        f"Schedule: daily at 06:00 GST (GitHub Actions)<br>"
        f"<i>Refresh time is when data were fetched; each chart shows its own latest observation date.</i></div>",
        unsafe_allow_html=True,
    )

# ---------- KPI strip ----------
kpis = [("fx", "aed_per_usd", "AED per USD", "{:.4f}")] + [
    (sid, *s["kpi"]) for sid, s in SERIES.items() if "kpi" in s
]
cols = st.columns(len(kpis))
for c, (sid, col, label, fmt) in zip(cols, kpis):
    df = load_series(sid)
    if df.empty or col not in df or df[col].dropna().empty:
        val = PEG_AED_PER_USD if sid == "fx" else None
        c.metric(label, fmt.format(val) if val else "n/a")
        continue
    d = df[["date", col]].dropna()
    last = d.iloc[-1]
    prev = d.iloc[-2] if len(d) > 1 else None
    delta = None if prev is None or sid == "fx" else f"{last[col] - prev[col]:+.2f} vs prior period"
    c.metric(label, fmt.format(last[col]), delta=delta, delta_color="off",
             help=f"Latest observation: {fmt_obs(sid, last['date'])}. Source: {SERIES[sid]['source']}")
    c.caption(fmt_obs(sid, last["date"]))

# ---------- range control ----------
rng = st.radio("Time range", ["2Y", "5Y", "Since 2015"], index=2, horizontal=True)
today = pd.Timestamp.today().normalize()
start = {"2Y": today - pd.DateOffset(years=2), "5Y": today - pd.DateOffset(years=5),
         "Since 2015": pd.Timestamp("2015-01-01")}[rng]


# ---------- chart builder ----------
def make_chart(sid):
    s = SERIES[sid]
    df = load_series(sid)
    if df.empty:
        return None
    df = df[df["date"] >= start]
    fig = go.Figure()
    traces = [(c, n, colr) for c, n, colr in s["plot"] if c in df and df[c].notna().any()]
    for c, name, color in traces:
        d = df[["date", c] + (["linked_estimate"] if "linked_estimate" in df else [])].dropna(subset=[c])
        if s["kind"] in ("bar", "bar1"):
            q = d["date"].dt.year.astype(str) + " Q" + d["date"].dt.quarter.astype(str)
            fig.add_bar(x=d["date"], y=d[c], name=name, marker_color=color, customdata=q,
                        hovertemplate="%{customdata}: %{y:,.1f}<extra>" + name + "</extra>")
            continue
        shape = "hv" if (s["kind"] == "step" and c == "fed_iorb") else "linear"
        if "linked_estimate" in d and d["linked_estimate"].any():
            solid = d[~d["linked_estimate"]]
            est = d[d["linked_estimate"]]
            est = pd.concat([solid.tail(1), est])           # join the two segments
            fig.add_scatter(x=solid["date"], y=solid[c], name=name, mode="lines",
                            line=dict(color=color, width=2), hovertemplate="%{y:.2f}<extra>" + name + "</extra>")
            fig.add_scatter(x=est["date"], y=est[c], name=name + " (2026, linked estimate)", mode="lines",
                            line=dict(color=color, width=2, dash="dash"),
                            hovertemplate="%{y:.2f}<extra>Linked estimate</extra>")
            continue
        fig.add_scatter(
            x=d["date"], y=d[c], name=name, mode="lines",
            line=dict(color=color, width=2, shape=shape),
            fill="tozeroy" if s["kind"] == "area" else None,
            fillcolor="rgba(37,125,224,0.12)" if s["kind"] == "area" else None,
            hovertemplate="%{y:,.2f}<extra>" + name + "</extra>",
        )
    if s.get("overlay"):
        oid, ocol, oname, ocolor = s["overlay"]
        o = load_series(oid)
        if not o.empty and ocol in o:
            o = o[(o["date"] >= start) & (o["date"].dt.year <= today.year + 1)].dropna(subset=[ocol])
            proj = o["projection"].astype(bool) if "projection" in o else pd.Series(False, index=o.index)
            fig.add_scatter(
                x=o["date"], y=o[ocol], name=oname, mode="lines+markers",
                line=dict(color=ocolor, width=1.5, dash="dot"),
                marker=dict(size=8, color=[("rgba(0,0,0,0)" if p else ocolor) for p in proj],
                            line=dict(color=ocolor, width=2)),
                customdata=[f"{d.year}{' (IMF projection)' if p else ''}" for d, p in zip(o["date"], proj)],
                hovertemplate="%{customdata}: %{y:.1f}%<extra>IMF WEO</extra>",
            )
    if s.get("zero_line") or s["kind"] == "bar":
        fig.add_hline(y=0, line=dict(color="#999", width=1))
    if s.get("events"):
        # shaded band from the start of the 2026 conflict; dotted line at the UAE's OPEC exit
        (d0, _), (d1, _) = EVENTS
        x_end = max(df["date"].max(), pd.Timestamp(d1)) + pd.Timedelta(days=20)
        fig.add_vrect(x0=d0, x1=x_end, fillcolor="#888", opacity=0.12, line_width=0, layer="below")
        fig.add_vline(x=pd.Timestamp(d1).timestamp() * 1000, line=dict(color="#888", width=1, dash="dot"))
    fig.update_layout(
        height=290, margin=dict(l=4, r=4, t=28, b=4),
        hovermode="x unified", barmode="group", bargap=0.2,
        showlegend=len(fig.data) > 1,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, font=dict(size=11)),
        xaxis=dict(showgrid=False), yaxis=dict(zeroline=False),
    )
    return fig


def card(sid):
    s = SERIES[sid]
    m = smeta.get(sid, {})
    with st.container(border=True):
        st.markdown(f"### {s['title']}")
        fig = make_chart(sid)
        if fig is None:
            st.warning("No data yet: this series has not been fetched successfully.")
        else:
            st.plotly_chart(fig, width="stretch", theme="streamlit",
                            config={"displayModeBar": False})
        status = m.get("status", "missing")
        badge = ""
        if status == "stale":
            badge = (f"<br><span class='warn'>Latest automatic fetch failed (source blocked the request); "
                     f"showing data fetched {fmt_ts(m.get('last_ok_utc'))}</span>")
        elif status in ("error", "missing"):
            badge = "<br><span class='err'>Not available yet</span>"
        elif m.get("note"):
            badge = f"<br><span class='warn'>{m['note']}</span>"
        st.markdown(
            f"<div class='meta'><b>Units:</b> {s['units']}<br><b>Frequency:</b> {s['freq']} · "
            f"<b>Latest observation:</b> {fmt_obs(sid, latest_obs(sid, s['plot'][0][0]))}<br>"
            f"<b>Source:</b> <a href='{s['source_url']}' target='_blank'>{s['source']}</a>{badge}"
            + ("<br><i>Shaded: since the Iran conflict began (28 Feb 2026). Dotted line: UAE exit from OPEC "
               "(1 May 2026).</i>" if s.get("events") else "") + "</div>",
            unsafe_allow_html=True,
        )
        with st.expander("Method and conventions"):
            st.caption(s["transform"])
            if m.get("source_detail"):
                st.caption(f"Last fetched from: {m['source_detail']}")
            if m.get("message"):
                st.caption(f"Latest fetch error: {m['message']}")


for sec in SECTIONS:
    st.subheader(sec)
    ids = [k for k, v in SERIES.items() if v.get("section") == sec]
    for c, sid in zip(st.columns(len(ids)), ids):
        with c:
            card(sid)

# ---------- notes and refresh log ----------
st.divider()
st.subheader("Data notes")
st.markdown(
    "- **Exchange rate convention:** the dirham is quoted as **AED per 1 USD**, fixed by the CBUAE at 3.6725 "
    "since 1997. For the BIS effective exchange rates, a **rise means AED appreciation** against trading partners.\n"
    "- **Sample period:** January 2015 onward (2014 is kept in the files so y/y rates start in 2015). It covers the "
    "2015–16 oil price crash, COVID, the 2022 oil boom and Fed hiking cycle, and the 2026 regional shock.\n"
    "- **Transformations:** growth rates are year-on-year % changes computed from published levels; no seasonal "
    "adjustment is applied. Each chart's *Method and conventions* panel gives the exact formula.\n"
    f"- **Verification:** one observation per series was checked against its original source; see "
    f"[VERIFICATION.md]({REPO}/blob/main/VERIFICATION.md)."
)
rows = []
for k, s in SERIES.items():
    rows.append({"Series": s["title"], "Units": s["units"], "Frequency": s["freq"],
                 "Latest observation": fmt_obs(k, latest_obs(k, s["plot"][0][0])),
                 "Status": smeta.get(k, {}).get("status", "missing"), "Source": s["source"]})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

st.subheader("Refresh log")
log = load_log()
if log.empty:
    st.info("No refresh runs logged yet.")
else:
    runs = log.groupby("run_utc").agg(series_ok=("status", lambda x: int((x == "ok").sum())),
                                      series_total=("status", "size")).reset_index()
    runs = runs.sort_values("run_utc", ascending=False).head(15)
    l1, l2 = st.columns([1, 2])
    l1.caption("Runs (most recent first)")
    l1.dataframe(runs, hide_index=True, width="stretch")
    l2.caption("Per-series detail, latest run")
    l2.dataframe(log[log["run_utc"] == log["run_utc"].max()], hide_index=True, width="stretch")
st.caption(f"Full history: [logs/refresh_log.csv]({REPO}/blob/main/logs/refresh_log.csv) · "
           f"[GitHub Actions runs]({REPO}/actions/workflows/refresh.yml)")
