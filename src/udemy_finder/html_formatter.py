"""Self-contained interactive HTML report formatter for multi-platform free courses."""

from collections import Counter
from datetime import datetime, timezone
import html
from urllib.parse import urlparse

from udemy_finder.models import CourseOffer, SearchResult
from udemy_finder.text_utils import normalize_text, sanitize_terminal_text

_LANGUAGE_LABELS: dict[str, str] = {
    "pt": "Português",
    "en": "Inglês",
    "es": "Espanhol",
    "other": "Outro",
    "unknown": "Não informado",
}

_PLATFORM_STYLES: dict[str, tuple[str, str]] = {
    "udemy": ("#6d28d9", "#f3e8ff"),
    "microsoft learn": ("#0369a1", "#e0f2fe"),
    "coursera": ("#1d4ed8", "#dbeafe"),
    "edx": ("#b91c1c", "#fee2e2"),
    "fundacao bradesco": ("#be123c", "#ffe4e6"),
    "freecodecamp": ("#0f766e", "#ccfbf1"),
    "udacity": ("#0e7490", "#cffafe"),
    "futurelearn": ("#c026d3", "#fae8ff"),
    "kaggle": ("#0284c7", "#e0f2fe"),
    "scrimba": ("#4338ca", "#e0e7ff"),
}

_FALLBACK_PALETTE: tuple[tuple[str, str], ...] = (
    ("#334155", "#f1f5f9"),
    ("#0f766e", "#f0fdfa"),
    ("#9a3412", "#ffedd5"),
    ("#3f6212", "#ecfccb"),
    ("#6b21a8", "#faf5ff"),
)


def _esc(value: str) -> str:
    return html.escape(sanitize_terminal_text(value), quote=True)


