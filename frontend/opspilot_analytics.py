"""Charts for the analytics page, based on the API's aggregate ticket data."""
import math
import altair as alt
import pandas as pd


PALETTE = ["#83415e", "#b85b58", "#c98066", "#e5927f", "#cd8a3f", "#a66b7d"]
PRIORITY_COLORS = {"Critical": "#a72f49", "High": "#ba523c", "Medium": "#8e4a67", "Low": "#6d795a"}
SENTIMENT_COLORS = {"Positive": "#6d795a", "Neutral": "#a66d28", "Negative": "#a72f49"}


def _color_scale(names, color_map=None):
    """Keep known semantic colors stable, including when a category is absent."""
    names = sorted(names)
    colors = [color_map.get(name, PALETTE[index % len(PALETTE)]) if color_map else PALETTE[index % len(PALETTE)] for index, name in enumerate(names)]
    return alt.Scale(domain=names, range=colors)


def category_colors(rows):
    """Use the same color for each category in the chart and its legend."""
    return {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(sorted(row["name"] for row in rows))}


def _count_axis_and_domain(rows, field):
    maximum = max(row[field] for row in rows)
    step = max(1, math.ceil(maximum / 4))
    ceiling = max(step, math.ceil(maximum / step) * step)
    return alt.Axis(values=list(range(0, ceiling + 1, step)), format="d"), [0, ceiling + step * 0.18]


def _style(chart):
    return chart.configure(background="#ffffff").configure_view(stroke=None).configure_axis(
        gridColor="#f1e2df", domainColor="#d7c0bf", tickColor="#d7c0bf",
        labelColor="#755d67", titleColor="#755d67", labelFontSize=12, titleFontSize=12,
    )


def resolution_chart(rows):
    data = pd.DataFrame(rows)
    data["date"] = pd.to_datetime(data["date"])
    axis, domain = _count_axis_and_domain(rows, "resolved")
    chart = alt.Chart(data).mark_line(color="#9a4e67", strokeWidth=3, point=alt.OverlayMarkDef(filled=True, size=85, color="#9a4e67")).encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %d", labelAngle=0)),
        y=alt.Y("resolved:Q", title="Tickets resolved", scale=alt.Scale(domain=domain, nice=False), axis=axis),
        tooltip=[alt.Tooltip("date:T", title="Date", format="%b %d, %Y"), alt.Tooltip("resolved:Q", title="Resolved", format="d")],
    ).properties(height=210)
    return _style(chart)


def category_chart(rows):
    data = pd.DataFrame(rows)
    colors = category_colors(rows)
    chart = alt.Chart(data).mark_arc(innerRadius=48, outerRadius=76, stroke="white", strokeWidth=2).encode(
        theta=alt.Theta("count:Q", title="Tickets"),
        color=alt.Color("name:N", title=None, scale=alt.Scale(domain=list(colors), range=list(colors.values())), legend=None),
        tooltip=[alt.Tooltip("name:N", title="Category"), alt.Tooltip("count:Q", title="Tickets", format="d")],
    ).properties(height=180)
    return _style(chart)


def breakdown_chart(rows, label, colors=None):
    data = pd.DataFrame(rows)
    axis, domain = _count_axis_and_domain(rows, "count")
    chart = alt.Chart(data).mark_bar(cornerRadiusEnd=6, size=18).encode(
        x=alt.X("count:Q", title="Tickets", scale=alt.Scale(domain=domain, nice=False), axis=axis),
        y=alt.Y("name:N", title=None, sort="-x", axis=alt.Axis(labelLimit=140)),
        color=alt.Color("name:N", scale=_color_scale(data["name"].tolist(), colors), legend=None),
        tooltip=[alt.Tooltip("name:N", title=label), alt.Tooltip("count:Q", title="Tickets", format="d")],
    ).properties(height=max(200, len(data) * 32))
    return _style(chart)
