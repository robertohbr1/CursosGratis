"""Unit tests for the CLI parser, interactive prompt, formatters, and exit codes."""

from datetime import datetime, timezone
import io
import json
from pathlib import Path

from udemy_finder.cli import main
from udemy_finder.models import CourseOffer, SearchQuery, SearchResult


class RecordingSearchService:
    def __init__(self) -> None:
        self.last_query: SearchQuery | None = None

    def search(self, query: SearchQuery) -> SearchResult:
        self.last_query = query
        offer = CourseOffer(
            title="Python Completo com Projetos",
            udemy_url="https://www.udemy.com/course/python-projetos/?couponCode=FREE100",
            source_url="https://www.real.discount/offer/python-projetos/",
            coupon_code="FREE100",
            offer_kind="coupon",
            language="pt",
            original_price=84.99,
            rating=4.7,
            lectures=35,
            category="Development",
            description="Curso prático",
            published_at=datetime(2026, 11, 27, 21, 0, tzinfo=timezone.utc),
            sources=("real_discount",),
            matched_topics=("python",),
        )
        return SearchResult(
            query=query,
            offers=(offer,),
            errors=(),
            total_candidates=1,
        )


def test_cli_parses_positional_and_flag_topics_and_renders_terminal() -> None:
    service = RecordingSearchService()
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = main(
        ["python", "docker, ia", "-t", "python, aws", "--lang", "pt,en", "--no-resolve-links"],
        service=service,
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    assert stderr.getvalue() == ""
    assert service.last_query is not None
    assert service.last_query.topics == ("python", "docker", "ia", "aws")
    assert service.last_query.languages == ("pt", "en")
    assert service.last_query.resolve_links is False
    assert service.last_query.only_udemy_links is True
    output = stdout.getvalue()
    assert "[CUPOM 100%] [Udemy] Python Completo com Projetos" in output
    assert "Plataforma: Udemy" in output
    assert "1 cupom 100%, 0 grátis/custo zero" in output
    assert "Cupom: FREE100" in output


def test_cli_type_free_passes_offer_filter_free() -> None:
    service = RecordingSearchService()
    stdout = io.StringIO()

    code = main(
        ["python", "--type", "free", "--no-interactive"],
        service=service,
        stdout=stdout,
        stderr=io.StringIO(),
    )

    assert code == 0
    assert service.last_query is not None
    assert service.last_query.offer_filter == "free"


def test_cli_allow_aggregator_links_and_sanitizes_ansi_output() -> None:
    class AnsiService:
        def __init__(self) -> None:
            self.last_query: SearchQuery | None = None

        def search(self, query: SearchQuery) -> SearchResult:
            self.last_query = query
            offer = CourseOffer(
                title="\x1b[31mPython\x1b[0m Seguro",
                udemy_url="https://www.udemy.com/course/python-seguro/?couponCode=SAFE100",
                source_url="https://www.real.discount/offer/python-seguro/",
                coupon_code="SAFE\x1b[32m100",
                offer_kind="coupon",
                language="pt",
                original_price=None,
                rating=None,
                lectures=None,
                category=None,
                description="",
                published_at=None,
                sources=("real_discount",),
                matched_topics=("python",),
            )
            return SearchResult(query=query, offers=(offer,), errors=(), total_candidates=1)

    service = AnsiService()
    stdout = io.StringIO()
    code = main(
        ["python", "--allow-aggregator-links", "--no-interactive"],
        service=service,  # type: ignore[arg-type]
        stdout=stdout,
        stderr=io.StringIO(),
    )

    assert code == 0
    assert service.last_query is not None
    assert service.last_query.only_udemy_links is False
    output = stdout.getvalue()
    assert "\x1b" not in output
    assert "Python Seguro" in output
    assert "Cupom: SAFE100" in output


def test_cli_interactive_prompt_reads_comma_separated_topics() -> None:
    service = RecordingSearchService()
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = main(
        [],
        service=service,
        input_fn=lambda _prompt: "react, typescript",
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    assert service.last_query is not None
    assert service.last_query.topics == ("react", "typescript")


def test_cli_output_infers_json_and_markdown_formats(tmp_path: Path) -> None:
    service = RecordingSearchService()
    json_path = tmp_path / "cursos.json"
    md_path = tmp_path / "cursos.md"

    code_json = main(
        ["python", "--no-interactive", "-o", str(json_path)],
        service=service,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    code_md = main(
        ["python", "--no-interactive", "-o", str(md_path)],
        service=service,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert code_json == 0
    assert code_md == 0

    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert parsed["count"] == 1
    assert parsed["offers"][0]["coupon_code"] == "FREE100"

    md_text = md_path.read_text(encoding="utf-8")
    assert "# Cursos Grátis / Cupom 100%" in md_text
    assert "[Python Completo com Projetos](https://www.udemy.com/course/python-projetos/?couponCode=FREE100)" in md_text


def test_cli_platforms_html_output_and_open_browser(tmp_path: Path) -> None:
    service = RecordingSearchService()
    html_path = tmp_path / "relatorio.html"
    opened_uris: list[str] = []

    def fake_open(uri: str) -> bool:
        opened_uris.append(uri)
        return True

    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(
        [
            "python",
            "--platforms",
            "udemy, Microsoft Learn, bradesco, udemy",
            "--no-interactive",
            "-o",
            str(html_path),
            "--open",
        ],
        service=service,
        open_browser_fn=fake_open,
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    assert stderr.getvalue() == ""
    assert service.last_query is not None
    assert service.last_query.platforms == ("udemy", "Microsoft Learn", "bradesco")
    assert html_path.exists()
    html_text = html_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "Python Completo com Projetos" in html_text
    assert opened_uris == [html_path.resolve().as_uri()]
    assert "Abrindo no navegador padrão" in stdout.getvalue()


def test_cli_open_defaults_to_cursos_gratis_html(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    service = RecordingSearchService()
    opened_uris: list[str] = []

    code = main(
        ["--no-interactive", "--open"],
        service=service,
        open_browser_fn=lambda uri: opened_uris.append(uri) or True,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert code == 0
    default_file = tmp_path / "cursos_gratis.html"
    assert default_file.exists()
    assert opened_uris == [default_file.resolve().as_uri()]


def test_cli_rejects_invalid_language_and_source() -> None:
    service = RecordingSearchService()
    stderr = io.StringIO()

    bad_lang = main(
        ["python", "--lang", "fr"],
        service=service,
        stdout=io.StringIO(),
        stderr=stderr,
    )
    assert bad_lang == 2
    assert "Idioma(s) inválido(s)" in stderr.getvalue()

    stderr_src = io.StringIO()
    bad_src = main(
        ["python", "--sources", "unknown_site"],
        service=service,
        stdout=io.StringIO(),
        stderr=stderr_src,
    )
    assert bad_src == 2
    assert "Fonte(s) inválida(s)" in stderr_src.getvalue()
