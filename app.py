"""Streamlit review application for the SDG 4 Education Survey pipeline.

The same functions the command line calls are exposed here so that a
methodologist or a regional adviser can run a validation round, inspect every
finding and download the country review reports without touching Python.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from sdg4_pipeline import __version__
from sdg4_pipeline.i18n import languages
from sdg4_pipeline.indicators import PARITY_BAND, compute, definitions, parity_status
from sdg4_pipeline.ingest import read_folder
from sdg4_pipeline.reports import country_report, country_report_html
from sdg4_pipeline.schema import BANDS_BY_CODE, LEVELS_BY_CODE, default_round
from sdg4_pipeline.sources.worldbank import build as build_snapshot
from sdg4_pipeline.submissions import generate_submissions
from sdg4_pipeline.templates import build_template
from sdg4_pipeline.validation import load_rules, quality_control_checklist, validate_all

st.set_page_config(
    page_title="SDG 4 Education Survey — data review",
    page_icon="📊",
    layout="wide",
)

PALETTE = ["#1F4E79", "#2E86AB", "#E8A33D", "#A63D40", "#6B8F71", "#8C6A9E"]
STATUS_COLOUR = {"blocked": "#C0504D", "review": "#D9A441", "cleared": "#4F8A5B"}

st.markdown(
    """
    <style>
      .block-container {padding-top: 2.2rem; max-width: 1400px;}
      h1, h2, h3 {color: #1F4E79;}
      [data-testid="stMetricValue"] {font-size: 1.6rem;}
      .pill {display:inline-block;padding:.1rem .55rem;border-radius:999px;
             font-size:.78rem;font-weight:600;color:#fff;}
    </style>
    """,
    unsafe_allow_html=True,
)


# --- data loading ----------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_from_folder(folder: str, mtime_key: float):
    submissions, read_log = read_folder(folder)
    return submissions, read_log


@st.cache_data(show_spinner=False)
def analyse(submissions: pd.DataFrame, reference_years: tuple[int, ...]):
    reference = build_snapshot().reference
    findings = validate_all(
        submissions, reference_years=reference_years, reference=reference
    )
    indicators = compute(submissions)
    countries = sorted(submissions["country"].dropna().unique())
    checklist = quality_control_checklist(findings, countries)
    return findings, indicators, checklist


def folder_signature(folder: Path) -> float:
    if not folder.exists():
        return 0.0
    return sum(p.stat().st_mtime for p in folder.glob("*.xlsx"))


def level_name(code) -> str:
    """Readable name for a level code or an age-band code."""
    text = str(code)
    if text in LEVELS_BY_CODE:
        return LEVELS_BY_CODE[text].label
    if text in BANDS_BY_CODE:
        return f"Ages {BANDS_BY_CODE[text].label}"
    return text


def for_display(frame: pd.DataFrame) -> pd.DataFrame:
    """Cast mixed-type columns to text so Arrow can serialise them cleanly."""
    out = frame.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(lambda v: "" if pd.isna(v) else str(v))
    return out


def status_pill(status: str) -> str:
    colour = STATUS_COLOUR.get(status, "#777")
    return f"<span class='pill' style='background:{colour}'>{status}</span>"


# --- sidebar: data source --------------------------------------------------
survey = default_round(2024)
st.sidebar.title("SDG 4 Survey review")
st.sidebar.caption(f"pipeline v{__version__} · {survey.name}")
st.sidebar.caption(
    "Data: World Bank Open Data — UNESCO Institute for Statistics education "
    "series and UN World Population Prospects, retrieved 26 November 2026."
)

source = st.sidebar.radio(
    "Submissions", ["Demo folder", "Upload workbooks"], label_visibility="collapsed"
)

folder: Path | None = None
if source == "Demo folder":
    folder = Path(st.sidebar.text_input("Folder", "data/submissions"))
    if not folder.exists() or not list(folder.glob("*.xlsx")):
        st.sidebar.warning("No workbooks found.")
        if st.sidebar.button("Build country submissions", type="primary"):
            with st.spinner("Filling six country workbooks from the data snapshot…"):
                generate_submissions(folder, survey=survey)
            st.rerun()
        st.stop()
else:
    uploads = st.sidebar.file_uploader(
        "Country workbooks", type="xlsx", accept_multiple_files=True
    )
    if not uploads:
        st.info("Upload one or more completed country templates to start a review.")
        st.stop()
    tmp = Path(tempfile.mkdtemp(prefix="sdg4_upload_"))
    for up in uploads:
        (tmp / up.name).write_bytes(up.getbuffer())
    folder = tmp

submissions, read_log = load_from_folder(str(folder), folder_signature(folder))
if submissions.empty:
    st.error("No data could be read from these workbooks.")
    st.dataframe(read_log, width="stretch")
    st.stop()

findings, indicators, checklist = analyse(submissions, tuple(survey.reference_years))
countries = sorted(submissions["country"].dropna().unique())

page = st.sidebar.radio(
    "View",
    ["Release overview", "Country review", "Validation rules", "Indicator explorer", "Templates"],
)
st.sidebar.divider()
st.sidebar.metric("Workbooks read", len(read_log))
st.sidebar.metric("Values ingested", f"{len(submissions):,}")


# --- 1. release overview ---------------------------------------------------
if page == "Release overview":
    st.title("Release overview")
    st.caption(
        "Status of every country submission in this round, against the validation "
        "rules recorded in `config/validation_rules.yaml`. Every figure comes from "
        "published data; the findings below are real."
    )

    errors = int((findings["severity"] == "error").sum())
    warnings = int((findings["severity"] == "warning").sum())
    cleared = int((checklist["status"] == "cleared").sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Countries", len(countries))
    c2.metric("Cleared for release", f"{cleared} / {len(countries)}")
    c3.metric("Errors", errors)
    c4.metric("Warnings", warnings)

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Quality control checklist")
        st.dataframe(
            checklist,
            width="stretch",
            hide_index=True,
            column_config={
                "country": "Country",
                "errors": st.column_config.NumberColumn("Errors", width="small"),
                "warnings": st.column_config.NumberColumn("Warnings", width="small"),
                "status": "Status",
                "rules_triggered": "Rules triggered",
            },
        )
    with right:
        st.subheader("Findings by rule")
        if findings.empty:
            st.success("No findings: every submission passed all rules.")
        else:
            counts = (
                findings.groupby(["rule_id", "severity"], as_index=False)
                .size()
                .rename(columns={"size": "findings"})
            )
            fig = px.bar(
                counts, x="findings", y="rule_id", color="severity", orientation="h",
                color_discrete_map={"error": "#C0504D", "warning": "#D9A441", "info": "#2E86AB"},
            )
            fig.update_layout(
                height=330, margin=dict(l=0, r=0, t=10, b=0),
                yaxis_title="", xaxis_title="findings", legend_title="",
                plot_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig, width="stretch")

    st.subheader("Read log")
    st.dataframe(read_log, width="stretch", hide_index=True)


# --- 2. country review -----------------------------------------------------
elif page == "Country review":
    st.title("Country review")
    country = st.selectbox("Country", countries)
    sub_f = findings[findings["country"] == country]
    sub_i = indicators[indicators["country"] == country]
    row = checklist[checklist["country"] == country].iloc[0]

    c1, c2, c3 = st.columns([2, 1, 1])
    c1.markdown(f"### {country} &nbsp; {status_pill(row['status'])}", unsafe_allow_html=True)
    c2.metric("Errors", int(row["errors"]))
    c3.metric("Warnings", int(row["warnings"]))

    st.subheader("Validation findings")
    if sub_f.empty:
        st.success("This submission passed every rule.")
    else:
        cols = ["rule_id", "severity", "block", "level", "age", "year",
                "observed", "expected", "message"]
        st.dataframe(
            for_display(sub_f.loc[:, [c for c in cols if c in sub_f.columns]]),
            width="stretch", hide_index=True,
        )

    st.subheader("Indicator time series")
    defs = definitions()
    choices = sorted(sub_i["indicator"].unique())
    default = [i for i in ("GER", "OOSR", "PTR") if i in choices] or choices[:1]
    picked = st.multiselect("Indicators", choices, default=default)
    if picked:
        plot = sub_i[(sub_i["indicator"].isin(picked)) & (sub_i["sex"] == "total")].copy()
        plot["level_name"] = plot["level"].map(level_name)
        fig = px.line(
            plot.sort_values("year"), x="year", y="value", color="level_name",
            facet_col="indicator", facet_col_wrap=3, markers=True,
            color_discrete_sequence=PALETTE,
        )
        fig.update_layout(
            height=320 * max(1, (len(picked) + 2) // 3),
            margin=dict(l=0, r=0, t=40, b=0), legend_title="",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        fig.update_yaxes(matches=None, title="")
        fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
        st.plotly_chart(fig, width="stretch")

    st.subheader("Gender parity (SDG 4.5.1)")
    parity = sub_i[
        sub_i["indicator"].str.startswith("GPIA_")
        & (sub_i["year"] == survey.reference_years[-1])
    ].copy()
    if parity.empty:
        st.caption("No parity index could be computed for the latest reference year.")
    else:
        parity["assessment"] = parity["value"].map(parity_status)
        parity["level_name"] = parity["level"].map(level_name)
        fig = px.scatter(
            parity, x="value", y="level_name", color="indicator",
            color_discrete_sequence=PALETTE,
        )
        fig.add_vrect(
            x0=PARITY_BAND[0], x1=PARITY_BAND[1],
            fillcolor="#6B8F71", opacity=0.14, line_width=0,
            annotation_text="parity band", annotation_position="top left",
        )
        fig.update_traces(marker=dict(size=12))
        fig.update_layout(
            height=320, margin=dict(l=0, r=0, t=20, b=0), legend_title="",
            xaxis_title="female / male", yaxis_title="", plot_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, width="stretch")
        st.dataframe(
            parity.loc[:, ["indicator", "level_name", "value", "assessment"]]
            .round({"value": 3}).rename(columns={"level_name": "level"}),
            width="stretch", hide_index=True,
        )

    st.subheader("Download the review report")
    out = Path(tempfile.mkdtemp(prefix="sdg4_report_"))
    xlsx = country_report(
        country, indicators, findings,
        reference_year=survey.reference_years[-1], output_dir=out, release=survey.name,
    )
    html_path = country_report_html(
        country, indicators, findings,
        reference_year=survey.reference_years[-1], output_dir=out, release=survey.name,
    )
    d1, d2 = st.columns(2)
    d1.download_button(
        "Excel review report", xlsx.read_bytes(), file_name=xlsx.name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )
    d2.download_button(
        "HTML review report", html_path.read_bytes(), file_name=html_path.name,
        mime="text/html", width="stretch",
    )


# --- 3. validation rules ---------------------------------------------------
elif page == "Validation rules":
    st.title("Validation rules")
    st.caption(
        "Rules are declared in configuration, not hard-coded, so thresholds can be "
        "tuned between rounds without changing the code."
    )
    rules = load_rules()
    catalogue = pd.DataFrame(
        [
            {
                "id": r["id"],
                "check": r["check"],
                "severity": r["severity"],
                "applies to": ", ".join(r.get("blocks", [])) or "all blocks",
                "description": r["message"],
            }
            for r in rules
        ]
    )
    st.dataframe(catalogue, width="stretch", hide_index=True)

    st.subheader("Findings")
    if findings.empty:
        st.success("No findings in this round.")
    else:
        f1, f2 = st.columns(2)
        sev = f1.multiselect(
            "Severity", sorted(findings["severity"].unique()),
            default=sorted(findings["severity"].unique()),
        )
        rid = f2.multiselect("Rule", sorted(findings["rule_id"].unique()))
        view = findings[findings["severity"].isin(sev)]
        if rid:
            view = view[view["rule_id"].isin(rid)]
        st.dataframe(for_display(view), width="stretch", hide_index=True)
        st.download_button(
            "Download findings (CSV)",
            view.to_csv(index=False).encode("utf-8"),
            file_name="findings.csv", mime="text/csv",
        )


# --- 4. indicator explorer -------------------------------------------------
elif page == "Indicator explorer":
    st.title("Indicator explorer")
    defs = definitions()
    choices = sorted(i for i in indicators["indicator"].unique() if not i.startswith("GPIA_"))
    c1, c2 = st.columns([1, 1])
    indicator = c1.selectbox(
        "Indicator", choices, index=choices.index("GER") if "GER" in choices else 0
    )
    year = c2.selectbox(
        "Year", sorted(indicators["year"].unique(), reverse=True)
    )
    meta = defs.get(indicator, {})
    if meta:
        st.info(f"**{meta.get('name', indicator)}** — {meta.get('formula','')}  \n"
                f"SDG 4 link: {meta.get('sdg4','—')}. {meta.get('note','')}")

    view = indicators[
        (indicators["indicator"] == indicator)
        & (indicators["year"] == year)
        & (indicators["sex"] == "total")
    ].copy()
    if view.empty:
        st.warning("No values for this combination.")
    else:
        view["level_name"] = view["level"].map(level_name)
        fig = px.bar(
            view.sort_values("value"), x="value", y="country", color="level_name",
            barmode="group", orientation="h", color_discrete_sequence=PALETTE,
        )
        fig.update_layout(
            height=520, margin=dict(l=0, r=0, t=10, b=0), legend_title="",
            xaxis_title=meta.get("unit", ""), yaxis_title="",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, width="stretch")

        st.subheader("Cross-country table")
        table = view.pivot_table(
            index="country", columns="level_name", values="value"
        ).round(1)
        st.dataframe(table, width="stretch")
        st.download_button(
            "Download table (CSV)", table.to_csv().encode("utf-8"),
            file_name=f"{indicator}_{year}.csv", mime="text/csv",
        )


# --- 5. templates ----------------------------------------------------------
else:
    st.title("Template generation")
    st.caption(
        "Stage 1 of the survey cycle: build the multi-year dynamic template for a "
        "country, optionally pre-filled with the values already in the database."
    )
    c1, c2, c3 = st.columns(3)
    country = c1.selectbox("Country", countries + ["(new country)"])
    if country == "(new country)":
        country = c1.text_input("Country name", "New country")
    lang = c2.selectbox("Language", languages(), format_func=str.upper)
    prefill_on = c3.toggle("Pre-fill historical years", value=True)

    st.write(
        f"Reference years: **{', '.join(str(y) for y in survey.reference_years)}** · "
        "historical years shown read-only: "
        f"**{', '.join(str(y) for y in survey.historical_years)}**"
    )

    if st.button("Build template", type="primary"):
        from sdg4_pipeline.consolidate import prefill_map

        prefill = prefill_map(submissions, country) if prefill_on else None
        out = Path(tempfile.mkdtemp(prefix="sdg4_tpl_"))
        path = build_template(
            country, lang=lang, survey=survey, prefill=prefill, output_dir=out
        )
        st.success(f"Generated {path.name}")
        st.download_button(
            "Download template", path.read_bytes(), file_name=path.name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
