"""Unit tests for FundacaoBradescoSource using deterministic HTML fixtures."""

from udemy_finder.models import SearchQuery
from udemy_finder.sources.fundacao_bradesco import FundacaoBradescoSource


class FakeFetcher:
    def __init__(self, responses: dict[str, str]) -> None:
        self.responses = responses
        self.requested_urls: list[str] = []

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        del timeout
        self.requested_urls.append(url)
        return self.responses[url]


def test_fundacao_bradesco_parses_cards_entities_and_stops_on_empty_page() -> None:
    page1 = """
    <article class="m-card -informatic" data-card-id="212">
      <div class="m-card_ctn">
        <h3 class="m-card_title">AI-900 - Fundamentos de IA no Azure</h3>
        <p class="m-card_desc">Aprenda intelig&#234;ncia artificial na nuvem Microsoft.</p>
        <div class="m-info m-card_foot">
          <p class="m-info_desc">Dura&#231;&#227;o <strong>16h</strong></p>
          <p class="m-info_desc">N&#237;vel <strong>Iniciante</strong></p>
        </div>
      </div>
      <a class="m-card_link" href="/cursos/AI900Azure">AI-900</a>
    </article>
    <article class="m-card -adm" data-card-id="203">
      <div class="m-card_ctn">
        <h3 class="m-card_title">An&#225;lise de Balan&#231;os</h3>
        <p class="m-card_desc">Curso de finan&#231;as empresariais.</p>
      </div>
      <a class="m-card_link" href="/cursos/analise-balancos">Analise</a>
    </article>
    """
    page2 = "<div class='no-cards'></div>"

    fetcher = FakeFetcher(
        {
            "https://www.ev.org.br/cursos": page1,
            "https://www.ev.org.br/cursos?pagina=2": page2,
        }
    )
    source = FundacaoBradescoSource(fetcher)

    offers = source.fetch(
        SearchQuery(
            topics=(),
            languages=("pt", "en"),
            offer_filter="all",
            sources=("fundacao_bradesco",),
            limit=10,
            pages=1,
            resolve_links=False,
        )
    )

    assert fetcher.requested_urls == [
        "https://www.ev.org.br/cursos",
        "https://www.ev.org.br/cursos?pagina=2",
    ]
    assert len(offers) == 2

    ai_offer, adm_offer = offers
    assert ai_offer.platform == "Fundação Bradesco"
    assert ai_offer.title == "AI-900 - Fundamentos de IA no Azure"
    assert ai_offer.course_url == "https://www.ev.org.br/cursos/AI900Azure"
    assert ai_offer.category == "Tecnologia / Informática"
    assert ai_offer.language == "pt"
    assert "Duração: 16h" in ai_offer.description
    assert "Nível: Iniciante" in ai_offer.description

    assert adm_offer.title == "Análise de Balanços"
    assert adm_offer.category == "Administração"


def test_fundacao_bradesco_skips_for_non_pt_coupon_or_other_platform() -> None:
    fetcher = FakeFetcher({})
    source = FundacaoBradescoSource(fetcher)

    for kwargs in (
        {"languages": ("en",), "offer_filter": "all", "platforms": ()},
        {"languages": ("pt",), "offer_filter": "coupon", "platforms": ()},
        {"languages": ("pt",), "offer_filter": "all", "platforms": ("coursera",)},
    ):
        offers = source.fetch(
            SearchQuery(
                topics=(),
                sources=("fundacao_bradesco",),
                limit=10,
                pages=1,
                resolve_links=False,
                **kwargs,  # type: ignore[arg-type]
            )
        )
        assert offers == []

    assert fetcher.requested_urls == []
