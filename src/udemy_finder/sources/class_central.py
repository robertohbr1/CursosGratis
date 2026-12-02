"""Class Central source for permanently free ($0) courses across multiple platforms."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import json
import re
from urllib.parse import urlencode

from udemy_finder.http_client import HttpError, HttpFetcher
from udemy_finder.models import CourseOffer, SearchQuery
from udemy_finder.text_utils import (
    detect_language,
    extract_udemy_url_and_coupon,
    matches_platform_filter,
    normalize_language_label,
    normalize_text,
    strip_html,
    validate_course_url,
)

_SEARCH_URL = "https://www.classcentral.com/search"
_PROVIDER_URL_TEMPLATE = "https://www.classcentral.com/provider/{provider}"
_CC_HOSTS = frozenset({"www.classcentral.com", "classcentral.com"})
_TRACK_PROPS_RE = re.compile(r'data-track-props="([^"]+)"')
_PROVIDER_SLUG_RE = re.compile(r"^[a-z0-9-]+$")

_BROWSE_PROVIDERS: tuple[tuple[str, str], ...] = (
    ("udemy", "Udemy"),
    ("coursera", "Coursera"),
    ("edx", "edX"),
    ("freecodecamp", "freeCodeCamp"),
)

_LANG_PARAM_MAP: dict[str, str] = {
    "pt": "portuguese",
    "en": "english",
    "es": "spanish",
}


def _as_str(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _extract_raw_language(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return ""


def _is_external_only_platform(raw_platform: str) -> bool:
    return matches_platform_filter("Microsoft Learn", (raw_platform,)) or matches_platform_filter(
        "Fundação Bradesco", (raw_platform,)
    )


class ClassCentralSource:
    """CourseSource scraping permanently free course listings from Class Central."""

    name = "class_central"

    def __init__(self, fetcher: HttpFetcher) -> None:
        self._fetcher = fetcher

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch permanently free ($0) courses matching query topics, languages, and platforms."""
        if query.offer_filter == "coupon":
            return []

        lang_params = self._resolve_language_params(query.languages)
        topics = [topic.strip() for topic in query.topics if topic.strip()]
        urls = self._build_target_urls(
            topics=topics,
            lang_params=lang_params,
            requested_platforms=query.platforms,
        )
        if not urls:
            return []

        pages = self._fetch_pages(urls)
        offers: list[CourseOffer] = []
        seen_ids: set[int] = set()
        for page_html in pages:
            for offer, course_id in self._parse_page(page_html, query.platforms):
                if course_id is not None:
                    if course_id in seen_ids:
                        continue
                    seen_ids.add(course_id)
                offers.append(offer)
        return offers

    def _build_target_urls(
        self,
        *,
        topics: list[str],
        lang_params: list[str | None],
        requested_platforms: tuple[str, ...],
    ) -> list[str]:
        urls: list[str] = []
        if topics:
            only_udemy = (
                len(requested_platforms) == 1
                and normalize_text(requested_platforms[0]).strip() == "udemy"
            )
            for lang_param in lang_params:
                for topic in topics:
                    urls.append(
                        self._build_search_url(
                            topic=topic,
                            lang_param=lang_param,
                            provider="udemy" if only_udemy else None,
                        )
                    )
            return urls

        provider_slugs = self._resolve_browse_providers(requested_platforms)
        if not provider_slugs:
            return []
        for lang_param in lang_params:
            for provider_slug in provider_slugs:
                urls.append(
                    self._build_provider_url(
                        provider_slug=provider_slug,
                        lang_param=lang_param,
                    )
                )
        return urls

    def _resolve_browse_providers(self, requested_platforms: tuple[str, ...]) -> list[str]:
        if not requested_platforms:
            return [slug for slug, _ in _BROWSE_PROVIDERS]

        selected: list[str] = []
        for slug, display_name in _BROWSE_PROVIDERS:
            if matches_platform_filter(display_name, requested_platforms):
                selected.append(slug)

        for raw_platform in requested_platforms:
            norm = normalize_text(raw_platform).strip()
            if not norm or _is_external_only_platform(raw_platform):
                continue
            if _PROVIDER_SLUG_RE.match(norm) and norm not in selected:
                selected.append(norm)
        return selected

    def _fetch_pages(self, urls: list[str]) -> list[str]:
        if len(urls) == 1:
            return [self._fetcher.get_text(urls[0])]

        pages: list[str] = []
        errors: list[Exception] = []
        max_workers = min(4, len(urls))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {executor.submit(self._fetcher.get_text, url): idx for idx, url in enumerate(urls)}
            ordered: dict[int, str] = {}
            for future in as_completed(future_map):
                idx = future_map[future]
                try:
                    ordered[idx] = future.result()
                except (HttpError, OSError) as exc:
                    errors.append(exc)
            for idx in range(len(urls)):
                if idx in ordered:
                    pages.append(ordered[idx])

        if not pages and errors:
            raise errors[0]
        return pages

    def _resolve_language_params(self, languages: tuple[str, ...]) -> list[str | None]:
        if not languages:
            return [None]
        mapped: list[str | None] = []
        for code in languages:
            param = _LANG_PARAM_MAP.get(code.casefold())
            if param and param not in mapped:
                mapped.append(param)
        return mapped or [None]

    def _build_search_url(
        self,
        *,
        topic: str,
        lang_param: str | None,
        provider: str | None = None,
    ) -> str:
        params: dict[str, str] = {
            "q": topic,
            "free": "true",
        }
        if provider:
            params["provider"] = provider
        if lang_param:
            params["lang"] = lang_param
        return f"{_SEARCH_URL}?{urlencode(params)}"

    def _build_provider_url(self, *, provider_slug: str, lang_param: str | None) -> str:
        params: dict[str, str] = {"free": "true"}
        if lang_param:
            params["lang"] = lang_param
        base = _PROVIDER_URL_TEMPLATE.format(provider=provider_slug)
        return f"{base}?{urlencode(params)}"

    def _parse_page(
        self,
        page_html: str,
        requested_platforms: tuple[str, ...] = (),
    ) -> list[tuple[CourseOffer, int | None]]:
        results: list[tuple[CourseOffer, int | None]] = []
        seen_page_ids: set[int] = set()

        for raw_attr in _TRACK_PROPS_RE.findall(page_html):
            decoded = html.unescape(raw_attr)
            try:
                parsed: object = json.loads(decoded)
            except json.JSONDecodeError:
                continue

            if not isinstance(parsed, dict):
                continue

            typed_obj: dict[str, object] = {str(k): v for k, v in parsed.items()}
            # Sidebar recommendation widgets set cc_source_section to None.
            if "cc_source_section" in typed_obj and typed_obj.get("cc_source_section") is None:
                continue

            course_id = _as_int(typed_obj.get("course_id"))
            if course_id is not None:
                if course_id in seen_page_ids:
                    continue
                seen_page_ids.add(course_id)

            offer = self._parse_course(typed_obj, course_id, requested_platforms)
            if offer is not None:
                results.append((offer, course_id))
        return results

    def _build_cc_course_url(self, course_slug: str, course_id: int | None) -> str | None:
        suffix = f"-{course_id}" if course_id is not None else ""
        if suffix and not course_slug.endswith(suffix):
            raw_url = f"https://www.classcentral.com/course/{course_slug}{suffix}"
        else:
            raw_url = f"https://www.classcentral.com/course/{course_slug}"
        return validate_course_url(raw_url, allowed_hosts=_CC_HOSTS)

    def _parse_course(
        self,
        obj: dict[str, object],
        course_id: int | None,
        requested_platforms: tuple[str, ...] = (),
    ) -> CourseOffer | None:
        if obj.get("course_is_free") is not True:
            return None

        raw_provider = strip_html(_as_str(obj.get("course_provider")))
        if not raw_provider:
            return None

        course_slug = _as_str(obj.get("course_slug"))
        if not course_slug:
            return None

        title = strip_html(_as_str(obj.get("course_name")))
        if not title:
            return None

        institution = strip_html(_as_str(obj.get("course_institution")))
        cc_url = self._build_cc_course_url(course_slug, course_id)

        udemy_url: str | None = None
        if raw_provider.casefold() == "udemy":
            if not course_slug.casefold().startswith("udemy-"):
                return None
            udemy_slug = course_slug[len("udemy-") :]
            udemy_url, _ = extract_udemy_url_and_coupon(
                f"https://www.udemy.com/course/{udemy_slug}/"
            )
            if not udemy_url:
                return None
            platform = "Udemy"
            if not matches_platform_filter(platform, requested_platforms):
                return None
            course_url = udemy_url
            source_url = cc_url or _PROVIDER_URL_TEMPLATE.format(provider="udemy")
        else:
            if not cc_url:
                return None
            platform = (
                institution
                if (raw_provider.casefold() == "independent" and institution)
                else raw_provider
            )
            if not matches_platform_filter(platform, requested_platforms):
                return None
            course_url = cc_url
            source_url = cc_url

        raw_lang = _extract_raw_language(obj.get("course_language"))
        language = normalize_language_label(raw_lang) if raw_lang else detect_language(title)

        level = strip_html(_as_str(obj.get("course_level")))
        desc_parts: list[str] = []
        if institution and institution.casefold() != platform.casefold():
            desc_parts.append(f"Instituição: {institution}")
        if level:
            desc_parts.append(f"Nível: {level}")
        if obj.get("course_certificate") is True:
            desc_parts.append("Certificado grátis")
        description = " • ".join(desc_parts)

        category = strip_html(_as_str(obj.get("course_subject"))) or None

        return CourseOffer(
            title=title,
            udemy_url=udemy_url,
            source_url=source_url,
            coupon_code=None,
            offer_kind="free",
            language=language,
            original_price=0.0,
            rating=_as_float(obj.get("course_avg_rating")),
            lectures=None,
            category=category,
            description=description,
            published_at=None,
            sources=(self.name,),
            platform=platform,
            course_url=course_url,
        )
