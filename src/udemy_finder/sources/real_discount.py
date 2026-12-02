"""Real Discount JSON API source for free and 100%-off Udemy courses."""

from datetime import datetime, timezone
import json
from urllib.parse import urlencode

from udemy_finder.http_client import HttpFetcher
from udemy_finder.models import CourseOffer, OfferKind, SearchQuery
from udemy_finder.text_utils import (
    extract_udemy_url_and_coupon,
    normalize_language_label,
    strip_html,
)

_API_BASE_URL = "https://cdn.real.discount/api/courses"
_PAGE_LIMIT = 50

_LANG_PARAM_MAP: dict[str, str] = {
    "pt": "Portuguese",
    "en": "English",
    "es": "Spanish",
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


def _as_dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, object]] = []
    for entry in value:
        if isinstance(entry, dict):
            typed_entry: dict[str, object] = {
                str(k): v for k, v in entry.items()
            }
            result.append(typed_entry)
    return result


def _parse_sale_start(raw: str) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


class RealDiscountSource:
    """CourseSource backed by the public Real Discount JSON endpoint."""

    name = "real_discount"

    def __init__(self, fetcher: HttpFetcher) -> None:
        self._fetcher = fetcher

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch Udemy free/coupon offers from Real Discount for the query."""
        language_params = self._resolve_language_params(query.languages)
        search_terms: list[str | None] = (
            [topic.strip() for topic in query.topics if topic.strip()]
            if query.topics
            else [None]
        )
        if not search_terms:
            search_terms = [None]

        offers: list[CourseOffer] = []
        max_pages = max(1, query.pages)
        sort_plans = self._resolve_sort_plans(query.offer_filter, max_pages)
        for lang_param in language_params:
            for search_term in search_terms:
                for sort_by, pages_count in sort_plans:
                    offers.extend(
                        self._fetch_pages(
                            lang_param,
                            search_term,
                            pages_count,
                            sort_by=sort_by,
                        )
                    )
        return offers

    def _resolve_sort_plans(
        self,
        offer_filter: str,
        max_pages: int,
    ) -> list[tuple[str, int]]:
        if offer_filter == "coupon":
            return [("sale_start", max_pages)]
        if offer_filter == "free":
            return [("rating", max_pages), ("sale_start", 1)]
        return [("sale_start", max_pages), ("rating", 1)]

    def _resolve_language_params(self, languages: tuple[str, ...]) -> list[str | None]:
        if not languages:
            return [None]
        mapped: list[str | None] = []
        for code in languages:
            param = _LANG_PARAM_MAP.get(code.casefold())
            if param and param not in mapped:
                mapped.append(param)
        return mapped or [None]

    def _fetch_pages(
        self,
        lang_param: str | None,
        search_term: str | None,
        max_pages: int,
        *,
        sort_by: str = "sale_start",
    ) -> list[CourseOffer]:
        collected: list[CourseOffer] = []
        for page in range(1, max_pages + 1):
            url = self._build_url(
                page=page,
                lang_param=lang_param,
                search_term=search_term,
                sort_by=sort_by,
            )
            payload_text = self._fetcher.get_text(url)
            try:
                parsed: object = json.loads(payload_text)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"JSON inválido recebido de {self.name} na página {page}: {exc.msg}"
                ) from exc

            if not isinstance(parsed, dict):
                break

            items = _as_dict_list(parsed.get("items"))
            if not items:
                break

            for raw_item in items:
                offer = self._parse_item(raw_item)
                if offer is not None:
                    collected.append(offer)

            current_page = _as_int(parsed.get("currentPage")) or page
            total_pages = _as_int(parsed.get("totalPages"))
            if total_pages is not None and current_page >= total_pages:
                break
        return collected

    def _build_url(
        self,
        *,
        page: int,
        lang_param: str | None,
        search_term: str | None,
        sort_by: str = "sale_start",
    ) -> str:
        params: dict[str, str] = {
            "page": str(page),
            "limit": str(_PAGE_LIMIT),
            "sortBy": sort_by,
            "store": "Udemy",
            "freeOnly": "true",
        }
        if lang_param:
            params["language"] = lang_param
        if search_term:
            params["search"] = search_term
        return f"{_API_BASE_URL}?{urlencode(params)}"

    def _parse_item(self, item: dict[str, object]) -> CourseOffer | None:
        item_type = _as_str(item.get("type")).casefold()
        if item_type == "ad":
            return None

        store = _as_str(item.get("store")).casefold()
        if store != "udemy":
            return None

        sale_price = _as_float(item.get("sale_price"))
        if sale_price is None or sale_price > 0:
            return None

        raw_url = _as_str(item.get("url"))
        udemy_url, coupon_code = extract_udemy_url_and_coupon(raw_url)
        if not udemy_url:
            return None

        title = strip_html(_as_str(item.get("name")))
        if not title:
            return None

        original_price = _as_float(item.get("price"))
        offer_kind: OfferKind = (
            "coupon"
            if coupon_code or (original_price is not None and original_price > 0)
            else "free"
        )
        slug = _as_str(item.get("slug"))
        source_url = (
            f"https://www.real.discount/offer/{slug}/" if slug else udemy_url
        )

        category_parts = [
            _as_str(item.get("category")),
            _as_str(item.get("subcategory")),
        ]
        category = " / ".join(part for part in category_parts if part) or None

        return CourseOffer(
            title=title,
            udemy_url=udemy_url,
            source_url=source_url,
            coupon_code=coupon_code,
            offer_kind=offer_kind,
            language=normalize_language_label(_as_str(item.get("language"))),
            original_price=original_price,
            rating=_as_float(item.get("rating")),
            lectures=_as_int(item.get("lectures")),
            category=category,
            description=strip_html(_as_str(item.get("description"))),
            published_at=_parse_sale_start(_as_str(item.get("sale_start"))),
            sources=(self.name,),
        )
