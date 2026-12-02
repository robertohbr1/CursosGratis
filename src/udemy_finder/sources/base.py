"""Protocol for Udemy course offer sources."""

from typing import Protocol

from udemy_finder.models import CourseOffer, SearchQuery


class CourseSource(Protocol):
    """Protocol implemented by every Udemy course/coupon data source."""

    name: str

    def fetch(self, query: SearchQuery) -> list[CourseOffer]:
        """Fetch candidate course offers matching the query parameters."""
        ...
