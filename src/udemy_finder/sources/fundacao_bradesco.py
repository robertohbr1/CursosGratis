"""Fundação Bradesco (Escola Virtual) source for free Portuguese courses."""

import re

from udemy_finder.http_client import HttpError, HttpFetcher
from udemy_finder.models import CourseOffer, SearchQuery
from udemy_finder.text_utils import (
    match_topics,
    matches_platform_filter,
    strip_html,
    validate_course_url,
)

_BASE_URL = "https://www.ev.org.br"
_CATALOG_URL = "https://www.ev.org.br/cursos"
_ALLOWED_HOSTS = frozenset({"www.ev.org.br", "ev.org.br"})
_MAX_PAGES = 4
_MAX_DESCRIPTION_CHARS = 280

_ARTICLE_RE = re.compile(
    r'<article\b([^>]*)>(.*?)</article>',
    re.IGNORECASE | re.DOTALL,
)
_CLASS_ATTR_RE = re.compile(r'class=["\']([^"\']+)["\']', re.IGNORECASE)
_TITLE_RE = re.compile(
    r'<h3\b[^>]*class=["\'][^"\']*m-card_title[^"\']*["\'][^>]*>(.*?)</h3>',
    re.IGNORECASE | re.DOTALL,
)
_DESC_RE = re.compile(
    r'<p\b[^>]*class=["\'][^"\']*m-card_desc[^"\']*["\'][^>]*>(.*?)</p>',
    re.IGNORECASE | re.DOTALL,
)
_LINK_RE = re.compile(
    r'<a\b[^>]*class=["\'][^"\']*m-card_link[^"\']*["\'][^>]*href=["\']([^"\']+)["\']',
    re.IGNORECASE | re.DOTALL,
)
_DURATION_RE = re.compile(
    r"Dura(?:ç|&#231;|&ccedil;)(?:ã|&#227;|&atilde;)o\s*<strong>(.*?)</strong>",
    re.IGNORECASE | re.DOTALL,
)
_LEVEL_RE = re.compile(r"N(?:í|&#237;|&iacute;)vel\s*<strong>(.*?)</strong>", re.IGNORECASE | re.DOTALL)

_AREA_CATEGORIES: dict[str, str] = {
    "-informatic": "Tecnologia / Informática",
    "-dev": "Desenvolvimento / Programação",
    "-adm": "Administração",
    "-finance": "Contabilidade e Finanças",
    "-educ": "Educação",
    "-business": "Negócios e Inovação",
    "-comunication": "Comunicação",
}


def _truncate_text(text: str, limit: int = _MAX_DESCRIPTION_CHARS) -> str:
    if len(text) <= limit:
        return text
    clipped = text[: limit - 1].rsplit(" ", 1)[0].rstrip(".,;:")
    return (clipped or text[: limit - 1]) + "…"


class FundacaoBradescoSource:
    """CourseSource scraping free Portuguese courses from Fundação Bradesco (ev.org.br)."""

    name = "fundacao_bradesco"

    def __init__(self, fetcher: HttpFetcher) -> None:
        self._fetcher = fetcher

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch free Portuguese courses from Fundação Bradesco."""
        if query.offer_filter == "coupon":
            return []
        if query.languages and "pt" not in query.languages:
            return []
        if query.platforms and not matches_platform_filter("Fundação Bradesco", query.platforms):
            return []

        offers: list[CourseOffer] = []
        seen_urls: set[str] = set()

        for page in range(1, _MAX_PAGES + 1):
            url = _CATALOG_URL if page == 1 else f"{_CATALOG_URL}?pagina={page}"
            try:
                page_html = self._fetcher.get_text(url, timeout=12.0)
            except HttpError:
                if page == 1:
                    raise
                break

            page_offers = self._parse_page(page_html, query.topics)
            raw_card_count = len(_ARTICLE_RE.findall(page_html))
            if raw_card_count == 0:
                break

            for offer in page_offers:
                assert offer.course_url is not None
                key = offer.course_url.casefold().rstrip("/")
                if key in seen_urls:
                    continue
                seen_urls.add(key)
                offers.append(offer)

        return offers

    def _parse_page(
        self,
        page_html: str,
        topics: tuple[str, ...],
    ) -> list[CourseOffer]:
        results: list[CourseOffer] = []
        for attrs, body in _ARTICLE_RE.findall(page_html):
            offer = self._parse_card(attrs, body, topics)
            if offer is not None:
                results.append(offer)
        return results

    def _parse_card(
        self,
        attrs: str,
        body: str,
        topics: tuple[str, ...],
    ) -> CourseOffer | None:
        title_match = _TITLE_RE.search(body)
        link_match = _LINK_RE.search(body)
        if not title_match or not link_match:
            return None

        title = strip_html(title_match.group(1))
        if not title:
            return None

        raw_href = link_match.group(1).strip()
        if raw_href.startswith("/"):
            raw_href = f"{_BASE_URL}{raw_href}"
        course_url = validate_course_url(raw_href, allowed_hosts=_ALLOWED_HOSTS)
        if not course_url:
            return None

        category = self._extract_category(attrs)
        desc_match = _DESC_RE.search(body)
        full_desc = strip_html(desc_match.group(1)) if desc_match else ""

        matched_topics: tuple[str, ...] = ()
        if topics:
            matched_topics = match_topics(topics, title, category or "", full_desc)
            if not matched_topics:
                return None

        duration_match = _DURATION_RE.search(body)
        level_match = _LEVEL_RE.search(body)
        duration = strip_html(duration_match.group(1)) if duration_match else ""
        level = strip_html(level_match.group(1)) if level_match else ""

        meta_parts: list[str] = []
        if duration:
            meta_parts.append(f"Duração: {duration}")
        if level:
            meta_parts.append(f"Nível: {level}")
        header = " • ".join(meta_parts)

        summary_snippet = _truncate_text(full_desc) if full_desc else ""
        if header and summary_snippet:
            description = f"{header} — {summary_snippet}"
        else:
            description = header or summary_snippet

        return CourseOffer(
            title=title,
            udemy_url=None,
            source_url=course_url,
            coupon_code=None,
            offer_kind="free",
            language="pt",
            original_price=0.0,
            rating=None,
            lectures=None,
            category=category,
            description=description,
            published_at=None,
            sources=(self.name,),
            matched_topics=matched_topics,
            platform="Fundação Bradesco",
            course_url=course_url,
        )

    def _extract_category(self, attrs: str) -> str | None:
        class_match = _CLASS_ATTR_RE.search(attrs)
        if not class_match:
            return None
        classes = class_match.group(1).split()
        for css_class in classes:
            if css_class in _AREA_CATEGORIES:
                return _AREA_CATEGORIES[css_class]
        return None
