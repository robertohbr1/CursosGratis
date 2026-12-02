"""Unit tests for RealDiscountSource using deterministic JSON fixtures."""

from datetime import datetime, timezone
import json

import pytest

from udemy_finder.http_client import HttpError
from udemy_finder.models import SearchQuery
from udemy_finder.sources.real_discount import RealDiscountSource


class FakeFetcher:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses
        self.requested_urls: list[str] = []

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        self.requested_urls.append(url)
        if url not in self.responses:
            raise HttpError(f"HTTP 404 ao acessar {url}")
        return self.responses[url]


def _make_query(**overrides: object) -> SearchQuery:
    return SearchQuery(
        topics=tuple(overrides.get("topics", ("python",))),  # type: ignore[arg-type]
        languages=tuple(overrides.get("languages", ("pt",))),  # type: ignore[arg-type]
        offer_filter=str(overrides.get("offer_filter", "all")),  # type: ignore[arg-type]
        sources=("real_discount",),
        limit=25,
        pages=int(overrides.get("pages", 3)),  # type: ignore[arg-type]
        resolve_links=False,
    )


def test_real_discount_filters_ads_and_paid_items_and_classifies_offers() -> None:
    payload = {
        "items": [
            {
                "id": 1,
                "name": "Masterclass de Python",
                "description": "<p>Curso completo</p>",
                "price": 84.99,
                "sale_price": 0,
                "sale_start": "2026-11-27 23:17:08",
                "lectures": 42,
                "rating": 4.8,
                "url": "https://www.udemy.com/course/python-pt/?couponCode=NOVFREE02",
                "store": "Udemy",
                "type": "external",
                "slug": "python-pt",
                "category": "Development",
                "subcategory": "Programming Languages",
                "language": "Portuguese",
            },
            {
                "id": 2,
                "name": "Curso Gratuito Permanente",
                "description": "Intro",
                "price": 0,
                "sale_price": 0,
                "sale_start": "2026-11-27 20:00:00",
                "lectures": 10,
                "rating": 4.2,
                "url": "https://www.udemy.com/course/intro-python/?couponCode=",
                "store": "Udemy",
                "type": "external",
                "slug": "intro-python",
                "category": "Development",
                "subcategory": "",
                "language": "Portuguese",
            },
            {
                "id": 3,
                "name": "Sponsored Report Tool",
                "description": "Ad",
                "price": 0,
                "sale_price": 0,
                "url": "https://reports.integraab.com/",
                "store": "Sponsored",
                "type": "ad",
                "language": None,
            },
            {
                "id": 4,
                "name": "Paid Course",
                "description": "Not free",
                "price": 99.99,
                "sale_price": 12.99,
                "url": "https://www.udemy.com/course/paid-course/?couponCode=DISC",
                "store": "Udemy",
                "type": "external",
                "language": "Portuguese",
            },
        ],
        "currentPage": 1,
        "totalPages": 1,
    }
    sale_start_url = (
        "https://cdn.real.discount/api/courses?"
        "page=1&limit=50&sortBy=sale_start&store=Udemy&freeOnly=true"
        "&language=Portuguese&search=python"
    )
    rating_url = (
        "https://cdn.real.discount/api/courses?"
        "page=1&limit=50&sortBy=rating&store=Udemy&freeOnly=true"
        "&language=Portuguese&search=python"
    )
    fetcher = FakeFetcher(
        {
            sale_start_url: json.dumps(payload),
            rating_url: json.dumps({"items": [], "currentPage": 1, "totalPages": 1}),
        }
    )
    source = RealDiscountSource(fetcher)

    offers = source.fetch(_make_query(pages=3))

    assert fetcher.requested_urls == [sale_start_url, rating_url]
    assert len(offers) == 2

    coupon_offer, free_offer = offers
    assert coupon_offer.offer_kind == "coupon"
    assert coupon_offer.coupon_code == "NOVFREE02"
    assert coupon_offer.language == "pt"
    assert coupon_offer.category == "Development / Programming Languages"
    assert coupon_offer.published_at == datetime(2026, 11, 27, 23, 17, 8, tzinfo=timezone.utc)
    assert coupon_offer.source_url == "https://www.real.discount/offer/python-pt/"

    assert free_offer.offer_kind == "free"
    assert free_offer.coupon_code is None


def test_real_discount_sort_strategies_by_offer_filter() -> None:
    sale_url = (
        "https://cdn.real.discount/api/courses?"
        "page=1&limit=50&sortBy=sale_start&store=Udemy&freeOnly=true"
        "&language=Portuguese&search=python"
    )
    rating_url = (
        "https://cdn.real.discount/api/courses?"
        "page=1&limit=50&sortBy=rating&store=Udemy&freeOnly=true"
        "&language=Portuguese&search=python"
    )
    empty = json.dumps({"items": [], "currentPage": 1, "totalPages": 1})

    coupon_fetcher = FakeFetcher({sale_url: empty, rating_url: empty})
    RealDiscountSource(coupon_fetcher).fetch(_make_query(pages=1, offer_filter="coupon"))
    assert coupon_fetcher.requested_urls == [sale_url]

    free_fetcher = FakeFetcher({sale_url: empty, rating_url: empty})
    RealDiscountSource(free_fetcher).fetch(_make_query(pages=1, offer_filter="free"))
    assert free_fetcher.requested_urls == [rating_url, sale_url]


def test_real_discount_propagates_http_error() -> None:
    fetcher = FakeFetcher({})
    source = RealDiscountSource(fetcher)

    with pytest.raises(HttpError):
        source.fetch(_make_query(pages=1))
