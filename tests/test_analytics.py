from frontend.opspilot_analytics import PRIORITY_COLORS, breakdown_chart, category_chart, category_colors, resolution_chart


def chart_rows(chart):
    spec = chart.to_dict()
    return next(iter(spec["datasets"].values()))


def test_charts_use_the_supplied_counts_and_show_single_day_resolutions():
    trend = resolution_chart([{"date": "2026-01-02", "resolved": 2}])
    assert chart_rows(trend)[0]["resolved"] == 2
    assert trend.to_dict()["mark"]["point"]
    categories = category_chart([{"name": "Billing", "count": 3}, {"name": "Delivery", "count": 1}])
    assert {row["name"]: row["count"] for row in chart_rows(categories)} == {"Billing": 3, "Delivery": 1}


def test_priority_colors_remain_stable_when_other_priorities_are_missing():
    full = breakdown_chart([{"name": "High", "count": 2}, {"name": "Low", "count": 1}], "Priority", PRIORITY_COLORS).to_dict()
    partial = breakdown_chart([{"name": "Low", "count": 1}], "Priority", PRIORITY_COLORS).to_dict()
    full_scale = full["encoding"]["color"]["scale"]
    partial_scale = partial["encoding"]["color"]["scale"]
    assert dict(zip(full_scale["domain"], full_scale["range"]))["Low"] == partial_scale["range"][0] == PRIORITY_COLORS["Low"]


def test_small_counts_have_distinct_integer_ticks_and_space_for_bars():
    trend = resolution_chart([{"date": "2026-01-02", "resolved": 2}]).to_dict()
    assert trend["encoding"]["y"]["axis"]["values"] == [0, 1, 2]
    bars = breakdown_chart([{"name": "Finance", "count": 4}], "Department").to_dict()
    assert bars["encoding"]["x"]["axis"]["values"] == [0, 1, 2, 3, 4]
    assert bars["encoding"]["x"]["scale"]["domain"][1] > 4


def test_category_legend_colors_match_the_donut():
    rows = [{"name": "Delivery", "count": 2}, {"name": "Billing", "count": 1}]
    scale = category_chart(rows).to_dict()["encoding"]["color"]["scale"]
    assert dict(zip(scale["domain"], scale["range"])) == category_colors(rows)