def _safe_https_href(url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.casefold() != "https" or not parsed.netloc:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return cleaned


def _platform_colors(platform: str) -> tuple[str, str]:
    norm = normalize_text(platform).strip()
    if norm in _PLATFORM_STYLES:
        return _PLATFORM_STYLES[norm]
    idx = sum(ord(ch) for ch in norm) % len(_FALLBACK_PALETTE)
    return _FALLBACK_PALETTE[idx]


def _format_meta_pills(offer: CourseOffer) -> list[str]:
    pills: list[str] = [_LANGUAGE_LABELS.get(offer.language, offer.language)]
    if offer.rating is not None and offer.rating > 0:
        pills.append(f"★ {offer.rating:.1f}")
    if offer.lectures is not None and offer.lectures > 0:
        pills.append(f"{offer.lectures} aulas")
    if offer.original_price is not None and offer.original_price > 0:
        pills.append(f"De ${offer.original_price:.2f} por $0.00")
    else:
        pills.append("100% Gratuito")
    if offer.published_at is not None:
        pills.append(offer.published_at.strftime("%d/%m/%Y"))
    return pills


def _render_card(offer: CourseOffer) -> str:
    platform_fg, platform_bg = _platform_colors(offer.platform)
    safe_platform = _esc(offer.platform)
    safe_title = _esc(offer.title)
    safe_lang = _esc(_LANGUAGE_LABELS.get(offer.language, offer.language))
    offer_badge = "CUPOM 100%" if offer.offer_kind == "coupon" else "GRÁTIS"
    offer_cls = "badge-coupon" if offer.offer_kind == "coupon" else "badge-free"

    safe_href = _safe_https_href(offer.best_url)
    escaped_href = html.escape(safe_href, quote=True) if safe_href else ""

    if escaped_href:
        title_html = (
            f'<a class="card-title-link" href="{escaped_href}" '
            f'target="_blank" rel="noopener noreferrer">{safe_title}</a>'
        )
        action_html = (
            f'<a class="btn-visit" href="{escaped_href}" '
            f'target="_blank" rel="noopener noreferrer">Acessar curso &#8599;</a>'
        )
    else:
        title_html = f'<span class="card-title-text">{safe_title}</span>'
        action_html = '<span class="btn-visit disabled" aria-disabled="true">Link indisponível</span>'

    meta_items = "".join(f'<span class="meta-pill">{_esc(item)}</span>' for item in _format_meta_pills(offer))

    tags: list[str] = []
    if offer.category:
        tags.append(f'<span class="tag tag-category">{_esc(offer.category)}</span>')
    for topic in offer.matched_topics:
        tags.append(f'<span class="tag tag-topic">#{_esc(topic)}</span>')
    tags_html = f'<div class="card-tags">{"".join(tags)}</div>' if tags else ""

    desc_html = (
        f'<p class="card-desc">{_esc(offer.description)}</p>'
        if offer.description
        else ""
    )

    coupon_html = ""
    if offer.coupon_code:
        safe_coupon = _esc(offer.coupon_code)
        coupon_html = (
            f'<button type="button" class="btn-coupon" data-coupon="{safe_coupon}" '
            f'title="Copiar cupom">Cupom: <code>{safe_coupon}</code> &#128203;</button>'
        )

    sources_label = _esc(", ".join(offer.sources))
    search_blob = _esc(
        " ".join(
            part
            for part in (
                offer.title,
                offer.platform,
                offer.category or "",
                offer.description,
                " ".join(offer.matched_topics),
            )
            if part
        ).casefold()
    )

    return (
        f'<article class="course-card" '
        f'data-platform="{_esc(offer.platform)}" '
        f'data-offer="{_esc(offer.offer_kind)}" '
        f'data-lang="{_esc(offer.language)}" '
        f'data-search="{search_blob}">\n'
        f'  <div class="card-top">\n'
        f'    <span class="badge-platform" style="--plat-fg:{platform_fg};--plat-bg:{platform_bg}">{safe_platform}</span>\n'
        f'    <span class="badge-offer {offer_cls}">{offer_badge}</span>\n'
        f'  </div>\n'
        f'  <h2 class="card-title">{title_html}</h2>\n'
        f'  <div class="card-meta">{meta_items}</div>\n'
        f'  {tags_html}\n'
        f'  {desc_html}\n'
        f'  <div class="card-footer">\n'
        f'    <div class="card-actions">{action_html}{coupon_html}</div>\n'
        f'    <span class="card-source" title="Fonte agregadora">Via: {sources_label} &middot; {safe_lang}</span>\n'
        f'  </div>\n'
        f'</article>'
    )


def format_html(result: SearchResult) -> str:
    """Render search results as a self-contained, XSS-safe interactive HTML5 report."""
    topics_label = ", ".join(result.query.topics) if result.query.topics else "Mais recentes (sem filtro)"
    langs_label = ", ".join(result.query.languages) if result.query.languages else "Todos"
    platforms_label = (
        ", ".join(result.query.platforms) if result.query.platforms else "Todas as plataformas"
    )
    generated_at = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    total_count = len(result.offers)
    coupon_count = sum(1 for offer in result.offers if offer.offer_kind == "coupon")
    free_count = sum(1 for offer in result.offers if offer.offer_kind == "free")
    platform_counts = Counter(offer.platform for offer in result.offers)
    lang_counts = Counter(offer.language for offer in result.offers)

    platform_pills: list[str] = [
        f'<button type="button" class="filter-pill active" data-platform-filter="all">Todas ({total_count})</button>'
    ]
    for platform_name, count in sorted(platform_counts.items(), key=lambda item: (-item[1], item[0].casefold())):
        safe_name = _esc(platform_name)
        platform_pills.append(
            f'<button type="button" class="filter-pill" data-platform-filter="{safe_name}">'
            f'{safe_name} ({count})</button>'
        )

    lang_options: list[str] = ['<option value="all">Todos os idiomas</option>']
    for lang_code, count in sorted(lang_counts.items(), key=lambda item: (-item[1], item[0])):
        label = _LANGUAGE_LABELS.get(lang_code, lang_code)
        lang_options.append(
            f'<option value="{_esc(lang_code)}">{_esc(label)} ({count})</option>'
        )

    cards_html = "\n".join(_render_card(offer) for offer in result.offers)
    if not cards_html:
        cards_html = (
            '<div class="empty-state" id="initial-empty">'
            '<h3>Nenhum curso encontrado</h3>'
            '<p>Tente ampliar os idiomas, remover filtros de plataforma ou usar outros assuntos.</p>'
            '</div>'
        )

    errors_html = ""
    if result.errors:
        error_items = "".join(
            f'<li><strong>{_esc(err.source)}:</strong> {_esc(err.message)}</li>'
            for err in result.errors
        )
        errors_html = (
            '<details class="warnings-box">\n'
            f'  <summary>Avisos de fontes ({len(result.errors)})</summary>\n'
            f'  <ul>{error_items}</ul>\n'
            '</details>'
        )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Cursos Grátis &amp; Cupons 100% — Multi-Plataformas</title>
  <style>
    :root {{
      --bg: #f4f6fb;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --text: #0f172a;
      --muted: #475569;
      --border: #e2e8f0;
      --accent: #2563eb;
      --accent-hover: #1d4ed8;
      --coupon-fg: #9a3412;
      --coupon-bg: #ffedd5;
      --free-fg: #065f46;
      --free-bg: #d1fae5;
      --shadow: 0 6px 24px rgba(15, 23, 42, 0.06);
      --radius: 14px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .container {{
      max-width: 1280px;
      margin: 0 auto;
      padding: 28px 20px 48px;
    }}
    .hero {{
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 60%, #0369a1 100%);
      color: #f8fafc;
      border-radius: var(--radius);
      padding: 28px 28px 24px;
      box-shadow: var(--shadow);
      margin-bottom: 22px;
    }}
    .hero h1 {{
      margin: 0 0 8px;
      font-size: clamp(1.45rem, 2.5vw, 2rem);
      font-weight: 750;
      letter-spacing: -0.02em;
    }}
    .hero-subtitle {{
      margin: 0 0 16px;
      color: #cbd5e1;
      font-size: 0.96rem;
    }}
    .query-chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      font-size: 0.84rem;
    }}
    .query-chip {{
      background: rgba(255, 255, 255, 0.14);
      border: 1px solid rgba(255, 255, 255, 0.22);
      padding: 4px 10px;
      border-radius: 999px;
      color: #f8fafc;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 14px;
      margin-bottom: 20px;
    }}
    .kpi-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px 18px;
      box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
    }}
    .kpi-label {{
      display: block;
      font-size: 0.8rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
    }}
    .kpi-value {{
      display: block;
      font-size: 1.75rem;
      font-weight: 800;
      margin-top: 4px;
      color: var(--text);
    }}
    .filters-panel {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 16px 18px;
      margin-bottom: 20px;
      box-shadow: 0 2px 12px rgba(15, 23, 42, 0.04);
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .filters-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}
    .search-input {{
      flex: 1 1 260px;
      padding: 10px 14px;
      border: 1px solid var(--border);
      border-radius: 10px;
      font-size: 0.95rem;
      background: var(--surface-alt);
      color: var(--text);
    }}
    .search-input:focus {{
      outline: 2px solid var(--accent);
      outline-offset: 1px;
      background: #fff;
    }}
    .lang-select {{
      padding: 10px 12px;
      border: 1px solid var(--border);
      border-radius: 10px;
      font-size: 0.9rem;
      background: var(--surface-alt);
      color: var(--text);
    }}
    .toggle-group {{
      display: inline-flex;
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
      background: var(--surface-alt);
    }}
    .toggle-btn {{
      border: 0;
      background: transparent;
      padding: 9px 13px;
      font-size: 0.86rem;
      font-weight: 600;
      color: var(--muted);
      cursor: pointer;
    }}
    .toggle-btn.active {{
      background: var(--accent);
      color: #fff;
    }}
    .platform-pills {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}
    .filter-pill {{
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--muted);
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 0.84rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .filter-pill:hover {{
      border-color: var(--accent);
      color: var(--accent);
    }}
    .filter-pill.active {{
      background: #0f172a;
      border-color: #0f172a;
      color: #fff;
    }}
    .results-status {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
      font-size: 0.9rem;
      color: var(--muted);
      font-weight: 500;
    }}
    .cards-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
      gap: 16px;
    }}
    .course-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
      transition: transform 0.14s ease, box-shadow 0.14s ease;
    }}
    .course-card:hover {{
      transform: translateY(-2px);
      box-shadow: var(--shadow);
    }}
    .course-card[hidden] {{ display: none; }}
    .card-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }}
    .badge-platform {{
      font-size: 0.78rem;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
      color: var(--plat-fg);
      background: var(--plat-bg);
    }}
    .badge-offer {{
      font-size: 0.74rem;
      font-weight: 750;
      padding: 4px 9px;
      border-radius: 6px;
      letter-spacing: 0.03em;
    }}
    .badge-coupon {{ color: var(--coupon-fg); background: var(--coupon-bg); }}
    .badge-free {{ color: var(--free-fg); background: var(--free-bg); }}
    .card-title {{
      margin: 0;
      font-size: 1.05rem;
      line-height: 1.35;
      font-weight: 700;
    }}
    .card-title-link {{
      color: var(--text);
      text-decoration: none;
    }}
    .card-title-link:hover {{
      color: var(--accent);
      text-decoration: underline;
    }}
    .card-meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .meta-pill {{
      font-size: 0.78rem;
      color: var(--muted);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      padding: 2px 8px;
      border-radius: 6px;
    }}
    .card-tags {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .tag {{
      font-size: 0.76rem;
      padding: 2px 8px;
      border-radius: 6px;
      font-weight: 600;
    }}
    .tag-category {{ background: #eef2ff; color: #3730a3; }}
    .tag-topic {{ background: #ecfeff; color: #155e75; }}
    .card-desc {{
      margin: 0;
      font-size: 0.88rem;
      color: var(--muted);
      display: -webkit-box;
      -webkit-line-clamp: 3;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .card-footer {{
      margin-top: auto;
      padding-top: 10px;
      border-top: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .card-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}
    .btn-visit {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 8px 13px;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      font-size: 0.86rem;
      font-weight: 650;
      text-decoration: none;
    }}
    .btn-visit:hover {{ background: var(--accent-hover); }}
    .btn-visit.disabled {{
      background: #cbd5e1;
      color: #475569;
      cursor: not-allowed;
    }}
    .btn-coupon {{
      border: 1px dashed #ea580c;
      background: #fff7ed;
      color: #9a3412;
      padding: 7px 10px;
      border-radius: 8px;
      font-size: 0.82rem;
      font-weight: 650;
      cursor: pointer;
    }}
    .btn-coupon:hover {{ background: #ffedd5; }}
    .card-source {{
      font-size: 0.76rem;
      color: #64748b;
    }}
    .empty-state {{
      grid-column: 1 / -1;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: var(--radius);
      padding: 36px 20px;
      text-align: center;
      color: var(--muted);
    }}
    .warnings-box {{
      margin-top: 24px;
      background: #fffbeb;
      border: 1px solid #fde68a;
      border-radius: 12px;
      padding: 12px 16px;
      color: #92400e;
      font-size: 0.88rem;
    }}
    .warnings-box summary {{
      cursor: pointer;
      font-weight: 700;
    }}
  </style>
</head>
<body>
  <main class="container">
    <header class="hero">
      <h1>Cursos Grátis &amp; Cupons 100% OFF</h1>
      <p class="hero-subtitle">Catálogo multi-plataforma consolidado com links diretos verificados.</p>
      <div class="query-chips">
        <span class="query-chip"><strong>Assuntos:</strong> {_esc(topics_label)}</span>
        <span class="query-chip"><strong>Plataformas:</strong> {_esc(platforms_label)}</span>
        <span class="query-chip"><strong>Idiomas:</strong> {_esc(langs_label)}</span>
        <span class="query-chip"><strong>Tipo:</strong> {_esc(result.query.offer_filter)}</span>
        <span class="query-chip"><strong>Gerado em:</strong> {_esc(generated_at)}</span>
      </div>
    </header>

    <section class="kpi-grid" aria-label="Resumo">
      <div class="kpi-card">
        <span class="kpi-label">Cursos exibidos</span>
        <span class="kpi-value">{total_count}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Cupons 100% OFF</span>
        <span class="kpi-value">{coupon_count}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Grátis Permanentes</span>
        <span class="kpi-value">{free_count}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Plataformas</span>
        <span class="kpi-value">{len(platform_counts)}</span>
      </div>
    </section>

    <section class="filters-panel" aria-label="Filtros interativos">
      <div class="filters-row">
        <input id="search-input" class="search-input" type="search" placeholder="Filtrar por título, assunto, plataforma ou descrição..." aria-label="Buscar cursos">
        <div class="toggle-group" role="group" aria-label="Tipo de oferta">
          <button type="button" class="toggle-btn active" data-offer-filter="all">Todos</button>
          <button type="button" class="toggle-btn" data-offer-filter="coupon">Cupom 100%</button>
          <button type="button" class="toggle-btn" data-offer-filter="free">Grátis</button>
        </div>
        <select id="lang-select" class="lang-select" aria-label="Filtrar por idioma">
          {"".join(lang_options)}
        </select>
      </div>
      <div class="platform-pills" role="group" aria-label="Filtrar por plataforma">
        {"".join(platform_pills)}
      </div>
    </section>

    <div class="results-status">
      <span id="visible-count">Mostrando {total_count} de {total_count} cursos (de {result.total_candidates} candidatos)</span>
    </div>

    <section id="cards-grid" class="cards-grid">
      {cards_html}
      <div class="empty-state" id="filter-empty" hidden>
        <h3>Nenhum curso corresponde aos filtros selecionados</h3>
        <p>Limpe a busca ou selecione outra plataforma/idioma acima.</p>
      </div>
    </section>

    {errors_html}
  </main>

  <script>
    (function () {{
      var searchInput = document.getElementById("search-input");
      var langSelect = document.getElementById("lang-select");
      var visibleCount = document.getElementById("visible-count");
      var filterEmpty = document.getElementById("filter-empty");
      var cards = Array.prototype.slice.call(document.querySelectorAll(".course-card"));
      var platformBtns = Array.prototype.slice.call(document.querySelectorAll("[data-platform-filter]"));
      var offerBtns = Array.prototype.slice.call(document.querySelectorAll("[data-offer-filter]"));
      var activePlatform = "all";
      var activeOffer = "all";
      var totalCards = cards.length;

      function applyFilters() {{
        var term = (searchInput.value || "").trim().toLowerCase();
        var lang = langSelect.value || "all";
        var shown = 0;

        cards.forEach(function (card) {{
          var matchPlatform = activePlatform === "all" || card.dataset.platform === activePlatform;
          var matchOffer = activeOffer === "all" || card.dataset.offer === activeOffer;
          var matchLang = lang === "all" || card.dataset.lang === lang;
          var matchText = !term || (card.dataset.search || "").indexOf(term) !== -1;
          var visible = matchPlatform && matchOffer && matchLang && matchText;
          card.hidden = !visible;
          if (visible) shown += 1;
        }});

        if (visibleCount) {{
          visibleCount.textContent = "Mostrando " + shown + " de " + totalCards + " cursos (de {result.total_candidates} candidatos)";
        }}
        if (filterEmpty) {{
          filterEmpty.hidden = !(totalCards > 0 && shown === 0);
        }}
      }}

      platformBtns.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          activePlatform = btn.dataset.platformFilter || "all";
          platformBtns.forEach(function (b) {{ b.classList.toggle("active", b === btn); }});
          applyFilters();
        }});
      }});

      offerBtns.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          activeOffer = btn.dataset.offerFilter || "all";
          offerBtns.forEach(function (b) {{ b.classList.toggle("active", b === btn); }});
          applyFilters();
        }});
      }});

      if (searchInput) searchInput.addEventListener("input", applyFilters);
      if (langSelect) langSelect.addEventListener("change", applyFilters);

      document.querySelectorAll(".btn-coupon").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var code = btn.dataset.coupon || "";
          if (!code) return;
          var originalText = btn.textContent;
          if (navigator.clipboard && navigator.clipboard.writeText) {{
            navigator.clipboard.writeText(code).then(function () {{
              btn.textContent = "Copiado: " + code;
              setTimeout(function () {{ btn.textContent = originalText; }}, 1600);
            }});
          }}
        }});
      }});
    }})();
  </script>
</body>
</html>
"""
