"""Unit tests for the self-contained HTML report formatter."""

from datetime import datetime, timezone

from udemy_finder.html_formatter import format_html
from udemy_finder.models import CourseOffer, SearchQuery, SearchResult, SourceError


def _query() -> SearchQuery:
    return SearchQuery(
        topics=("python",),
        languages=("pt", "en"),
        offer_filter="all",
        sources=("real_discount", "microsoft_learn"),
        limit=25,
        pages=1,
        resolve_links=False,
    )


def test_html_formatter_escapes_xss_blocks_unsafe_urls_and_renders_platforms() -> None:
    udemy_xss = CourseOffer(
        title='<script>alert("xss")</script>Python Pro',
        udemy_url="https://www.udemy.com/course/python-pro/?couponCode=SAFE100",
        source_url="https://www.real.discount/offer/python-pro/",
        coupon_code='COUPON" onclick="alert(1)',
        offer_kind="coupon",
        language="en",
        original_price=49.99,
        rating=4.8,
        lectures=30,
        category="Dev & <Ops>",
        description="<b>Descrição</b> com <script>bad()</script>",
        published_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        sources=("real_discount",),
        matched_topics=("python",),
        platform="Udemy",
        course_url="https://www.udemy.com/course/python-pro/?couponCode=SAFE100",
    )
    unsafe_link_offer = CourseOffer(
        title="Malicious Link Course",
        udemy_url=None,
        source_url="javascript:alert(1)",
        coupon_code=None,
        offer_kind="free",
        language="pt",
        original_price=0.0,
        rating=None,
        lectures=None,
        category=None,
        description="Teste de segurança",
        published_at=None,
        sources=("microsoft_learn",),
        platform="Microsoft Learn",
        course_url="javascript:alert(1)",
    )

    result = SearchResult(
        query=_query(),
        offers=(udemy_xss, unsafe_link_offer),
        errors=(SourceError(source="discudemy", message="Timeout <5s>"),),
        total_candidates=10,
    )

    html_doc = format_html(result)

    assert "<!DOCTYPE html>" in html_doc
    assert '<script>alert("xss")</script>' not in html_doc
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;Python Pro" in html_doc
    assert 'href="javascript:alert(1)"' not in html_doc
    assert "Link indisponível" in html_doc
    assert 'data-coupon="COUPON&quot; onclick=&quot;alert(1)"' in html_doc
    assert 'data-platform="Udemy"' in html_doc
    assert 'data-platform="Microsoft Learn"' in html_doc
    assert "Avisos de fontes (1)" in html_doc
    assert "Timeout &lt;5s&gt;" in html_doc


def test_html_formatter_renders_empty_state() -> None:
    result = SearchResult(
        query=_query(),
        offers=(),
        errors=(),
        total_candidates=0,
    )

    html_doc = format_html(result)

    assert "Nenhum curso encontrado" in html_doc
    assert "Mostrando 0 de 0 cursos" in html_doc
