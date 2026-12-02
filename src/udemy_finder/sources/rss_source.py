"""RSS feed sources for Udemy 100%-off coupons and free courses."""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
import xml.etree.ElementTree as ET

from udemy_finder.http_client import HttpError, HttpFetcher
from udemy_finder.models import CourseOffer, OfferKind, SearchQuery
from udemy_finder.text_utils import (
    detect_language,
    extract_udemy_url_and_coupon,
    find_first_udemy_url,
    sanitize_rss_xml,
    strip_html,
)

_FREE_TAG_RE = re.compile(r"\[free\]", re.IGNORECASE)
_COUPON_TAG_RE = re.compile(r"(\[100%\s*off\]|100%\s*off|coupon)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RssFeedConfig:
    """Configuration for a WordPress/RSS Udemy coupon aggregator feed."""

    name: str
    feed_url: str
    udemy_only_category: bool = False


def _parse_pub_date(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    try:
        dt = parsedate_to_datetime(raw.strip())
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _infer_offer_kind(title: str, categories: list[str]) -> OfferKind:
    if _COUPON_TAG_RE.search(title):
        return "coupon"
    if _FREE_TAG_RE.search(title):
        return "free"
    joined_cats = " ".join(categories).casefold()
    if "free courses" in joined_cats and "coupon" not in joined_cats:
        return "free"
    return "coupon"


def _is_udemy_item(title: str, description: str, categories: list[str]) -> bool:
    joined_cats = " ".join(categories).casefold()
    if "udemy" in joined_cats:
        return True
    if "udemy" in title.casefold() or "udemy" in description.casefold():
        return True
    return "courses" in joined_cats or "free courses" in joined_cats


def resolve_udemy_link(offer: CourseOffer, fetcher: HttpFetcher) -> CourseOffer:
    """Fetch an RSS offer's detail page to extract the direct Udemy coupon link."""
    if offer.udemy_url is not None:
        return offer
    try:
        page_html = fetcher.get_text(offer.source_url, timeout=8.0)
    except HttpError:
        return offer

    found = find_first_udemy_url(page_html)
    if not found:
        return offer

    udemy_url, coupon_code = extract_udemy_url_and_coupon(found)
    if not udemy_url:
        return offer

    new_kind: OfferKind = "coupon" if coupon_code else offer.offer_kind
    return offer.with_updates(
        udemy_url=udemy_url,
        coupon_code=coupon_code,
        offer_kind=new_kind,
    )


class RssCouponSource:
    """CourseSource reading standard or slightly malformed RSS feeds."""

    def __init__(self, config: RssFeedConfig, fetcher: HttpFetcher) -> None:
        self._config = config
        self.name = config.name
        self._fetcher = fetcher

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch and normalize all items from the configured RSS feed."""
        del query
        raw_xml = self._fetcher.get_text(self._config.feed_url)
        sanitized = sanitize_rss_xml(raw_xml)
        try:
            root = ET.fromstring(sanitized)
        except ET.ParseError as exc:
            raise ValueError(
                f"XML inválido recebido de {self.name}: {exc}"
            ) from exc

        offers: list[CourseOffer] = []
        for item in root.findall(".//item"):
            offer = self._parse_item(item)
            if offer is not None:
                offers.append(offer)
        return offers

    def _parse_item(self, item: ET.Element) -> CourseOffer | None:
        raw_title = (item.findtext("title") or "").strip()
        title = strip_html(raw_title)
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            return None

        categories = [
            cat.text.strip()
            for cat in item.findall("category")
            if cat.text and cat.text.strip()
        ]
        description = strip_html(item.findtext("description") or "")

        if self._config.udemy_only_category and not _is_udemy_item(
            title, description, categories
        ):
            return None

        direct_udemy, direct_coupon = extract_udemy_url_and_coupon(link)
        if not direct_udemy:
            embedded = find_first_udemy_url(item.findtext("description") or "")
            if embedded:
                direct_udemy, direct_coupon = extract_udemy_url_and_coupon(embedded)

        offer_kind: OfferKind = (
            "coupon" if direct_coupon else _infer_offer_kind(title, categories)
        )
        category_str = ", ".join(categories) if categories else None
        return CourseOffer(
            title=title,
            udemy_url=direct_udemy,
            source_url=link,
            coupon_code=direct_coupon,
            offer_kind=offer_kind,
            language=detect_language(title, description),
            original_price=None,
            rating=None,
            lectures=None,
            category=category_str,
            description=description,
            published_at=_parse_pub_date(item.findtext("pubDate")),
            sources=(self.name,),
        )
