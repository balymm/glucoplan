import pytest
import requests

from glucoplan.food_budget import povarenok_fetch as fetch
from glucoplan.food_budget.recipes_fetch import SiteBlockedError

URL = "https://www.povarenok.ru/recipes/show/23856/"


def test_connection_drop_is_retried_then_succeeds(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(fetch.time, "sleep", waits.append)
    answers = [requests.ConnectionError("reset"), "page"]

    def fake_get_html(session, url):
        item = answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(fetch, "get_html", fake_get_html)
    assert fetch.polite_get(None, URL) == "page"
    # one wait before the retry, then the 3-second delay after the request
    assert waits == [fetch.RETRY_WAITS[0], fetch.DELAY_SECONDS]


def test_timeout_is_retried(monkeypatch):
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    answers = [requests.Timeout("slow"), requests.Timeout("slow"), "page"]

    def fake_get_html(session, url):
        item = answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(fetch, "get_html", fake_get_html)
    assert fetch.polite_get(None, URL) == "page"


def test_repeated_drops_give_up_after_the_last_wait(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(fetch.time, "sleep", waits.append)

    def always_reset(session, url):
        raise requests.ConnectionError("reset")

    monkeypatch.setattr(fetch, "get_html", always_reset)
    with pytest.raises(requests.ConnectionError):
        fetch.polite_get(None, URL)
    assert waits[:-1] == list(fetch.RETRY_WAITS)  # the retries; the last entry is the 3-second delay


def test_403_still_stops_the_run(monkeypatch):
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)

    def blocked(session, url):
        raise SiteBlockedError("403 Forbidden")

    monkeypatch.setattr(fetch, "get_html", blocked)
    with pytest.raises(SiteBlockedError):
        fetch.polite_get(None, URL)
