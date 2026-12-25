"""Offline tests for the list walker in recipes_fetch.py ([W1-T2])."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from glucoplan.food_budget.recipes_fetch import SiteBlockedError, collect_list, get_html, list_url

FIX = Path(__file__).parent / "fixtures"
PAGES = {
    1: FIX / "recipes_bytype_fid130.html",
    2: FIX / "recipes_bytype_fid130_page2.html",
    3: FIX / "recipes_bytype_fid130_page3.html",
    4: FIX / "recipes_bytype_fid130_page4.html",
}


def _fake_site(page):
    path = PAGES.get(page)
    return path.read_text(encoding="utf-8") if path else None


def test_collect_list_gets_192_unique_recipes_and_stops_after_page_4():
    records = collect_list(_fake_site)
    assert len(records) == 192
    assert len({r["rid"] for r in records}) == 192


def test_collect_list_stops_when_a_page_repeats_known_recipes():
    page1 = PAGES[1].read_text(encoding="utf-8")

    def repeats(page):
        return page1 if page <= 3 else None

    records = collect_list(repeats)
    assert len(records) == 50  # page 2 and 3 add nothing new, so it stops


def test_list_url_first_page_has_no_page_parameter():
    assert list_url(1) == "https://www.russianfood.com/recipes/bytype/?fid=130"
    assert list_url(2) == "https://www.russianfood.com/recipes/bytype/?fid=130&page=2"


def test_decode_page_uses_meta_charset_windows_1251():
    from glucoplan.food_budget.recipes_fetch import decode_page

    html = '<html><head><meta http-equiv="Content-Type" content="text/html; charset=windows-1251"></head><h3>Бешбармак</h3></html>'
    content = html.encode("cp1251")
    assert "Бешбармак" in decode_page(content)


def test_decode_page_defaults_to_cp1251_without_charset():
    from glucoplan.food_budget.recipes_fetch import decode_page

    assert decode_page("Баурсаки".encode("cp1251")) == "Баурсаки"


def test_decode_page_reads_utf8_when_declared():
    from glucoplan.food_budget.recipes_fetch import decode_page

    content = '<meta charset="utf-8"><h3>Сорпа</h3>'.encode("utf-8")
    assert "Сорпа" in decode_page(content)


def test_get_html_raises_site_blocked_on_403():
    class BlockedSession:
        def get(self, url, timeout):
            return SimpleNamespace(status_code=403)

    with pytest.raises(SiteBlockedError):
        get_html(BlockedSession(), list_url(1))
