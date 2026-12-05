import re

import pytest

from cash_forecast.html import _nice_step, cash_chart, to_html
from cash_forecast.output import to_dict


@pytest.fixture(scope="module")
def html(demo_fc):
    return to_html(to_dict(demo_fc))


def test_single_file_no_network(html):
    assert html.startswith("<!doctype html>")
    assert "http://" not in html and "https://" not in html
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=", html)
    assert "@import" not in html and "url(" not in html


def test_all_views_and_dock(html):
    for view in ("overview", "grid", "collections", "payables", "variance", "assumptions"):
        assert f'data-view="{view}"' in html
    assert html.count('<section class="view"') == 6
    assert 'class="dock glass"' in html


def test_glass_recipe(html):
    assert "backdrop-filter: blur(26px)" in html
    assert 'class="room"' in html and "planner" in html
    assert "prefers-reduced-motion: reduce" in html
    assert 'prefers-color-scheme: dark' in html and ':root[data-theme="dark"]' in html
    assert 'id="theme"' in html
    assert "system-ui" in html


def test_charts_are_inline_svg(html):
    assert html.count('<svg class="chart"') == 2
    assert 'class="band"' in html and 'class="minline"' in html and 'class="baseline"' in html
    assert html.count("data-w=") >= 26


def test_content(html, demo_fc):
    assert "Example Supply Co." in html
    assert "Honest limits" in html and "not financial advice" in html
    for cust in demo_fc.results["base"].collections:
        assert cust.replace("&", "&amp;") in html
    assert "37.2%" in html  # 2/10 net 30 on a 365-day year


def test_no_variance_message(html):
    assert "No prior snapshot was given" in html


def test_escapes_names(demo_fc):
    data = to_dict(demo_fc)
    data["company"] = "<b>Evil & Co</b>"
    out = to_html(data)
    assert "<b>Evil" not in out and "&lt;b&gt;Evil &amp; Co" in out


def test_json_blob_cannot_close_script(demo_fc):
    data = to_dict(demo_fc)
    data["band"][0]["start"] = "</script><script>alert(1)</script>"
    out = to_html(data)
    blob = out.split('id="cf-data">')[1].split("</script>")[0]
    assert "</script" not in blob


def test_needs_all_scenarios(demo_fc):
    with pytest.raises(ValueError):
        to_html(to_dict(demo_fc, ("base",)))


def test_chart_min_line_and_breach_marker(demo_fc):
    data = to_dict(demo_fc)
    data["scenarios"]["base"]["weeks"][2]["breach"] = True
    svg = cash_chart(data)
    assert 'class="pt breach"' in svg and "minimum cash 75,000" in svg


@pytest.mark.parametrize("span, step", [("100", "20"), ("1000", "200"), ("240000", "50000"), ("0", "1")])
def test_nice_step(span, step):
    from decimal import Decimal as D

    assert _nice_step(D(span)) == D(step)


@pytest.mark.parametrize("raw, want", [("1.50", "1.5"), ("8.0", "8"), ("-0.50", "-0.5"), ("4.75", "4.75"), ("0", "0"),
                                       ("-0.00", "0"), ("20", "20")])
def test_days_format(raw, want):
    from cash_forecast.html import _days

    assert _days(raw) == want
