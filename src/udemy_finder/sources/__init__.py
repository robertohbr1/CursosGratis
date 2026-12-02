"""Registry and factory for available free-course and coupon offer sources."""

from collections.abc import Sequence

from udemy_finder.http_client import HttpFetcher
from udemy_finder.sources.base import CourseSource
from udemy_finder.sources.class_central import ClassCentralSource
from udemy_finder.sources.fundacao_bradesco import FundacaoBradescoSource
from udemy_finder.sources.microsoft_learn import MicrosoftLearnSource
from udemy_finder.sources.real_discount import RealDiscountSource
from udemy_finder.sources.rss_source import RssCouponSource, RssFeedConfig

DEFAULT_SOURCES: tuple[str, ...] = (
    "real_discount",
    "class_central",
    "microsoft_learn",
    "fundacao_bradesco",
    "studybullet",
    "tutorialbar",
    "discudemy",
    "freebiesglobal",
)

_RSS_CONFIGS: dict[str, RssFeedConfig] = {
    "studybullet": RssFeedConfig(
        name="studybullet",
        feed_url="https://studybullet.com/feed/",
    ),
    "tutorialbar": RssFeedConfig(
        name="tutorialbar",
        feed_url="https://www.tutorialbar.com/feed/",
    ),
    "discudemy": RssFeedConfig(
        name="discudemy",
        feed_url="https://www.discudemy.com/feed",
    ),
    "freebiesglobal": RssFeedConfig(
        name="freebiesglobal",
        feed_url="https://freebiesglobal.com/feed/",
        udemy_only_category=True,
    ),
}


def build_sources(
    source_names: Sequence[str],
    fetcher: HttpFetcher,
) -> list[CourseSource]:
    """Instantiate CourseSource objects for the requested source names."""
    sources: list[CourseSource] = []
    seen: set[str] = set()
    for raw_name in source_names:
        name = raw_name.strip().casefold()
        if not name or name in seen:
            continue
        seen.add(name)
        if name == "real_discount":
            sources.append(RealDiscountSource(fetcher))
            continue
        if name == "class_central":
            sources.append(ClassCentralSource(fetcher))
            continue
        if name == "microsoft_learn":
            sources.append(MicrosoftLearnSource(fetcher))
            continue
        if name == "fundacao_bradesco":
            sources.append(FundacaoBradescoSource(fetcher))
            continue
        rss_config = _RSS_CONFIGS.get(name)
        if rss_config is not None:
            sources.append(RssCouponSource(rss_config, fetcher))
            continue
        raise ValueError(
            f"Fonte desconhecida: '{raw_name}'. Opções válidas: {', '.join(DEFAULT_SOURCES)}"
        )
    return sources
