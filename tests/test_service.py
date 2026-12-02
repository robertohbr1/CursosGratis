"""Integration tests for CourseSearchService filtering, dedup, and error resilience."""

from datetime import datetime, timezone

from udemy_finder.http_client import HttpError
from udemy_finder.models import CourseOffer, SearchQuery
from udemy_finder.service import CourseSearchService


class StubFetcher:
    def __init__(self, pages: dict[str, str] | None = None) -> None:
        self.pages = pages or {}
        self.calls: list[str] = []

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        self.calls.append(url)
        if url not in self.pages:
            raise HttpError(f"HTTP 404 ao acessar {url}")
        return self.pages[url]


class StubSource:
    def __init__(self, name: str, offers: list[CourseOffer] | None = None, error: Exception | None = None) -> None:
        self.name = name
        self._offers = offers or []
        self._error = error

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        del query
        if self._error is not None:
            raise self._error
        return list(self._offers)


def _offer(
    *,
    title: str,
    source: str,
    udemy_url: str | None = None,
    course_url: str | None = None,
    platform: str = "Udemy",
    source_url: str = "https://example.com/item",
    coupon_code: str | None = None,
    language: str = "en",
    offer_kind: str = "coupon",
    rating: float | None = 4.5,
    published_at: datetime | None = None,
) -> CourseOffer:
    return CourseOffer(
        title=title,
        udemy_url=udemy_url,
        source_url=source_url,
        coupon_code=coupon_code,
        offer_kind=offer_kind,  # type: ignore[arg-type]
        language=language,  # type: ignore[arg-type]
        original_price=19.99 if offer_kind == "coupon" else 0.0,
        rating=rating,
        lectures=20,
        category="Development",
        description="Course description",
        published_at=published_at,
        sources=(source,),
        platform=platform,
        course_url=course_url,
    )


def test_service_deduplicates_merges_and_records_partial_errors() -> None:
    rd_offer = _offer(
        title="Master Python & FastAPI",
        source="real_discount",
        udemy_url="https://www.udemy.com/course/python-fastapi/?couponCode=PY100",
        source_url="https://www.real.discount/offer/python-fastapi/",
        coupon_code="PY100",
        language="en",
        published_at=datetime(2026, 11, 27, 22, 0, tzinfo=timezone.utc),
    )
    rss_duplicate = _offer(
        title="Master Python & FastAPI [100% OFF]",
        source="studybullet",
        udemy_url=None,
        source_url="https://studybullet.com/course/python-fastapi/",
        language="en",
    )
    rss_unique = _offer(
        title="Docker para Iniciantes",
        source="studybullet",
        udemy_url=None,
        source_url="https://studybullet.com/course/docker-pt/",
        language="pt",
    )
    unrelated = _offer(
        title="Excel Avançado para Finanças",
        source="real_discount",
        udemy_url="https://www.udemy.com/course/excel-pt/?couponCode=EX100",
        coupon_code="EX100",
        language="pt",
    )

    fetcher = StubFetcher(
        pages={
            "https://studybullet.com/course/python-fastapi/": (
                '<a href="https://www.udemy.com/course/python-fastapi/?couponCode=PY100">Go</a>'
            ),
            "https://studybullet.com/course/docker-pt/": (
                '<a href="https://www.udemy.com/course/docker-pt/?couponCode=DOCK100">Go</a>'
            ),
        }
    )
    service = CourseSearchService(
        fetcher,
        sources=[
            StubSource("real_discount", [rd_offer, unrelated]),
            StubSource("studybullet", [rss_duplicate, rss_unique]),
            StubSource("broken_source", error=HttpError("timeout")),
        ],
    )

    query = SearchQuery(
        topics=("python", "docker"),
        languages=("pt", "en"),
        offer_filter="all",
        sources=("real_discount", "studybullet", "broken_source"),
        limit=10,
        pages=1,
        resolve_links=True,
    )

    result = service.search(query)

    assert result.total_candidates == 4
    assert len(result.errors) == 1
    assert result.errors[0].source == "broken_source"

    # After resolving links, rss_duplicate merges with rd_offer via Udemy slug "python-fastapi".
    assert len(result.offers) == 2
    slugs = {offer.udemy_url for offer in result.offers}
    assert "https://www.udemy.com/course/python-fastapi/?couponCode=PY100" in slugs
    assert "https://www.udemy.com/course/docker-pt/?couponCode=DOCK100" in slugs

    python_offer = next(o for o in result.offers if "Python" in o.title)
    assert set(python_offer.sources) == {"real_discount", "studybullet"}
    assert python_offer.matched_topics == ("python",)

    # Unrelated offer was filtered out before link resolution, so never fetched.
    assert "https://www.real.discount/offer/excel-pt/" not in fetcher.calls


