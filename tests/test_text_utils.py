"""Tests for text normalization, topic matching, URL parsing, and language detection."""

import pytest

from udemy_finder.text_utils import (
    detect_language,
    extract_udemy_slug,
    extract_udemy_url_and_coupon,
    find_first_udemy_url,
    match_topics,
    matches_platform_filter,
    normalize_language_label,
    normalize_text,
    sanitize_rss_xml,
    sanitize_terminal_text,
    strip_html,
    validate_course_url,
)


def test_normalize_text_strip_html_and_sanitize_terminal() -> None:
    assert normalize_text("Programação Avançada em Python") == "programacao avancada em python"
    assert strip_html("<p>Aprenda <strong>Python</strong> &amp; IA</p>") == "Aprenda Python & IA"
    assert sanitize_terminal_text("\x1b[31mCurso\x1b[0m\x1b]8;;https://evil\x07\tFake\x00") == "Curso Fake"


def test_sanitize_rss_xml_escapes_bare_amps_and_rejects_doctype() -> None:
    raw = "<item><title>C# & .NET &amp; ASP.NET &#038; &#x26;</title></item>"
    sanitized = sanitize_rss_xml(raw)
    assert sanitized == "<item><title>C# &amp; .NET &amp; ASP.NET &#038; &#x26;</title></item>"

    cdata_html = "<item><description><![CDATA[<!DOCTYPE html><p>Course</p>]]></description></item>"
    assert sanitize_rss_xml(cdata_html) == cdata_html

    with pytest.raises(ValueError, match="DOCTYPE/ENTITY"):
        sanitize_rss_xml("<!DOCTYPE foo [<!ENTITY xxe '1'>]><rss/>")


def test_match_topics_respects_boundaries_and_accents() -> None:
    assert match_topics(["ia"], "Especialista em Vendas") == ()
    assert match_topics(["ia"], "Automação com IA Generativa") == ("ia",)
    assert match_topics(["ai"], "Email Marketing Mastery") == ()
    assert match_topics(["ai"], "Generative AI for Beginners") == ("ai",)
    assert match_topics(["c#"], "Curso de C++ Moderno") == ()
    assert match_topics(["c#"], "APIs REST com C# e .NET") == ("c#",)
    assert match_topics(["inteligência artificial"], "Curso de Inteligência Artificial") == (
        "inteligência artificial",
    )
    assert match_topics(["machine learning"], "Learn Machine and Deep Learning") == (
        "machine learning",
    )


def test_extract_udemy_url_coupon_and_slug_rejects_spoofing() -> None:
    url, coupon = extract_udemy_url_and_coupon(
        "https://www.udemy.com/course/python-completo/?couponCode=NOVFREE2&extra=1#frag"
    )
    assert url == "https://www.udemy.com/course/python-completo/?couponCode=NOVFREE2"
    assert coupon == "NOVFREE2"
    assert extract_udemy_slug(url) == "python-completo"

    empty_coupon_url, empty_coupon = extract_udemy_url_and_coupon(
        "https://udemy.com/course/curso-gratis/?couponCode="
    )
    assert empty_coupon_url == "https://www.udemy.com/course/curso-gratis/"
    assert empty_coupon is None

    invalid_coupon_url, invalid_coupon = extract_udemy_url_and_coupon(
        "https://www.udemy.com/course/curso-gratis/?couponCode=BAD$CODE"
    )
    assert invalid_coupon_url == "https://www.udemy.com/course/curso-gratis/"
    assert invalid_coupon is None

    for malicious in (
        "http://www.udemy.com/course/python/?couponCode=ABC",
        "https://udemy.com.evil.com/course/python/?couponCode=ABC",
        "https://fakeudemy.com/course/python/?couponCode=ABC",
        "https://www.udemy.com@evil.com/course/python/?couponCode=ABC",
        "https://www.udemy.com:8443/course/python/?couponCode=ABC",
        "https://reports.integraab.com/?couponCode=ABC",
    ):
        rejected_url, rejected_coupon = extract_udemy_url_and_coupon(malicious)
        assert rejected_url is None
        assert rejected_coupon is None


def test_find_first_udemy_url_prefers_link_with_coupon() -> None:
    html_body = """
    <a href="https://www.udemy.com/course/foo-bar/">Visit</a>
    <a href="https://www.udemy.com/course/foo-bar/?couponCode=SAVE100">Enroll</a>
    """
    assert find_first_udemy_url(html_body) == "https://www.udemy.com/course/foo-bar/?couponCode=SAVE100"


def test_language_normalization_and_detection() -> None:
    assert normalize_language_label("Portuguese") == "pt"
    assert normalize_language_label("English") == "en"
    assert normalize_language_label("Spanish") == "es"
    assert normalize_language_label("Japanese") == "other"
    assert normalize_language_label(None) == "unknown"

    assert detect_language("Masterclass de Engenharia de IA: Do Zero ao Herói") == "pt"
    assert detect_language("Complete Python Bootcamp for Beginners with Projects") == "en"
    assert detect_language("Crea tu Sistema con Laravel desde Cero y MySQL") == "es"
    assert detect_language("كورس البايثون المعتمد") == "other"
    assert detect_language("Docker & Kubernetes") == "unknown"


def test_validate_course_url_and_platform_matching() -> None:
    cleaned = validate_course_url(
        "https://learn.microsoft.com/pt-br/training/paths/az-900/?WT.mc_id=api_CatalogApi&tab=1",
        allowed_hosts=frozenset({"learn.microsoft.com"}),
        strip_query_params=frozenset({"wt.mc_id"}),
    )
    assert cleaned == "https://learn.microsoft.com/pt-br/training/paths/az-900/?tab=1"

    for unsafe in (
        "http://learn.microsoft.com/pt-br/training/paths/az-900/",
        "https://user:pass@learn.microsoft.com/pt-br/",
        "https://learn.microsoft.com:8443/pt-br/",
        "https://localhost/cursos",
        "https://127.0.0.1/cursos",
        "https://evil.com/cursos",
    ):
        assert validate_course_url(unsafe, allowed_hosts=frozenset({"learn.microsoft.com"})) is None

    assert matches_platform_filter("Microsoft Learn", ()) is True
    assert matches_platform_filter("Microsoft Learn", ("microsoft",)) is True
    assert matches_platform_filter("Fundação Bradesco", ("bradesco",)) is True
    assert matches_platform_filter("Coursera", ("udemy", "edx")) is False
