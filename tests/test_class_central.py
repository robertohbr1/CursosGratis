"""Unit tests for ClassCentralSource multi-platform parsing and filtering."""

import html
import json

from udemy_finder.models import SearchQuery
from udemy_finder.sources.class_central import ClassCentralSource


class FakeFetcher:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses
        self.requested_urls: list[str] = []

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        self.requested_urls.append(url)
        return self.responses[url]


def _encode_props(payload: dict[str, object]) -> str:
    return html.escape(json.dumps(payload), quote=True)


def test_class_central_parses_multi_platform_free_courses_and_filters_noise() -> None:
    pt_udemy = {
        "course_name": "Introdução à linguagem Python",
        "course_id": 26673,
        "course_slug": "udemy-intro-python",
        "course_level": "beginner",
        "course_language": "Portuguese",
        "course_provider": "Udemy",
        "course_subject": "Python",
        "course_avg_rating": 4.6,
        "course_is_free": True,
        "cc_source_section": "catalog_listings",
    }
    coursera_course = {
        "course_name": "Python para Todos",
        "course_id": 11193,
        "course_slug": "coursera-python-11193",
        "course_level": "beginner",
        "course_language": ["Portuguese"],
        "course_provider": "Coursera",
        "course_institution": "University of Michigan",
        "course_subject": "Python",
        "course_certificate": True,
        "course_is_free": True,
        "cc_source_section": "catalog_listings",
    }
    independent_course = {
        "course_name": "Spatial Data Science",
        "course_id": 17227,
        "course_slug": "independent-spatial-data-science-17227",
        "course_language": [],
        "course_provider": "Independent",
        "course_institution": "Stanford University",
        "course_is_free": True,
        "cc_source_section": "catalog_listings",
    }
    sidebar_promo = {
        "course_name": "Sidebar Promo Course",
        "course_id": 777,
        "course_slug": "edx-sidebar-promo",
        "course_language": "Portuguese",
        "course_provider": "edX",
        "course_is_free": True,
        "cc_source_section": None,
    }
    paid_udemy = {
        "course_name": "Paid Udemy Course",
        "course_id": 888,
        "course_slug": "udemy-paid-course",
        "course_language": "Portuguese",
        "course_provider": "Udemy",
        "course_is_free": False,
        "cc_source_section": "catalog_listings",
    }
    html_body = f"""
    <div data-track-props="{_encode_props(pt_udemy)}"></div>
    <div data-track-props="{_encode_props(pt_udemy)}"></div>
    <div data-track-props="{_encode_props(coursera_course)}"></div>
    <div data-track-props="{_encode_props(independent_course)}"></div>
    <div data-track-props="{_encode_props(sidebar_promo)}"></div>
    <div data-track-props="{_encode_props(paid_udemy)}"></div>
    <div data-track-props="not-json"></div>
    """
    expected_url = "https://www.classcentral.com/search?q=python&free=true&lang=portuguese"
    fetcher = FakeFetcher({expected_url: html_body})
    source = ClassCentralSource(fetcher)

    offers = source.fetch(
        SearchQuery(
            topics=("python",),
            languages=("pt",),
            offer_filter="all",
            sources=("class_central",),
            limit=10,
            pages=1,
            resolve_links=False,
        )
    )

    assert len(offers) == 3
    udemy_offer, coursera_offer, stanford_offer = offers

    assert udemy_offer.platform == "Udemy"
    assert udemy_offer.udemy_url == "https://www.udemy.com/course/intro-python/"
    assert udemy_offer.course_url == "https://www.udemy.com/course/intro-python/"
    assert udemy_offer.source_url == "https://www.classcentral.com/course/udemy-intro-python-26673"

    assert coursera_offer.platform == "Coursera"
    assert coursera_offer.udemy_url is None
    assert coursera_offer.course_url == "https://www.classcentral.com/course/coursera-python-11193"
    assert coursera_offer.language == "pt"
    assert "University of Michigan" in coursera_offer.description
    assert "Certificado grátis" in coursera_offer.description

    assert stanford_offer.platform == "Stanford University"
    assert stanford_offer.course_url == "https://www.classcentral.com/course/independent-spatial-data-science-17227"


def test_class_central_respects_explicit_udemy_platform_filter() -> None:
    udemy_item = {
        "course_name": "Udemy Free Python",
        "course_id": 101,
        "course_slug": "udemy-free-python",
        "course_language": "Portuguese",
        "course_provider": "Udemy",
        "course_is_free": True,
        "cc_source_section": "catalog_listings",
    }
    coursera_item = {
        "course_name": "Coursera Free Python",
        "course_id": 102,
        "course_slug": "coursera-free-python",
        "course_language": "Portuguese",
        "course_provider": "Coursera",
        "course_is_free": True,
        "cc_source_section": "catalog_listings",
    }
    html_body = (
        f'<div data-track-props="{_encode_props(udemy_item)}"></div>'
        f'<div data-track-props="{_encode_props(coursera_item)}"></div>'
    )
    expected_url = "https://www.classcentral.com/search?q=python&free=true&provider=udemy&lang=portuguese"
    fetcher = FakeFetcher({expected_url: html_body})
    source = ClassCentralSource(fetcher)

    offers = source.fetch(
        SearchQuery(
            topics=("python",),
            languages=("pt",),
            offer_filter="all",
            sources=("class_central",),
            limit=10,
            pages=1,
            resolve_links=False,
            platforms=("udemy",),
        )
    )

    assert len(offers) == 1
    assert offers[0].platform == "Udemy"


def test_class_central_skips_http_when_offer_filter_is_coupon() -> None:
    fetcher = FakeFetcher({})
    source = ClassCentralSource(fetcher)

    offers = source.fetch(
        SearchQuery(
            topics=("python",),
            languages=("pt", "en"),
            offer_filter="coupon",
            sources=("class_central",),
            limit=10,
            pages=1,
            resolve_links=False,
        )
    )

    assert offers == []
    assert fetcher.requested_urls == []
