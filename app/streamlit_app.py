"""Local dashboard over the fictional portfolio. Run from the repository root."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from sme_screener.criteria import LABELS, Criteria, parse_criteria
from sme_screener.dedupe import deduplicate
from sme_screener.export import csv_bytes, excel_bytes
from sme_screener.ingest.files import load_targets
from sme_screener.models import Target
from sme_screener.scoring import breakdown, requirement, score_targets

ROOT = Path(__file__).resolve().parents[1]
THESES = {
    "Perth & WA services": "perth_services",
    "National healthcare": "national_healthcare",
    "Classic search fund": "search_fund_classic",
}
TEAL, NAVY = "#00786E", "#102D46"


@st.cache_data
def portfolio() -> tuple[int, list[Target]]:
    """Load the sample and resolve duplicates once per refresh."""
    rows = load_targets(ROOT / "data/sample")
    return len(rows), deduplicate(rows)[0]


def thesis_controls() -> Criteria:
    """Isolate slider state by YAML content so switching theses resets defaults."""
    selected = st.selectbox("Acquisition thesis", [*THESES, "Upload YAML"], key="thesis")
    if selected == "Upload YAML":
        upload = st.file_uploader("Criteria YAML", type=["yaml", "yml"], key="upload")
        if upload is None:
            st.stop()
        text = upload.getvalue().decode("utf-8")
    else:
        text = (ROOT / f"criteria/example_{THESES[selected]}.yaml").read_text(encoding="utf-8")
    thesis = parse_criteria(text)
    token = sha256(text.encode()).hexdigest()[:12]
    with st.expander("Edit weights"):
        edited = []
        for rule in thesis.rules:
            label = LABELS[rule.field] + (" · required" if rule.hard else "")
            weight = st.slider(label, 0.0, max(100.0, rule.weight), rule.weight,
                               step=0.1, key=f"weight_{token}_{rule.field}")
            edited.append(replace(rule, weight=weight))
        st.caption("Weights scale to 100%. Required filters apply even at zero weight.")
    active = replace(thesis, rules=tuple(edited))
    weights = active.weights
    with st.expander("Thesis"):
        st.write(active.name)
        for rule in active.rules:
            label = LABELS[rule.field]
            status = "Required · " if rule.hard else ""
            st.markdown(f"**{label}** · {status}{weights[rule.field]:.1%}")
            st.caption(requirement(rule))
        st.caption(f"Missing values earn {active.missing_credit:.0%} credit. "
                   "A missing required value excludes the business.")
    return active


def filters(frame: pd.DataFrame, targets: list[Target]) -> pd.DataFrame:
    """Narrow the view while preserving the thesis rank."""
    st.markdown("#### Shortlist filters")
    all_states = sorted({target.state for target in targets if target.state})
    industries = sorted({target.industry for target in targets if target.industry})
    states = st.multiselect("State", all_states, key="states", placeholder="All states")
    sectors = st.multiselect("Industry", industries, key="industries", placeholder="All industries")
    low, high = st.slider("Revenue band (A$m)", 0.0, 30.0, (0.0, 30.0), 0.5, key="revenue")
    minimum = st.slider("Minimum score", 0, 100, 0, key="minimum")
    if states:
        frame = frame[frame.state.isin(states)]
    if sectors:
        frame = frame[frame.industry.isin(sectors)]
    return frame[frame.revenue_aud.between(low * 1e6, high * 1e6) & frame.score.ge(minimum)]


def chart(figure: go.Figure, key: str, height: int = 265) -> None:
    """Apply the common style and render a responsive Plotly chart."""
    figure.update_layout(
        height=height, margin=dict(l=5, r=24, t=12, b=8), font=dict(color=NAVY),
        paper_bgcolor="white", plot_bgcolor="white", showlegend=False,
    )
    st.plotly_chart(figure, theme=None, config={"displayModeBar": False}, key=key)


def location_chart(frame: pd.DataFrame) -> None:
    """Plot suburb totals over a schematic coastline without external tiles or TopoJSON."""
    fig = go.Figure()
    mainland = [
        (113, -22), (114, -22), (119, -20), (122, -18), (124, -14), (127, -14),
        (129, -15), (131, -12), (136.8, -12), (136, -15), (140, -18), (142.5, -10.6),
        (144, -14), (146, -17), (149, -20), (153, -25), (153.6, -29), (151, -34),
        (150, -37.5), (146, -39), (144.5, -38), (141, -38), (138, -35), (138, -33),
        (136, -35), (133, -32), (129, -31.5), (124, -33), (119, -35), (115, -34),
        (115.5, -31), (113, -26), (114, -24), (113, -22),
    ]
    tasmania = [(144.6, -40.7), (148.3, -41), (147, -43.6), (145, -42), (144.6, -40.7)]
    for coast in (mainland, tasmania):
        longitude, latitude = zip(*coast)
        fig.add_scattergeo(
            lon=longitude, lat=latitude, mode="lines", fill="toself", fillcolor="#E9F2F4",
            line=dict(color="#B6CED6", width=1), hoverinfo="skip",
        )
    locations = frame.groupby(["suburb", "lon", "lat"]).size().reset_index(name="count")
    fig.add_scattergeo(
        lon=locations.lon, lat=locations.lat, mode="markers", text=locations.suburb,
        customdata=locations["count"],
        marker=dict(color=TEAL, size=5 + locations["count"] ** .5 * 3, opacity=.72),
        hovertemplate="%{text} · %{customdata} targets<extra></extra>",
    )
    # Native background layers would require downloading TopoJSON.
    fig.update_geos(visible=False, projection_type="mercator",
                    lonaxis_range=[109, 157], lataxis_range=[-45, -9])
    chart(fig, "locations", 230)


def distribution_charts(frame: pd.DataFrame) -> None:
    """Summarise locations, industry concentration and score distribution."""
    locations, industries, scores = st.columns([1, 1.2, 1])
    with locations.container(border=True):
        st.subheader("Australia")
        st.caption("Targets by suburb · schematic coast")
        location_chart(frame)
    with industries.container(border=True):
        st.subheader("Industry mix")
        st.caption("Six most common industries by target count")
        counts = frame.industry.value_counts().head(6).iloc[::-1]
        bars = go.Figure(go.Bar(
            x=counts.values, y=counts.index, orientation="h", marker_color=TEAL,
            text=counts.values, textposition="outside", cliponaxis=False,
            hovertemplate="%{y} · %{x} targets<extra></extra>",
        ))
        bars.update_xaxes(visible=False)
        chart(bars, "industries_chart", 230)
    with scores.container(border=True):
        st.subheader("Score distribution")
        st.caption("Targets per five-point interval")
        histogram = go.Figure(go.Histogram(
            x=frame.score, marker_color=TEAL, xbins=dict(start=0, end=105, size=5)
        ))
        histogram.update_layout(bargap=.12)
        histogram.update_xaxes(range=[0, 105])
        histogram.update_yaxes(gridcolor="#EDF2F5")
        chart(histogram, "scores", 230)


def detail(frame: pd.DataFrame, thesis: Criteria) -> None:
    """Show the selected business and its weighted contributions."""
    st.subheader("Target detail")
    labels = {row.id: f"{row.business_name}  ·  {row.suburb}, {row.state}  ·  {row.id}"
              for row in frame.itertuples()}
    selected = st.selectbox("Select target", list(labels), format_func=labels.get,
                            key="target_id", label_visibility="collapsed")
    row = frame.loc[frame.id == selected].iloc[0]
    parts = breakdown(row, thesis)
    st.markdown(f"**{row.score:.2f} / 100**　 ·　Tier {row.tier}　 ·　"
                f"{row.data_completeness:.0%} complete　 ·　{row.description}")
    left, right = st.columns([1, 1.25], gap="large")
    with left:
        st.markdown("**Score breakdown**")
        weighted = parts[parts.weight > 0].iloc[::-1]
        fig = go.Figure(go.Bar(
            x=weighted.points, y=weighted.criterion, orientation="h", marker_color=TEAL,
            texttemplate="%{x:.1f}", textposition="outside", cliponaxis=False,
            hovertemplate="%{y} · %{x:.2f} points<extra></extra>",
        ))
        fig.update_xaxes(title="Weighted points", gridcolor="#EDF2F5", rangemode="tozero")
        chart(fig, "contributions", max(230, len(weighted) * 36))
    with right:
        st.markdown("**Reasons**")
        st.caption("  \n".join(parts.reason))


@st.cache_data(max_entries=4)
def downloads(frame: pd.DataFrame, thesis: Criteria) -> tuple[bytes, bytes]:
    """Cache the two exports for the visible shortlist."""
    return csv_bytes(frame), excel_bytes(frame, thesis)


def shortlist(frame: pd.DataFrame, thesis: Criteria) -> None:
    """Render the ranked table and paired download controls."""
    title, csv, excel = st.columns([4, 1.35, 1.45])
    title.subheader(f"Ranked shortlist · {len(frame)}")
    data, book = downloads(frame, thesis)
    csv.download_button("Download CSV", data, "shortlist.csv", "text/csv",
                        key="csv", on_click="ignore", width="stretch")
    excel.download_button("Download Excel", book, "shortlist.xlsx",
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          key="excel", on_click="ignore", width="stretch")
    view = frame[["rank", "business_name", "score", "tier", "suburb", "industry",
                  "revenue_aud", "ebitda_aud", "ebitda_margin"]].copy()
    view.columns = ["Rank", "Business", "Score", "Tier", "Suburb", "Industry",
                    "Revenue", "EBITDA", "Margin"]
    view[["Revenue", "EBITDA"]] /= 1e6
    view["Margin"] *= 100
    config = {
        "Revenue": st.column_config.NumberColumn(format="A$%.2fm"),
        "EBITDA": st.column_config.NumberColumn(format="A$%.2fm"),
        "Margin": st.column_config.NumberColumn(format="%.1f%%"),
        "Score": st.column_config.ProgressColumn(
            "Score", min_value=0, max_value=100, format="%.2f", width="small"
        ),
    }
    st.dataframe(view, hide_index=True, height=min(393, 40 + 35 * len(view)),
                 key="shortlist", column_config=config)


def _header() -> None:
    st.set_page_config(page_title="SME Acquisition Screener", page_icon=":material/radar:", layout="wide")
    st.html("""<style>
        .stMainBlockContainer {padding-top: 3.7rem; max-width: 1550px;}
        [data-testid="stSidebarUserContent"] {padding-top: 3rem;}
        [data-testid="stAppDeployButton"], [data-testid="stToolbar"] {display: none;}
        [data-testid="stMetric"] {border-top: 3px solid #008579; background: #F8FBFC;}
        h1,h2,h3 {letter-spacing: -0.04em;}
        .sample {color:#11685f;background:#e8f7f3;padding:.55rem 1rem;
                 border-radius:6px;font-size:.9rem;border-left:3px solid #008579;}
        .eyebrow {color:#00786E;font-weight:700;font-size:.76rem;letter-spacing:.16em;}
    </style>""")
    st.html('<div class="eyebrow">AUSTRALIA　 /　 DEAL SOURCING</div>')
    heading, action = st.columns([5, 1], vertical_alignment="center")
    heading.title("SME Acquisition Screener")
    if action.button("Run screen", type="primary", width="stretch", key="run"):
        portfolio.clear()
    st.html('<div class="sample">Synthetic sample businesses for demonstration only</div>')


def main() -> None:
    """Run the sample screen and keep the views in sync with the sidebar."""
    _header()
    total, targets = portfolio()
    with st.sidebar:
        st.subheader("Search criteria")
        try:
            thesis = thesis_controls()
            ranked = score_targets(targets, thesis)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()
        visible = filters(ranked, targets)
        st.caption("Filters update live and preserve overall ranks. Run screen reloads the sample.")
    metrics = [
        ("Targets screened", total), ("After hard filters", len(ranked)),
        ("Duplicates merged", total - len(targets)), ("Tier A", int((ranked.tier == "A").sum())),
    ]
    for col, (label, count) in zip(st.columns(4), metrics):
        col.metric(label, count, border=True)
    if visible.empty:
        st.info("No matching targets. Broaden the filters or choose another thesis.")
        return
    shortlist(visible, thesis)
    with st.container(border=True, key="detail"):
        detail(visible, thesis)
    distribution_charts(visible)


if __name__ == "__main__":
    main()
