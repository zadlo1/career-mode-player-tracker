from careertracker.web.charts import _ticks, ovr_chart, short_money, value_chart

SEASONS = [
    {"season": "2026/27", "age": 18, "ovr": 62, "pot": 78, "value_eur": 800_000},
    {"season": "2027/28", "age": 19, "ovr": 68, "pot": 80, "value_eur": None},
    {"season": "2028/29", "age": 20, "ovr": 74, "pot": 82, "value_eur": 9_000_000},
]


def test_ovr_chart_has_both_lines_and_labels():
    svg = ovr_chart(SEASONS)
    assert svg.startswith("<svg")
    assert svg.count("<polyline") == 2
    assert "stroke-dasharray" in svg
    assert ">74</text>" in svg and "2028/29" in svg


def test_charts_need_two_points():
    assert ovr_chart(SEASONS[:1]) is None
    assert value_chart(SEASONS[:2]) is None


def test_value_chart_skips_missing_values():
    svg = value_chart(SEASONS)
    assert svg.count("<circle") == 2
    assert "9 mln" in svg and "800 tys." in svg


def test_chart_labels_are_escaped():
    seasons = [dict(s, season="<b>") for s in SEASONS]
    assert "<b>" not in ovr_chart(seasons)


def test_short_money():
    assert short_money(1_500_000) == "1,5 mln"
    assert short_money(12_000_000) == "12 mln"
    assert short_money(450_000) == "450 tys."
    assert short_money(500) == "500"


def test_ticks():
    assert _ticks(55, 90) == [60, 70, 80, 90]
    assert _ticks(0, 0.35) == [0.0, 0.1, 0.2, 0.3]