def test_service_allows_unknown_rss_language_when_en_is_selected() -> None:
    unknown_lang_offer = _offer(
        title="Docker Kubernetes",
        source="discudemy",
        udemy_url=None,
        source_url="https://www.discudemy.com/devops/docker-k8s",
        language="unknown",
    )
    spanish_offer = _offer(
        title="Curso de Docker desde Cero",
        source="discudemy",
        udemy_url=None,
        source_url="https://www.discudemy.com/devops/docker-es",
        language="es",
    )
    service = CourseSearchService(
        StubFetcher(),
        sources=[StubSource("discudemy", [unknown_lang_offer, spanish_offer])],
    )

    result = service.search(
        SearchQuery(
            topics=("docker",),
            languages=("pt", "en"),
            offer_filter="all",
            sources=("discudemy",),
            limit=10,
            pages=1,
            resolve_links=False,
            only_udemy_links=False,
        )
    )

    assert len(result.offers) == 1
    assert result.offers[0].title == "Docker Kubernetes"


def test_service_only_udemy_links_drops_unresolved_aggregator_items() -> None:
    unresolved = _offer(
        title="Docker without direct link",
        source="discudemy",
        udemy_url=None,
        source_url="https://www.discudemy.com/devops/docker-unresolved",
        language="en",
    )
    resolved_rss = _offer(
        title="Docker resolved from page",
        source="studybullet",
        udemy_url=None,
        source_url="https://studybullet.com/course/docker-resolved/",
        language="en",
    )
    fetcher = StubFetcher(
        pages={
            "https://studybullet.com/course/docker-resolved/": (
                '<a href="https://www.udemy.com/course/docker-resolved/?couponCode=DOCKFREE">Go</a>'
            )
        }
    )
    service = CourseSearchService(
        fetcher,
        sources=[StubSource("discudemy", [unresolved, resolved_rss])],
    )

    result = service.search(
        SearchQuery(
            topics=("docker",),
            languages=("en",),
            offer_filter="all",
            sources=("discudemy",),
            limit=10,
            pages=1,
            resolve_links=True,
            only_udemy_links=True,
        )
    )

    assert len(result.offers) == 1
    assert result.offers[0].udemy_url == "https://www.udemy.com/course/docker-resolved/?couponCode=DOCKFREE"


