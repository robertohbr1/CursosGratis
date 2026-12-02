"""Microsoft Learn Catalog API source for free courses and learning paths."""

from datetime import datetime, timezone
import json
from urllib.parse import urlencode

from udemy_finder.http_client import HttpFetcher
from udemy_finder.models import CourseOffer, LanguageCode, SearchQuery
from udemy_finder.text_utils import (
    match_topics,
    matches_platform_filter,
    strip_html,
    validate_course_url,
)

_CATALOG_API_URL = "https://learn.microsoft.com/api/catalog/"
_ALLOWED_HOSTS = frozenset({"learn.microsoft.com"})
_STRIP_TRACKING_PARAMS = frozenset({"wt.mc_id"})
_MAX_DESCRIPTION_CHARS = 280
_MIN_DATE = datetime.min.replace(tzinfo=timezone.utc)

_LOCALE_BY_LANG: dict[str, tuple[str, LanguageCode]] = {
    "pt": ("pt-br", "pt"),
    "en": ("en-us", "en"),
    "es": ("es-es", "es"),
}
_DEFAULT_LOCALES: tuple[tuple[str, LanguageCode], ...] = (
    ("pt-br", "pt"),
    ("en-us", "en"),
)


def _as_str(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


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


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for entry in value:
        if isinstance(entry, str):
            cleaned = strip_html(entry)
            if cleaned:
                items.append(cleaned)
    return items


def _as_dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, object]] = []
    for entry in value:
        if isinstance(entry, dict):
            result.append({str(k): v for k, v in entry.items()})
    return result


def _parse_iso_datetime(raw: str) -> datetime | None:
    if not raw:
        return None
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_duration(minutes: int | None) -> str:
    if minutes is None or minutes <= 0:
        return ""
    hours, rem = divmod(minutes, 60)
    if hours and rem:
        return f"{hours}h {rem}min"
    if hours:
        return f"{hours}h"
    return f"{rem}min"


def _truncate_text(text: str, limit: int = _MAX_DESCRIPTION_CHARS) -> str:
    if len(text) <= limit:
        return text
    clipped = text[: limit - 1].rsplit(" ", 1)[0].rstrip(".,;:")
    return (clipped or text[: limit - 1]) + "…"


class MicrosoftLearnSource:
    """CourseSource backed by the public Microsoft Learn Catalog JSON API."""

    name = "microsoft_learn"

    def __init__(self, fetcher: HttpFetcher) -> None:
        self._fetcher = fetcher

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch free Microsoft Learn courses and learning paths matching query criteria."""
        if query.offer_filter == "coupon":
            return []
        if query.platforms and not matches_platform_filter("Microsoft Learn", query.platforms):
            return []

        locales = self._resolve_locales(query.languages)
        offers: list[CourseOffer] = []
        seen_keys: set[str] = set()
        browse_cap = max(query.limit * 2, 40)

        for locale, lang_code in locales:
            locale_offers: list[CourseOffer] = []
            for item_type, kind_label in (
                ("courses", "Curso"),
                ("learningPaths", "Trilha"),
            ):
                url = self._build_catalog_url(item_type=item_type, locale=locale)
                raw_json = self._fetcher.get_text(url, timeout=15.0)
                try:
                    parsed: object = json.loads(raw_json)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"JSON inválido recebido de {self.name} ({item_type}/{locale}): {exc.msg}"
                    ) from exc

                if not isinstance(parsed, dict):
                    continue

                for raw_item in _as_dict_list(parsed.get(item_type)):
                    parsed_offer = self._parse_item(
                        raw_item,
                        kind_label=kind_label,
                        lang_code=lang_code,
                        topics=query.topics,
                    )
                    if parsed_offer is None:
                        continue
                    dedup_key, offer = parsed_offer
                    if dedup_key in seen_keys:
                        continue
                    seen_keys.add(dedup_key)
                    locale_offers.append(offer)

            locale_offers.sort(
                key=lambda item: item.published_at or _MIN_DATE,
                reverse=True,
            )
            if not query.topics:
                locale_offers = locale_offers[:browse_cap]
            offers.extend(locale_offers)

        return offers

    def _resolve_locales(
        self,
        languages: tuple[str, ...],
    ) -> list[tuple[str, LanguageCode]]:
        if not languages:
            return list(_DEFAULT_LOCALES)
        selected: list[tuple[str, LanguageCode]] = []
        for code in languages:
            entry = _LOCALE_BY_LANG.get(code.casefold())
            if entry and entry not in selected:
                selected.append(entry)
        return selected or list(_DEFAULT_LOCALES)

    def _build_catalog_url(self, *, item_type: str, locale: str) -> str:
        params = urlencode({"type": item_type, "locale": locale})
        return f"{_CATALOG_API_URL}?{params}"

    def _parse_item(
        self,
        item: dict[str, object],
        *,
        kind_label: str,
        lang_code: LanguageCode,
        topics: tuple[str, ...],
    ) -> tuple[str, CourseOffer] | None:
        title = strip_html(_as_str(item.get("title")))
        if not title:
            return None

        course_url = validate_course_url(
            _as_str(item.get("url")),
            allowed_hosts=_ALLOWED_HOSTS,
            strip_query_params=_STRIP_TRACKING_PARAMS,
        )
        if not course_url:
            return None

        category_tokens: list[str] = []
        for token in [*_as_str_list(item.get("products")), *_as_str_list(item.get("subjects"))]:
            if token not in category_tokens:
                category_tokens.append(token)
            if len(category_tokens) >= 3:
                break
        category = " / ".join(category_tokens) or None

        full_summary = strip_html(_as_str(item.get("summary")))
        matched_topics: tuple[str, ...] = ()
        if topics:
            matched_topics = match_topics(topics, title, category or "", full_summary)
            if not matched_topics:
                return None

        levels = _as_str_list(item.get("levels"))
        duration_label = _format_duration(_as_int(item.get("duration_in_minutes")))

        meta_parts: list[str] = [kind_label]
        if levels:
            meta_parts.append(f"Nível: {levels[0]}")
        if duration_label:
            meta_parts.append(f"Duração: {duration_label}")

        header = " • ".join(meta_parts)
        summary_snippet = _truncate_text(full_summary) if full_summary else ""
        description = f"{header} — {summary_snippet}" if summary_snippet else header

        uid = _as_str(item.get("uid"))
        dedup_key = uid.casefold() if uid else course_url.casefold().rstrip("/")

        return dedup_key, CourseOffer(
            title=title,
            udemy_url=None,
            source_url=course_url,
            coupon_code=None,
            offer_kind="free",
            language=lang_code,
            original_price=0.0,
            rating=None,
            lectures=None,
            category=category,
            description=description,
            published_at=_parse_iso_datetime(_as_str(item.get("last_modified"))),
            sources=(self.name,),
            matched_topics=matched_topics,
            platform="Microsoft Learn",
            course_url=course_url,
        )
