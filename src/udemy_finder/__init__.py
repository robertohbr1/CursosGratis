"""Udemy Finder package for discovering free courses and 100%-off coupons across platforms."""

from udemy_finder.models import CourseOffer, SearchQuery, SearchResult, SourceError
from udemy_finder.service import CourseSearchService

__all__ = [
    "CourseOffer",
    "CourseSearchService",
    "SearchQuery",
    "SearchResult",
    "SourceError",
]