def test_service_interleaves_coupons_and_zero_cost_courses_and_filters_free() -> None:
    c1 = _offer(
        title="Python Coupon 1",
        source="real_discount",
        udemy_url="https://www.udemy.com/course/py-c1/?couponCode=C1",
        coupon_code="C1",
        offer_kind="coupon",
        published_at=datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc),
    )
    c2 = _offer(
        title="Python Coupon 2",
        source="real_discount",
        udemy_url="https://www.udemy.com/course/py-c2/?couponCode=C2",
        coupon_code="C2",
        offer_kind="coupon",
        published_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
    )
    f1 = _offer(
        title="Python Free Top Rated",
        source="class_central",
        udemy_url="https://www.udemy.com/course/py-f1/",
        offer_kind="free",
        rating=4.9,
        published_at=None,
    )
    f2 = _offer(
        title="Python Free Intro",
        source="class_central",
        udemy_url="https://www.udemy.com/course/py-f2/",
        offer_kind="free",
        rating=4.2,
        published_at=None,
    )

    service = CourseSearchService(
        StubFetcher(),
        sources=[StubSource("mixed", [c1, c2, f2, f1])],
    )

    all_result = service.search(
        SearchQuery(
            topics=("python",),
            languages=("en",),
            offer_filter="all",
            sources=("mixed",),
            limit=4,
            pages=1,
            resolve_links=False,
        )
    )
    assert [offer.title for offer in all_result.offers] == [
        "Python Coupon 1",
        "Python Free Top Rated",
        "Python Coupon 2",
        "Python Free Intro",
    ]

    free_result = service.search(
        SearchQuery(
            topics=("python",),
            languages=("en",),
            offer_filter="free",
            sources=("mixed",),
            limit=4,
            pages=1,
            resolve_links=False,
        )
    )
    assert [offer.title for offer in free_result.offers] == [
        "Python Free Top Rated",
        "Python Free Intro",
    ]


def test_service_balances_platforms_dedups_external_urls_and_keeps_verified_links() -> None:
    ms1 = _offer(
        title="Azure AI Fundamentals",
        source="microsoft_learn",
        platform="Microsoft Learn",
        course_url="https://learn.microsoft.com/pt-br/training/courses/ai-900/",
        source_url="https://learn.microsoft.com/pt-br/training/courses/ai-900/",
        offer_kind="free",
        language="pt",
        rating=None,
    )
    ms2 = _offer(
        title="Azure AI Fundamentals",
        source="class_central",
        platform="Microsoft Learn",
        course_url="https://learn.microsoft.com/pt-br/training/courses/ai-900/",
        source_url="https://learn.microsoft.com/pt-br/training/courses/ai-900/",
        offer_kind="free",
        language="pt",
        rating=4.8,
    )
    ms_other = _offer(
        title="Microsoft Python Path",
        source="microsoft_learn",
        platform="Microsoft Learn",
        course_url="https://learn.microsoft.com/pt-br/training/paths/python/",
        source_url="https://learn.microsoft.com/pt-br/training/paths/python/",
        offer_kind="free",
        language="pt",
        rating=None,
    )
    coursera1 = _offer(
        title="Coursera Python",
        source="class_central",
        platform="Coursera",
        course_url="https://www.classcentral.com/course/coursera-python-10",
        source_url="https://www.classcentral.com/course/coursera-python-10",
        offer_kind="free",
        language="en",
        rating=4.9,
    )
    bradesco1 = _offer(
        title="Fundamentos de Lógica",
        source="fundacao_bradesco",
        platform="Fundação Bradesco",
        course_url="https://www.ev.org.br/cursos/logica",
        source_url="https://www.ev.org.br/cursos/logica",
        offer_kind="free",
        language="pt",
        rating=None,
    )

    service = CourseSearchService(
        StubFetcher(),
        sources=[StubSource("multi", [ms1, ms2, ms_other, coursera1, bradesco1])],
    )

    all_result = service.search(
        SearchQuery(
            topics=(),
            languages=("pt", "en"),
            offer_filter="free",
            sources=("multi",),
            limit=10,
            pages=1,
            resolve_links=True,
            only_udemy_links=True,
        )
    )
    # ms1 and ms2 merge via identical course_url; all 4 unique external courses remain.
    assert len(all_result.offers) == 4
    first_three_platforms = [offer.platform for offer in all_result.offers[:3]]
    assert set(first_three_platforms) == {"Coursera", "Microsoft Learn", "Fundação Bradesco"}

    filtered_result = service.search(
        SearchQuery(
            topics=(),
            languages=("pt", "en"),
            offer_filter="free",
            sources=("multi",),
            limit=10,
            pages=1,
            resolve_links=False,
            platforms=("bradesco",),
        )
    )
    assert [offer.platform for offer in filtered_result.offers] == ["Fundação Bradesco"]
