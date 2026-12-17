"""Local dashboard over the fictional portfolio. Run from the repository root."""

from dataclasses import replace
from hashlib import sha256
from html import escape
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
TIER_COLORS = {"A": TEAL, "B": "#4869BC", "C": "#BD650D"}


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


def chart(figure: go.Figure, key: str, height: int, *, left: int = 5,
          right: int = 24, bottom: int = 8) -> None:
    """Apply the common style and render a responsive Plotly chart."""
    figure.update_layout(
        height=height, margin=dict(l=left, r=right, t=12, b=bottom), font=dict(color=NAVY),
        paper_bgcolor="white", plot_bgcolor="white", showlegend=False,
    )
    st.plotly_chart(figure, theme=None, config={"displayModeBar": False}, key=key)


def _australia_map() -> go.Figure:
    """Draw a schematic coastline locally. Native land layers fetch CDN TopoJSON."""
    fig = go.Figure()
    mainland = [
        (114.2, -21.8), (114.3, -22.5), (116.7, -20.6), (119, -20),
        (121.5, -19.1), (122.2, -17.9), (122.9, -16.4), (123.6, -17.4),
        (123.6, -16.1), (124.8, -15.2), (126, -13.8), (127.4, -14.1),
        (128.2, -15.1), (129.7, -14.8), (130.6, -12.4), (132.4, -12.2),
        (132, -11.3), (133.8, -11.9), (136.8, -12.1), (135.9, -14.5),
        (137, -15.8), (139.9, -17.7), (141, -17.4), (141.6, -15),
        (141.7, -12.8), (142.5, -10.6), (143.3, -12.7), (143.6, -14.5),
        (145.2, -14.9), (145.9, -17.7), (146.4, -19), (148.6, -20.1),
        (149.5, -22.3), (150.8, -23.1), (152.4, -24.8), (153.2, -25.9),
        (153.1, -27.5), (153.6, -28.6), (152.9, -31.6), (151.2, -33.9),
        (150.2, -36.2), (150, -37.5), (147.8, -38.1), (146.4, -39.1),
        (144.9, -37.9), (143.5, -38.9), (140.9, -38), (139.5, -36),
        (138.1, -35.6), (138.5, -34.8), (138, -34), (137.4, -35.2),
        (137.8, -32.5), (135.9, -34.9), (134.2, -32.5), (132.2, -31.9),
        (130, -31.6), (126.8, -32.3), (124.2, -33), (123.5, -33.9),
        (121.8, -33.8), (118, -35.1), (115.1, -34.4), (115, -33.5),
        (115.7, -33.3), (115.7, -31.9), (114.6, -28.8), (113.2, -26.1),
        (114.2, -26.5), (113.5, -24.5), (114.2, -21.8),
    ]
    tasmania = [
        (144.6, -40.7), (146.4, -41.2), (148.2, -40.8), (148.3, -42.2),
        (147.8, -43.2), (146.7, -43.6), (145.5, -42.9), (144.6, -40.7),
    ]
    for coast in (mainland, tasmania):
        longitude, latitude = zip(*coast)
        fig.add_scattergeo(
            lon=longitude, lat=latitude, mode="lines", fill="toself", fillcolor="#E9F2F4",
            line=dict(color="#B6CED6", width=1), hoverinfo="skip",
        )
    fig.update_geos(visible=False, projection_type="mercator",
                    lonaxis_range=[109, 157], lataxis_range=[-45, -9])
    return fig


def location_chart(frame: pd.DataFrame, selected: str) -> None:
    """Draw smaller businesses over larger ones and outline the selection on top."""
    fig = _australia_map()
    locations = frame.dropna(subset=["lon", "lat"]).sort_values("ebitda_aud", ascending=False)
    for highlight in (False, True):
        targets = locations[locations.id.eq(selected) == highlight]
        if targets.empty:
            continue
        earnings = targets.ebitda_aud.fillna(0).clip(lower=0) / 1e6
        fig.add_scattergeo(
            lon=targets.lon, lat=targets.lat, mode="markers", text=targets.business_name,
            customdata=targets[["score", "tier", "suburb"]],
            marker=dict(
                color=targets.tier.map(TIER_COLORS), size=5 + 5 * earnings ** .5,
                opacity=1 if highlight else .7,
                line=dict(color=NAVY if highlight else "white", width=2.5 if highlight else .5),
            ),
            hovertemplate=("<b>%{text}</b><br>%{customdata[2]} · Tier %{customdata[1]}"
                           "<br>Score %{customdata[0]:.2f} / 100<extra></extra>"),
        )
    chart(fig, "locations", 230, right=5)


