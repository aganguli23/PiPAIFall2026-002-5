"""broker_deals.py: prices, dates, duplicates and robots.txt. From lotwise/final: PYTHONPATH=api:. models/.venv/bin/python -m pytest -q tests/test_broker_deals.py"""
from datetime import date

import httpx
import pytest

from pipelines import broker_deals as deals


@pytest.mark.parametrize(
    ("value", "expected"),
    [("$2,500,000", 2_500_000), ("$2.5M", 2_500_000), ("750k", 750_000), ("1.2b", 1_200_000_000)],
)
def test_money_parses_plain_and_abbreviated_amounts(value, expected):
    assert deals.money(value) == expected


@pytest.mark.parametrize("value", ["", "$2.5M approx", "1,2,3", "two million"])
def test_money_rejects_unrecognized_amounts(value):
    assert deals.money(value) is None


def test_clean_date_rejects_impossible_dates():
    assert deals.clean_date("2026-02-28") == "2026-02-28"
    assert deals.clean_date("2026-02-30") is None
    assert deals.clean_date("not a date") is None


def test_same_transaction_distinguishes_distinct_sales_on_same_site():
    first = {"bbl": "1000010001", "lat": 40.7, "lon": -73.9, "sale_price": 5_000_000, "announced": "2024-01-15"}
    repeated_report = {**first, "announced": "2024-02-01", "sale_price": 5_050_000}
    later_sale = {**first, "announced": "2026-04-15", "sale_price": 5_000_000}
    different_price = {**first, "announced": "2024-01-15", "sale_price": 8_000_000}

    assert deals.same_transaction(first, repeated_report)
    assert not deals.same_transaction(first, later_sale)
    assert not deals.same_transaction(first, different_price)
    as_read = [{**r, "announced": date.fromisoformat(r["announced"])} for r in (first, repeated_report, later_sale)]      # the table returns dates, not text
    assert deals.same_transaction(as_read[0], as_read[1]) and not deals.same_transaction(as_read[0], as_read[2])


def test_allowed_fails_closed_when_robots_cannot_be_checked(monkeypatch):
    deals._robots.clear()

    def unavailable(_url):
        raise httpx.ConnectError("robots.txt unavailable")

    monkeypatch.setattr(deals.http, "get", unavailable)
    try:
        assert not deals.allowed("https://nyrej.com/article")
    finally:
        deals._robots.clear()


def test_allowed_respects_robots_disallow(monkeypatch):
    deals._robots.clear()

    class Response:
        status_code = 200
        text = "User-agent: *\nDisallow: /private"

    monkeypatch.setattr(deals.http, "get", lambda _url: Response())
    try:
        assert not deals.allowed("https://nyrej.com/private/article")
        assert deals.allowed("https://nyrej.com/public/article")
    finally:
        deals._robots.clear()
