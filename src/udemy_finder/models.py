"""Domain models for Udemy free-course and 100%-off coupon search."""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

OfferKind = Literal["coupon", "free"]
OfferFilter = Literal["all", "coupon", "free"]
LanguageCode = Literal["pt", "en", "es", "other", "unknown"]


@dataclass(frozen=True, slots=True)
class CourseOffer:
    """Normalized representation of a free or 100%-off Udemy course offer."""

    title: str
    udemy_url: str | None
    source_url: str
    coupon_code: str | None
    offer_kind: OfferKind
    language: LanguageCode
    original_price: float | None
    rating: float | None
    lectures: int | None
    category: str | None
    description: str
    published_at: datetime | None
    sources: tuple[str, ...]
    matched_topics: tuple[str, ...] = ()
    platform: str = "Udemy"
    course_url: str | None = None

    @property
    def direct_url(self) -> str | None:
        """Return the direct verified course URL (Udemy or external platform)."""
        return self.udemy_url or self.course_url

    @property
    def best_url(self) -> str:
        """Return the direct course URL when known, otherwise the aggregator URL."""
        return self.udemy_url or self.course_url or self.source_url

    def with_updates(
        self,
        *,
        udemy_url: str | None = None,
        coupon_code: str | None = None,
        offer_kind: OfferKind | None = None,
        matched_topics: tuple[str, ...] | None = None,
        course_url: str | None = None,
        platform: str | None = None,
    ) -> "CourseOffer":
        """Return a copy of this offer with updated fields."""
        return replace(
            self,
            udemy_url=udemy_url if udemy_url is not None else self.udemy_url,
            coupon_code=coupon_code if coupon_code is not None else self.coupon_code,
            offer_kind=offer_kind if offer_kind is not None else self.offer_kind,
            matched_topics=(
                matched_topics if matched_topics is not None else self.matched_topics
            ),
            course_url=course_url if course_url is not None else self.course_url,
            platform=platform if platform is not None else self.platform,
        )


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """User search criteria for querying free course and coupon sources."""

    topics: tuple[str, ...]
    languages: tuple[str, ...]
    offer_filter: OfferFilter
    sources: tuple[str, ...]
    limit: int
    pages: int
    resolve_links: bool
    only_udemy_links: bool = True
    platforms: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SourceError:
    """Non-fatal error raised while fetching or parsing an individual source."""

    source: str
    message: str


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Aggregated outcome of a search across all configured course sources."""

    query: SearchQuery
    offers: tuple[CourseOffer, ...]
    errors: tuple[SourceError, ...]
    total_candidates: int