def distribution_charts(frame: pd.DataFrame, selected: str) -> None:
    """Summarise locations, industry concentration and score distribution."""
    locations, industries, scores = st.columns([1, 1.2, 1])
    with locations.container(border=True):
        st.subheader("Australia")
        tiers = "　".join(f'<span style="color:{color}">●</span> {tier}'
                         for tier, color in TIER_COLORS.items())
        st.html(f'<div style="font-size:14px">Tier {tiers}　 ·　 Size by EBITDA</div>')
        location_chart(frame, selected)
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
        bars.update_yaxes(automargin=True)
        chart(bars, "industries_chart", 230, left=130, right=32)
    with scores.container(border=True):
        st.subheader("Score distribution")
        st.caption("Targets per five-point interval")
        histogram = go.Figure(go.Histogram(
            x=frame.score, marker_color=TEAL, xbins=dict(start=0, end=105, size=5)
        ))
        histogram.update_layout(bargap=.12)
        histogram.update_xaxes(range=[0, 105], title="Score", automargin=True)
        histogram.update_yaxes(title="Targets", automargin=True, gridcolor="#EDF2F5")
        chart(histogram, "scores", 230, left=55, bottom=48)


def _contributions(parts: pd.DataFrame) -> None:
    """Compare earned and available points in the same order as the reasons."""
    maxima = parts.weight * 100
    labels = [
        f"{points:.1f} / {round(maximum, 1):g}" if maximum else "Unweighted"
        for points, maximum in zip(parts.points, maxima)
    ]
    fig = go.Figure()
    fig.add_bar(x=maxima, y=parts.criterion, orientation="h", marker_color="#E1EEEF",
                hoverinfo="skip")
    fig.add_bar(
        x=parts.points, y=parts.criterion, orientation="h", marker_color=TEAL,
        text=labels, textposition="outside", cliponaxis=False,
        hovertemplate="%{y} · %{text}<extra></extra>",
    )
    fig.update_layout(barmode="overlay", bargap=.32)
    fig.update_yaxes(autorange="reversed", automargin=True, categoryorder="array",
                     categoryarray=parts.criterion)
    fig.update_xaxes(title="Weighted points", gridcolor="#EDF2F5", automargin=True,
                     range=[0, maxima.max()])
    chart(fig, "contributions", max(230, len(parts) * 26 + 64),
          left=145, right=88, bottom=50)


def _reasons(parts: pd.DataFrame) -> None:
    """Mark fit independently of weight, including unweighted requirements."""
    items = []
    for part in parts.itertuples():
        if part.fit >= .85:
            symbol, color = "✓", TEAL
        elif part.fit >= .5:
            symbol, color = "△", "#A46100"
        else:
            symbol, color = "✕", "#B43B3B"
        items.append(
            f'<li><span style="color:{color}" title="Fit {part.fit:.1%}">{symbol}</span>'
            f'{escape(part.reason)}</li>'
        )
    st.html('<ul class="fit-reasons">' + "".join(items) + "</ul>")


def detail(frame: pd.DataFrame, thesis: Criteria) -> str:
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
        _contributions(parts)
    with right:
        st.markdown("**Reasons**")
        _reasons(parts)
    return selected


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
        ul.fit-reasons {margin:0;padding:0;list-style:none;}
        .fit-reasons li {display:flex;gap:8px;color:#102D46;font-size:14px;
                         line-height:19px;margin:0;padding:4px 0;overflow-wrap:anywhere;}
        .fit-reasons span {flex:0 0 14px;font-weight:700;text-align:center;}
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
        selected = detail(visible, thesis)
    distribution_charts(visible, selected)


if __name__ == "__main__":
    main()
