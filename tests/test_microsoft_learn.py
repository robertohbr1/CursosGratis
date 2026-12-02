"""Unit tests for MicrosoftLearnSource using deterministic JSON fixtures."""

from datetime import datetime, timezone
import json

from udemy_finder.models import SearchQuery
from udemy_finder.sources.microsoft_learn import MicrosoftLearnSource


class FakeFetcher:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses
        self.requested_urls: list[str] = []

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        self.requested_urls.append(url)
        return self.responses[url]


def test_microsoft_learn_parses_courses_and_learning_paths_and_strips_tracking() -> None:
    courses_payload = {
        "courses": [
            {
                "uid": "course.az-900",
                "title": "Fundamentos do Microsoft Azure",
                "summary": "<p>Aprenda computação em nuvem e " + ("detalhes " * 45) + "kubernetes.</p>",
                "url": "https://learn.microsoft.com/pt-br/training/courses/az-900t00/?WT.mc_id=api_CatalogApi",
                "duration_in_minutes": 480,
                "levels": ["beginner"],
                "products": ["azure"],
                "subjects": ["cloud-computing"],
                "last_modified": "2026-11-10T12:00:00Z",
            },
            {
                "uid": "course.unsafe",
                "title": "Unsafe Host Course",
                "summary": "Cloud",
                "url": "https://evil.example.com/training/courses/bad/",
                "levels": ["beginner"],
                "products": ["azure"],
            },
        ]
    }
    paths_payload = {
        "learningPaths": [
            {
                "uid": "learn.python.intro",
                "title": "Primeiros passos com Python",
                "summary": "Introdução prática à linguagem Python.",
                "url": "https://learn.microsoft.com/pt-br/training/paths/python-first-steps/?WT.mc_id=api_CatalogApi&tab=1",
                "duration_in_minutes": 95,
                "levels": ["beginner"],
                "products": ["python", "vscode"],
                "subjects": ["development"],
                "last_modified": "2026-11-15T08:30:00+00:00",
            }
        ]
    }
    fetcher = FakeFetcher(
        {
            "https://learn.microsoft.com/api/catalog/?type=courses&locale=pt-br": json.dumps(courses_payload),
            "https://learn.microsoft.com/api/catalog/?type=learningPaths&locale=pt-br": json.dumps(paths_payload),
        }
    )
    source = MicrosoftLearnSource(fetcher)

    offers = source.fetch(
        SearchQuery(
            topics=("python", "kubernetes"),
            languages=("pt",),
            offer_filter="all",
            sources=("microsoft_learn",),
            limit=10,
            pages=1,
            resolve_links=False,
        )
    )

    assert len(offers) == 2
    path_offer, course_offer = offers

    assert path_offer.platform == "Microsoft Learn"
    assert path_offer.course_url == "https://learn.microsoft.com/pt-br/training/paths/python-first-steps/?tab=1"
    assert path_offer.udemy_url is None
    assert path_offer.language == "pt"
    assert path_offer.offer_kind == "free"
    assert path_offer.matched_topics == ("python",)
    assert "Trilha" in path_offer.description
    assert "1h 35min" in path_offer.description
    assert path_offer.published_at == datetime(2026, 11, 15, 8, 30, tzinfo=timezone.utc)

    # Topic "kubernetes" appeared past char 280 of summary and is still matched!
    assert course_offer.matched_topics == ("kubernetes",)
    assert course_offer.course_url == "https://learn.microsoft.com/pt-br/training/courses/az-900t00/"
    assert "Curso" in course_offer.description
    assert len(course_offer.description) <= 340


def test_microsoft_learn_skips_when_coupon_only_or_other_platform() -> None:
    fetcher = FakeFetcher({})
    source = MicrosoftLearnSource(fetcher)

    assert (
        source.fetch(
            SearchQuery(
                topics=("python",),
                languages=("pt",),
                offer_filter="coupon",
                sources=("microsoft_learn",),
                limit=10,
                pages=1,
                resolve_links=False,
            )
        )
        == []
    )
    assert (
        source.fetch(
            SearchQuery(
                topics=("python",),
                languages=("pt",),
                offer_filter="all",
                sources=("microsoft_learn",),
                limit=10,
                pages=1,
                resolve_links=False,
                platforms=("udemy",),
            )
        )
        == []
    )
    assert fetcher.requested_urls == []
