"""Command-line interface for searching free and 100%-off courses across platforms."""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
import sys
from typing import Literal, TextIO
import webbrowser

from udemy_finder.formatter import (
    format_html,
    format_json,
    format_markdown,
    format_terminal,
)
from udemy_finder.http_client import UrllibHttpFetcher
from udemy_finder.models import OfferFilter, SearchQuery
from udemy_finder.service import CourseSearchService
from udemy_finder.sources import DEFAULT_SOURCES
from udemy_finder.text_utils import normalize_text

OutputFormat = Literal["terminal", "markdown", "json", "html"]

_VALID_LANGS = {"pt", "en", "es", "all"}
_VALID_SOURCES = set(DEFAULT_SOURCES)
_DEFAULT_HTML_FILENAME = "cursos_gratis.html"


def build_parser() -> argparse.ArgumentParser:
    """Build and return the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="udemy-finder",
        description=(
            "Busca cursos grátis e cupons com 100% de desconto na Udemy e em outras "
            "plataformas (Coursera, edX, Microsoft Learn, Fundação Bradesco, freeCodeCamp)."
        ),
    )
    parser.add_argument(
        "topics",
        nargs="*",
        help="Assuntos para buscar (ex: python docker \"machine learning\").",
    )
    parser.add_argument(
        "-t",
        "--topics",
        dest="topics_flag",
        default="",
        help="Lista de assuntos separados por vírgula (ex: \"python, ia, aws\").",
    )
    parser.add_argument(
        "-p",
        "--platforms",
        default="",
        help=(
            "Plataformas desejadas separadas por vírgula "
            "(ex: \"udemy, coursera, microsoft learn, bradesco\"; padrão: todas)."
        ),
    )
    parser.add_argument(
        "-l",
        "--lang",
        default="pt,en",
        help="Idiomas desejados separados por vírgula: pt, en, es ou all (padrão: pt,en).",
    )
    parser.add_argument(
        "--type",
        dest="offer_filter",
        choices=("all", "coupon", "free"),
        default="all",
        help="Tipo de oferta: all, coupon ou free (padrão: all).",
    )
    parser.add_argument(
        "-s",
        "--sources",
        default=",".join(DEFAULT_SOURCES),
        help=f"Fontes separadas por vírgula (padrão: {','.join(DEFAULT_SOURCES)}).",
    )
    parser.add_argument(
        "-n",
        "--limit",
        type=int,
        default=25,
        help="Quantidade máxima de cursos exibidos (padrão: 25).",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=2,
        help="Quantidade de páginas consultadas no Real Discount (padrão: 2).",
    )
    parser.add_argument(
        "--no-resolve-links",
        action="store_true",
        help="Não abrir links de agregadores RSS para extrair a URL direta da Udemy.",
    )
    parser.add_argument(
        "--allow-aggregator-links",
        action="store_true",
        help="Permite exibir links dos agregadores caso não seja possível extrair o link direto.",
    )
    parser.add_argument(
        "-f",
        "--format",
        dest="output_format",
        choices=("terminal", "markdown", "json", "html"),
        default=None,
        help="Formato de saída: terminal, markdown, json ou html (padrão: terminal).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Caminho de arquivo para salvar a saída (infere .html, .json ou .md automaticamente).",
    )
    parser.add_argument(
        "--open",
        dest="open_browser",
        action="store_true",
        help="Gera o relatório HTML (padrão: cursos_gratis.html) e abre no navegador padrão.",
    )
    parser.add_argument(
        "--no-interactive",
        action="store_true",
        help="Não perguntar assuntos interativamente quando nenhum assunto for informado.",
    )
    return parser


def _parse_topics(positional: Sequence[str], flag_value: str) -> tuple[str, ...]:
    raw_items: list[str] = []
    for entry in [*positional, flag_value]:
        for piece in entry.split(","):
            cleaned = piece.strip()
            if cleaned:
                raw_items.append(cleaned)

    unique: list[str] = []
    seen: set[str] = set()
    for topic in raw_items:
        key = normalize_text(topic)
        if key not in seen:
            seen.add(key)
            unique.append(topic)
    return tuple(unique)


def _parse_platforms(raw_platforms: str) -> tuple[str, ...]:
    unique: list[str] = []
    seen: set[str] = set()
    for part in raw_platforms.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        key = normalize_text(cleaned)
        if key not in seen:
            seen.add(key)
            unique.append(cleaned)
    return tuple(unique)


def _parse_languages(raw_lang: str) -> tuple[str, ...]:
    tokens = [part.strip().casefold() for part in raw_lang.split(",") if part.strip()]
    if not tokens:
        raise ValueError("Informe ao menos um idioma válido: pt, en, es ou all.")
    invalid = [tok for tok in tokens if tok not in _VALID_LANGS]
    if invalid:
        raise ValueError(
            f"Idioma(s) inválido(s): {', '.join(invalid)}. Opções: pt, en, es, all."
        )
    if "all" in tokens:
        return ()
    deduped: list[str] = []
    for tok in tokens:
        if tok not in deduped:
            deduped.append(tok)
    return tuple(deduped)


def _parse_sources(raw_sources: str) -> tuple[str, ...]:
    tokens = [part.strip().casefold() for part in raw_sources.split(",") if part.strip()]
    if not tokens:
        raise ValueError(
            f"Informe ao menos uma fonte válida: {', '.join(DEFAULT_SOURCES)}."
        )
    invalid = [tok for tok in tokens if tok not in _VALID_SOURCES]
    if invalid:
        raise ValueError(
            f"Fonte(s) inválida(s): {', '.join(invalid)}. Opções: {', '.join(DEFAULT_SOURCES)}."
        )
    deduped: list[str] = []
    for tok in tokens:
        if tok not in deduped:
            deduped.append(tok)
    return tuple(deduped)


def _resolve_output_format(
    explicit_format: str | None,
    output_path: str | None,
    *,
    open_in_browser: bool = False,
) -> OutputFormat:
    if explicit_format == "markdown":
        return "markdown"
    if explicit_format == "json":
        return "json"
    if explicit_format == "html":
        return "html"
    if explicit_format == "terminal":
        return "terminal"
    if output_path:
        suffix = Path(output_path).suffix.casefold()
        if suffix in {".html", ".htm"}:
            return "html"
        if suffix == ".json":
            return "json"
        if suffix in {".md", ".markdown"}:
            return "markdown"
    if open_in_browser:
        return "html"
    return "terminal"


def _configure_utf8_stream(stream: TextIO) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(
    argv: Sequence[str] | None = None,
    *,
    service: CourseSearchService | None = None,
    input_fn: Callable[[str], str] | None = None,
    open_browser_fn: Callable[[str], bool] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute the free-course finder CLI and return a POSIX exit code."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    _configure_utf8_stream(out)

    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.limit < 1:
        print("Erro: --limit deve ser maior ou igual a 1.", file=err)
        return 2
    if args.pages < 1:
        print("Erro: --pages deve ser maior ou igual a 1.", file=err)
        return 2

    try:
        languages = _parse_languages(args.lang)
        sources = _parse_sources(args.sources)
    except ValueError as exc:
        print(f"Erro: {exc}", file=err)
        return 2

    platforms = _parse_platforms(args.platforms)
    topics = _parse_topics(args.topics, args.topics_flag)
    should_prompt = (
        not topics
        and not args.no_interactive
        and (input_fn is not None or sys.stdin.isatty())
    )
    if should_prompt:
        prompt_reader = input_fn or input
        try:
            raw_answer = prompt_reader(
                "Digite os assuntos separados por vírgula (ex: python, docker, excel) "
                "ou Enter para buscar os mais recentes: "
            )
        except EOFError:
            raw_answer = ""
        topics = _parse_topics([], raw_answer)

    offer_filter: OfferFilter = args.offer_filter
    query = SearchQuery(
        topics=topics,
        languages=languages,
        offer_filter=offer_filter,
        sources=sources,
        limit=args.limit,
        pages=args.pages,
        resolve_links=not args.no_resolve_links,
        only_udemy_links=not args.allow_aggregator_links,
        platforms=platforms,
    )

    search_service = service or CourseSearchService(UrllibHttpFetcher())
    result = search_service.search(query)

    output_path: str | None = args.output
    if args.open_browser and not output_path:
        output_path = _DEFAULT_HTML_FILENAME

    output_format = _resolve_output_format(
        args.output_format,
        output_path,
        open_in_browser=args.open_browser,
    )
    if output_format == "html":
        rendered = format_html(result)
    elif output_format == "json":
        rendered = format_json(result)
    elif output_format == "markdown":
        rendered = format_markdown(result)
    else:
        rendered = format_terminal(result)

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(rendered, encoding="utf-8")
        print(
            f"Resultado salvo em {output_file} ({len(result.offers)} curso(s)).",
            file=out,
        )
        if args.open_browser:
            browser_opener = open_browser_fn or webbrowser.open
            target_uri = output_file.resolve().as_uri()
            if browser_opener(target_uri):
                print(f"Abrindo no navegador padrão: {target_uri}", file=out)
            else:
                print(
                    f"Aviso: não foi possível abrir o navegador automaticamente para {target_uri}.",
                    file=err,
                )
        return 0

    print(rendered, end="", file=out)
    return 0
