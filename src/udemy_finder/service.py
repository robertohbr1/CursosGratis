"""Orchestration service for concurrent search, filtering, deduplication, and link resolution."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from udemy_finder.http_client import HttpFetcher
from udemy_finder.models import (
    CourseOffer,
    LanguageCode,
    OfferFilter,
    OfferKind,
    SearchQuery,
    SearchResult,
    SourceError,
)
from udemy_finder.sources import build_sources
from udemy_finder.sources.base import CourseSource
from udemy_finder.sources.rss_source import resolve_udemy_link
from udemy_finder.text_utils import (
    extract_udemy_slug,
    match_topics,
    matches_platform_filter,
    normalize_text,
)

_MIN_DATE = datetime.min.replace(tzinfo=timezone.utc)


def _merge_tuple(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    merged = list(first)
    for item in second:
        if item not in merged:
            merged.append(item)
    return tuple(merged)


def _merge_offers(existing: CourseOffer, candidate: CourseOffer) -> CourseOffer:
    """Merge two offers for the same course, keeping the richer metadata."""
    preferred_udemy_url = existing.udemy_url or candidate.udemy_url
    preferred_course_url = existing.course_url or candidate.course_url
    preferred_coupon = existing.coupon_code or candidate.coupon_code
    preferred_kind: OfferKind = (
        "coupon"
        if (preferred_coupon or existing.offer_kind == "coupon" or candidate.offer_kind == "coupon")
        else "free"
    )
    preferred_lang: LanguageCode = (
        existing.language if existing.language != "unknown" else candidate.language
    )
    preferred_price = (
        existing.original_price
        if existing.original_price is not None
        else candidate.original_price
    )
    preferred_rating = (
        existing.rating if existing.rating is not None else candidate.rating
    )
    preferred_lectures = (
        existing.lectures if existing.lectures is not None else candidate.lectures
    )
    preferred_category = existing.category or candidate.category
    preferred_description = (
        existing.description
        if len(existing.description) >= len(candidate.description)
        else candidate.description
    )
    preferred_published = max(
        (dt for dt in (existing.published_at, candidate.published_at) if dt is not None),
        default=None,
    )
    existing_has_direct = existing.direct_url is not None
    preferred_title = existing.title if existing_has_direct else candidate.title
    preferred_source_url = existing.source_url if existing_has_direct else candidate.source_url
    preferred_platform = (
        existing.platform
        if existing_has_direct or not candidate.platform
        else candidate.platform
    )

    return CourseOffer(
        title=preferred_title,
        udemy_url=preferred_udemy_url,
        source_url=preferred_source_url,
        coupon_code=preferred_coupon,
        offer_kind=preferred_kind,
        language=preferred_lang,
        original_price=preferred_price,
        rating=preferred_rating,
        lectures=preferred_lectures,
        category=preferred_category,
        description=preferred_description,
        published_at=preferred_published,
        sources=_merge_tuple(existing.sources, candidate.sources),
        matched_topics=_merge_tuple(existing.matched_topics, candidate.matched_topics),
        platform=preferred_platform,
        course_url=preferred_course_url,
    )


def _dedup_key(offer: CourseOffer) -> str:
    slug = extract_udemy_slug(offer.udemy_url)
    if slug:
        return f"udemy:{slug}"
    if offer.course_url:
        return f"url:{offer.course_url.casefold().rstrip('/')}"
    return f"title:{normalize_text(offer.platform)}:{normalize_text(offer.title)}"


def _deduplicate_offers(offers: Sequence[CourseOffer]) -> list[CourseOffer]:
    deduped: list[CourseOffer] = []
    index_by_key: dict[str, int] = {}

    for offer in offers:
        key = _dedup_key(offer)
        if key in index_by_key:
            idx = index_by_key[key]
            deduped[idx] = _merge_offers(deduped[idx], offer)
        else:
            index_by_key[key] = len(deduped)
            deduped.append(offer)
    return deduped


def _matches_language(offer: CourseOffer, languages: tuple[str, ...]) -> bool:
    if not languages:
        return True
    if offer.language in languages:
        return True
    # Many English tech titles on RSS feeds have few stopwords and classify as unknown.
    return offer.language == "unknown" and "en" in languages


def _coupon_sort_key(offer: CourseOffer) -> tuple[bool, datetime, float]:
    return (
        offer.direct_url is not None,
        offer.published_at or _MIN_DATE,
        offer.rating or 0.0,
    )


def _free_sort_key(offer: CourseOffer) -> tuple[bool, float, datetime]:
    return (
        offer.direct_url is not None,
        offer.rating or 0.0,
        offer.published_at or _MIN_DATE,
    )


def _interleave_by_platform(
    offers: Sequence[CourseOffer],
    key_fn: Callable[[CourseOffer], tuple[object, ...]],
) -> list[CourseOffer]:
    if not offers:
        return []
    grouped: dict[str, list[CourseOffer]] = {}
    for offer in offers:
        platform_key = normalize_text(offer.platform) or "other"
        grouped.setdefault(platform_key, []).append(offer)

    sorted_groups = [
        sorted(group, key=key_fn, reverse=True)
        for group in grouped.values()
    ]
    if len(sorted_groups) == 1:
        return sorted_groups[0]

    sorted_groups.sort(key=lambda group: key_fn(group[0]), reverse=True)
    result: list[CourseOffer] = []
    max_group_len = max(len(group) for group in sorted_groups)
    for idx in range(max_group_len):
        for group in sorted_groups:
            if idx < len(group):
                result.append(group[idx])
    return result


def _rank_offers(
    offers: Sequence[CourseOffer],
    offer_filter: OfferFilter,
) -> list[CourseOffer]:
    """Order offers by relevance/freshness, balancing platforms and offer kinds."""
    if offer_filter == "coupon":
        return _interleave_by_platform(offers, _coupon_sort_key)
    if offer_filter == "free":
        return _interleave_by_platform(offers, _free_sort_key)

    coupons = _interleave_by_platform(
        [offer for offer in offers if offer.offer_kind == "coupon"],
        _coupon_sort_key,
    )
    frees = _interleave_by_platform(
        [offer for offer in offers if offer.offer_kind == "free"],
        _free_sort_key,
    )

    interleaved: list[CourseOffer] = []
    max_len = max(len(coupons), len(frees))
    for idx in range(max_len):
        if idx < len(coupons):
            interleaved.append(coupons[idx])
        if idx < len(frees):
            interleaved.append(frees[idx])
    return interleaved


class CourseSearchService:
    """Coordinates fetching, filtering, deduplication, and link resolution."""

    def __init__(
        self,
        fetcher: HttpFetcher,
        sources: Sequence[CourseSource] | None = None,
    ) -> None:
        self._fetcher = fetcher
        self._explicit_sources = list(sources) if sources is not None else None

    def search(self, query: SearchQuery) -> SearchResult:
        """Execute a search query across configured sources and return ranked results."""
        sources = (
            self._explicit_sources
            if self._explicit_sources is not None
            else build_sources(query.sources, self._fetcher)
        )
        raw_offers, errors = self._fetch_all(sources, query)
        filtered = self._filter_offers(raw_offers, query)
        deduped = _deduplicate_offers(filtered)
        deduped = _rank_offers(deduped, query.offer_filter)

        limit = max(1, query.limit)
        if query.resolve_links and deduped:
            candidate_pool = (
                deduped[: max(limit * 2, 15)]
                if query.only_udemy_links
                else deduped[:limit]
            )
            resolved = self._resolve_missing_links(candidate_pool)
            resolved = _deduplicate_offers(resolved)
            resolved = self._filter_by_offer_kind(resolved, query)
            if query.only_udemy_links:
                resolved = [offer for offer in resolved if offer.direct_url is not None]
            resolved = _rank_offers(resolved, query.offer_filter)
            limited = resolved[:limit]
        else:
            if query.only_udemy_links:
                deduped = [offer for offer in deduped if offer.direct_url is not None]
            limited = deduped[:limit]

        return SearchResult(
            query=query,
            offers=tuple(limited),
            errors=tuple(errors),
            total_candidates=len(raw_offers),
        )

    def _fetch_all(
        self,
        sources: Sequence[CourseSource],
        query: SearchQuery,
    ) -> tuple[list[CourseOffer], list[SourceError]]:
        if not sources:
            return [], []

        all_offers: list[CourseOffer] = []
        errors: list[SourceError] = []
        max_workers = min(8, len(sources))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(source.fetch, query): source.name
                for source in sources
            }
            for future in as_completed(future_map):
                source_name = future_map[future]
                try:
                    all_offers.extend(future.result())
                except Exception as exc:
                    errors.append(SourceError(source=source_name, message=str(exc)))
        return all_offers, errors

    def _filter_offers(
        self,
        offers: Sequence[CourseOffer],
        query: SearchQuery,
    ) -> list[CourseOffer]:
        matched: list[CourseOffer] = []
        for offer in offers:
            if not matches_platform_filter(offer.platform, query.platforms):
                continue
            if not _matches_language(offer, query.languages):
                continue
            if query.offer_filter != "all" and offer.offer_kind != query.offer_filter:
                continue
            if query.topics:
                topics_found = match_topics(
                    query.topics,
                    offer.title,
                    offer.category or "",
                    offer.description,
                )
                combined_topics = _merge_tuple(offer.matched_topics, topics_found)
                if not combined_topics:
                    continue
                matched.append(offer.with_updates(matched_topics=combined_topics))
            else:
                matched.append(offer)
        return matched

    def _filter_by_offer_kind(
        self,
        offers: Sequence[CourseOffer],
        query: SearchQuery,
    ) -> list[CourseOffer]:
        if query.offer_filter == "all":
            return list(offers)
        return [offer for offer in offers if offer.offer_kind == query.offer_filter]

    def _resolve_missing_links(
        self,
        offers: Sequence[CourseOffer],
    ) -> list[CourseOffer]:
        pending_indices = [
            idx
            for idx, offer in enumerate(offers)
            if offer.platform == "Udemy" and offer.udemy_url is None
        ]
        if not pending_indices:
            return list(offers)

        resolved = list(offers)
        max_workers = min(6, len(pending_indices))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(resolve_udemy_link, offers[idx], self._fetcher): idx
                for idx in pending_indices
            }
            for future in as_completed(future_map):
                idx = future_map[future]
                try:
                    resolved[idx] = future.result()
                except Exception:
                    continue
        return resolved
