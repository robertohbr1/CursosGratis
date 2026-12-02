"""Unit tests for RssCouponSource and direct Udemy link resolution."""

from udemy_finder.http_client import HttpError
from udemy_finder.models import SearchQuery
from udemy_finder.sources.rss_source import RssCouponSource, RssFeedConfig, resolve_udemy_link


class FakeFetcher:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        if url not in self.responses:
            raise HttpError(f"HTTP 500 ao acessar {url}")
        return self.responses[url]


def _empty_query() -> SearchQuery:
    return SearchQuery(
        topics=(),
        languages=("pt", "en"),
        offer_filter="all",
        sources=("tutorialbar",),
        limit=10,
        pages=1,
        resolve_links=True,
    )


def test_rss_source_handles_bare_ampersands_and_classifies_tags() -> None:
    xml_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>Docker & Kubernetes: Complete Practical Course</title>
          <link>https://tutorialbar.com/course/docker-k8s</link>
          <pubDate>Sat, 28 Nov 2026 00:06:05 GMT</pubDate>
          <category>DevOps</category>
          <description><![CDATA[<p>Learn Docker & Kubernetes from scratch</p>]]></description>
        </item>
        <item>
          <title>[Free] Python Basics</title>
          <link>https://www.discudemy.com/python/python-basics</link>
          <pubDate>Fri, 27 Nov 2026 20:00:00 +0000</pubDate>
          <description>Introductory course</description>
        </item>
      </channel>
    </rss>
    """
    feed_url = "https://www.tutorialbar.com/feed/"
    fetcher = FakeFetcher({feed_url: xml_payload})
    source = RssCouponSource(
        RssFeedConfig(name="tutorialbar", feed_url=feed_url),
        fetcher,
    )

    offers = source.fetch(_empty_query())
    assert len(offers) == 2
    assert offers[0].title == "Docker & Kubernetes: Complete Practical Course"
    assert offers[0].offer_kind == "coupon"
    assert offers[0].language == "en"
    assert offers[1].offer_kind == "free"


def test_freebiesglobal_filters_non_udemy_entries() -> None:
    xml_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>Project Management PMP</title>
          <link>https://freebiesglobal.com/pmp/</link>
          <category>Udemy</category>
          <description>PMP prep course</description>
        </item>
        <item>
          <title>Free Steam Game Giveaway</title>
          <link>https://freebiesglobal.com/steam-game/</link>
          <category>Games</category>
          <description>PC giveaway</description>
        </item>
      </channel>
    </rss>
    """
    feed_url = "https://freebiesglobal.com/feed/"
    fetcher = FakeFetcher({feed_url: xml_payload})
    source = RssCouponSource(
        RssFeedConfig(name="freebiesglobal", feed_url=feed_url, udemy_only_category=True),
        fetcher,
    )

    offers = source.fetch(_empty_query())
    assert len(offers) == 1
    assert offers[0].title == "Project Management PMP"


def test_resolve_udemy_link_extracts_coupon_and_falls_back_on_error() -> None:
    xml_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>[Free] Kotlin Practice Tests</title>
          <link>https://studybullet.com/course/kotlin-tests/</link>
          <description>200+ Kotlin questions</description>
        </item>
      </channel>
    </rss>
    """
    detail_html = (
        '<a class="btn" href="https://www.udemy.com/course/kotlin-tests/?couponCode=NOVFREE2">'
        "Get Course</a>"
    )
    fetcher = FakeFetcher(
        {
            "https://studybullet.com/feed/": xml_payload,
            "https://studybullet.com/course/kotlin-tests/": detail_html,
        }
    )
    source = RssCouponSource(
        RssFeedConfig(name="studybullet", feed_url="https://studybullet.com/feed/"),
        fetcher,
    )
    raw_offer = source.fetch(_empty_query())[0]
    assert raw_offer.udemy_url is None

    resolved = resolve_udemy_link(raw_offer, fetcher)
    assert resolved.udemy_url == "https://www.udemy.com/course/kotlin-tests/?couponCode=NOVFREE2"
    assert resolved.coupon_code == "NOVFREE2"
    assert resolved.offer_kind == "coupon"

    broken_fetcher = FakeFetcher({})
    unchanged = resolve_udemy_link(raw_offer, broken_fetcher)
    assert unchanged == raw_offer
