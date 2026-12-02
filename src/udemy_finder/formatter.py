"""Output formatters for terminal, Markdown, JSON, and HTML reports."""

from dataclasses import asdict
import json

from udemy_finder.html_formatter import format_html
from udemy_finder.models import CourseOffer, SearchResult
from udemy_finder.text_utils import sanitize_terminal_text

__all__ = [
    "format_html",
    "format_json",
    "format_markdown",
    "format_terminal",
]

_LANGUAGE_LABELS: dict[str, str] = {
    "pt": "Português",
    "en": "Inglês",
    "es": "Espanhol",
    "other": "Outro",
    "unknown": "Não informado",
}


def _badge(offer: CourseOffer) -> str:
    return "[CUPOM 100%]" if offer.offer_kind == "coupon" else "[GRÁTIS]"


def _format_meta(offer: CourseOffer) -> str:
    parts: list[str] = [_LANGUAGE_LABELS.get(offer.language, offer.language)]
    if offer.rating is not None and offer.rating > 0:
        parts.append(f"Nota {offer.rating:.1f}")
    if offer.lectures is not None and offer.lectures > 0:
        parts.append(f"{offer.lectures} aulas")
    if offer.original_price is not None and offer.original_price > 0:
        parts.append(f"De ${offer.original_price:.2f} por $0.00")
    elif offer.offer_kind == "free":
        parts.append("Custo zero (sem cupom)")
    if offer.published_at is not None:
        parts.append(offer.published_at.strftime("%d/%m/%Y %H:%M UTC"))
    return " | ".join(parts)


def _offer_breakdown(result: SearchResult) -> tuple[int, int]:
    coupons = sum(1 for offer in result.offers if offer.offer_kind == "coupon")
    frees = sum(1 for offer in result.offers if offer.offer_kind == "free")
    return coupons, frees


def format_terminal(result: SearchResult) -> str:
    """Format search results for human-readable terminal display."""
    topics_label = ", ".join(result.query.topics) if result.query.topics else "todos (mais recentes)"
    langs_label = ", ".join(result.query.languages) if result.query.languages else "todos"
    platforms_label = (
        ", ".join(result.query.platforms) if result.query.platforms else "todas"
    )
    coupon_count, free_count = _offer_breakdown(result)

    lines: list[str] = [
        (
            f"Assuntos: {topics_label} | Plataformas: {platforms_label} | "
            f"Idiomas: {langs_label} | Tipo: {result.query.offer_filter}"
        ),
        (
            f"Encontrados: {len(result.offers)} curso(s) "
            f"({coupon_count} cupom 100%, {free_count} grátis/custo zero — "
            f"de {result.total_candidates} candidatos)"
        ),
        "",
    ]

    if not result.offers:
        lines.append("Nenhum curso encontrado com os filtros informados.")
    else:
        for index, offer in enumerate(result.offers, start=1):
            safe_title = sanitize_terminal_text(offer.title)
            safe_platform = sanitize_terminal_text(offer.platform)
            lines.append(f"{index}. {_badge(offer)} [{safe_platform}] {safe_title}")
            lines.append(f"   {_format_meta(offer)}")
            if offer.coupon_code:
                lines.append(f"   Cupom: {sanitize_terminal_text(offer.coupon_code)}")
            if offer.matched_topics:
                safe_topics = ", ".join(sanitize_terminal_text(t) for t in offer.matched_topics)
                lines.append(f"   Assuntos: {safe_topics}")
            safe_sources = ", ".join(sanitize_terminal_text(s) for s in offer.sources)
            lines.append(f"   Plataforma: {safe_platform} | Fontes: {safe_sources}")
            lines.append(f"   Link: {offer.best_url}")
            lines.append("")

    if result.errors:
        lines.append("Avisos de fontes:")
        for err in result.errors:
            lines.append(
                f"- {sanitize_terminal_text(err.source)}: {sanitize_terminal_text(err.message)}"
            )

    return "\n".join(lines).rstrip() + "\n"


def format_markdown(result: SearchResult) -> str:
    """Format search results as a Markdown document."""
    topics_label = ", ".join(result.query.topics) if result.query.topics else "Mais recentes"
    langs_label = ", ".join(result.query.languages) if result.query.languages else "Todos"
    platforms_label = (
        ", ".join(result.query.platforms) if result.query.platforms else "Todas"
    )
    coupon_count, free_count = _offer_breakdown(result)

    lines: list[str] = [
        "# Cursos Grátis / Cupom 100%",
        "",
        f"- **Assuntos:** {topics_label}",
        f"- **Plataformas:** {platforms_label}",
        f"- **Idiomas:** {langs_label}",
        f"- **Tipo:** {result.query.offer_filter}",
        (
            f"- **Total encontrado:** {len(result.offers)} "
            f"({coupon_count} cupom 100%, {free_count} grátis/custo zero)"
        ),
        "",
    ]

    if not result.offers:
        lines.append("_Nenhum curso encontrado com os filtros informados._")
    else:
        for index, offer in enumerate(result.offers, start=1):
            safe_title = sanitize_terminal_text(offer.title)
            safe_platform = sanitize_terminal_text(offer.platform)
            lines.append(
                f"## {index}. {_badge(offer)} [{safe_platform}] [{safe_title}]({offer.best_url})"
            )
            lines.append(f"- **Plataforma:** {safe_platform}")
            lines.append(f"- **Detalhes:** {_format_meta(offer)}")
            if offer.coupon_code:
                lines.append(f"- **Cupom:** `{sanitize_terminal_text(offer.coupon_code)}`")
            if offer.matched_topics:
                safe_topics = ", ".join(sanitize_terminal_text(t) for t in offer.matched_topics)
                lines.append(f"- **Assuntos:** {safe_topics}")
            safe_sources = ", ".join(sanitize_terminal_text(s) for s in offer.sources)
            lines.append(f"- **Fontes:** {safe_sources}")
            lines.append("")

    if result.errors:
        lines.append("## Avisos de fontes")
        lines.append("")
        for err in result.errors:
            lines.append(
                f"- **{sanitize_terminal_text(err.source)}:** {sanitize_terminal_text(err.message)}"
            )

    return "\n".join(lines).rstrip() + "\n"


def format_json(result: SearchResult) -> str:
    """Serialize search results to formatted UTF-8 JSON with ISO timestamps."""
    offers_payload: list[dict[str, object]] = []
    for offer in result.offers:
        item = asdict(offer)
        item["direct_url"] = offer.direct_url
        item["best_url"] = offer.best_url
        item["published_at"] = (
            offer.published_at.isoformat() if offer.published_at is not None else None
        )
        offers_payload.append(item)

    payload: dict[str, object] = {
        "query": asdict(result.query),
        "total_candidates": result.total_candidates,
        "count": len(result.offers),
        "offers": offers_payload,
        "errors": [asdict(err) for err in result.errors],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
