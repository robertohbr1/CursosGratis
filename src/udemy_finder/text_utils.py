"""Text normalization, HTML/XML sanitization, URL parsing, and language helpers."""

from collections.abc import Sequence
import html
import ipaddress
import re
import unicodedata
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlunparse

from udemy_finder.models import LanguageCode

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CDATA_RE = re.compile(r"<!\[CDATA\[.*?\]\]>", re.DOTALL)
_XML_UNSAFE_DECL_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_BARE_AMP_RE = re.compile(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)")
_UDEMY_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_UDEMY_SLUG_RE = re.compile(r"udemy\.com/course/([^/?#]+)", re.IGNORECASE)
_VALID_UDEMY_HOSTS = frozenset({"udemy.com", "www.udemy.com"})
_VALID_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
_VALID_COUPON_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0400-\u04FF\u0600-\u06FF\u0590-\u05FF\u0900-\u097F\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF\u0370-\u03FF]"
)

_PT_EXPLICIT_RE = re.compile(
    r"(\[pt(?:-br)?\]|\(portugu[eê]s\)|em portugu[eê]s)",
    re.IGNORECASE,
)
_ES_EXPLICIT_RE = re.compile(
    r"(\[es\]|\(espa[nñ]ol\)|en espa[nñ]ol)",
    re.IGNORECASE,
)

_PT_MARKERS: tuple[tuple[str, int], ...] = (
    ("cao", 2),
    ("coes", 2),
    ("voce", 3),
    ("aprenda", 3),
    ("pratico", 2),
    ("desenvolvimento", 3),
    ("completo", 2),
    ("basico", 2),
    ("avancado", 2),
    ("crie", 2),
    ("guia", 1),
    ("com", 2),
    ("para", 2),
    ("em", 1),
    ("do", 2),
    ("da", 2),
    ("dos", 2),
    ("das", 2),
    ("no", 1),
    ("na", 1),
    ("seu", 2),
    ("sua", 2),
    ("como", 1),
    ("zero", 1),
    ("projeto", 2),
    ("projetos", 2),
)

_ES_MARKERS: tuple[tuple[str, int], ...] = (
    ("aprende", 3),
    ("crea", 3),
    ("diseno", 3),
    ("practico", 2),
    ("cero", 3),
    ("desde", 3),
    ("guia", 1),
    ("con", 2),
    ("tu", 2),
    ("del", 2),
    ("los", 2),
    ("las", 2),
    ("y", 2),
    ("para", 1),
    ("como", 1),
    ("sistema", 2),
    ("proyecto", 2),
    ("proyectos", 2),
    ("curso", 1),
    ("gratis", 1),
)

_EN_MARKERS: tuple[tuple[str, int], ...] = (
    ("with", 2),
    ("the", 2),
    ("and", 2),
    ("for", 2),
    ("from", 2),
    ("your", 2),
    ("learn", 3),
    ("build", 3),
    ("complete", 2),
    ("guide", 2),
    ("master", 2),
    ("course", 2),
    ("bootcamp", 2),
    ("practice", 2),
    ("tests", 2),
    ("using", 2),
    ("how", 2),
    ("beginners", 3),
    ("scratch", 2),
    ("masterclass", 2),
)

_WORD_TOKEN_RE = re.compile(r"[a-z0-9]+")


def sanitize_terminal_text(text: str) -> str:
    """Strip ANSI escape sequences and control characters from untrusted text."""
    if not text:
        return ""
    without_csi = _ANSI_CSI_RE.sub("", text)
    without_osc = _ANSI_OSC_RE.sub("", without_csi)
    without_ctrl = _CONTROL_CHARS_RE.sub(" ", without_osc)
    return _WHITESPACE_RE.sub(" ", without_ctrl).strip()


def strip_html(raw: str) -> str:
    """Remove HTML tags, unescape HTML entities, and sanitize control characters."""
    if not raw:
        return ""
    without_tags = _HTML_TAG_RE.sub(" ", raw)
    unescaped = html.unescape(without_tags)
    return sanitize_terminal_text(unescaped)


def sanitize_rss_xml(xml_text: str) -> str:
    """Reject DOCTYPE/ENTITY declarations outside CDATA and escape bare ampersands."""
    if not xml_text:
        return ""
    xml_without_cdata = _CDATA_RE.sub("", xml_text)
    if _XML_UNSAFE_DECL_RE.search(xml_without_cdata):
        raise ValueError("XML rejeitado por conter declaração DOCTYPE/ENTITY não permitida.")
    return _BARE_AMP_RE.sub("&amp;", xml_text)


def normalize_text(text: str) -> str:
    """Strip diacritics using NFKD decomposition and convert to casefolded text."""
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_marks.casefold()


def extract_udemy_url_and_coupon(url: str) -> tuple[str | None, str | None]:
    """Validate and canonicalize a strict HTTPS Udemy course URL and optional coupon."""
    cleaned = html.unescape(url.strip()).rstrip(").,;\"'")
    if not cleaned:
        return None, None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None, None

    if parsed.scheme.casefold() != "https":
        return None, None
    if parsed.username is not None or parsed.password is not None or parsed.port is not None:
        return None, None

    hostname = (parsed.hostname or "").casefold()
    if hostname not in _VALID_UDEMY_HOSTS:
        return None, None

    path = parsed.path
    if not path.casefold().startswith("/course/"):
        return None, None

    raw_slug = path[len("/course/") :].strip("/")
    slug = raw_slug.split("/", 1)[0] if raw_slug else ""
    if not _VALID_SLUG_RE.match(slug):
        return None, None

    query = parse_qs(parsed.query)
    raw_codes = query.get("couponCode") or query.get("couponcode") or []
    coupon = next(
        (
            code.strip()
            for code in raw_codes
            if code.strip() and _VALID_COUPON_RE.match(code.strip())
        ),
        None,
    )

    canonical_url = (
        f"https://www.udemy.com/course/{slug}/?couponCode={coupon}"
        if coupon
        else f"https://www.udemy.com/course/{slug}/"
    )
    return canonical_url, coupon


_LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal")


def validate_course_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] | None = None,
    strip_query_params: frozenset[str] = frozenset(),
) -> str | None:
    """Validate a public HTTPS course URL and optionally strip tracking parameters."""
    cleaned = html.unescape(url.strip())
    if not cleaned:
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None

    if parsed.scheme.casefold() != "https":
        return None
    if parsed.username is not None or parsed.password is not None or parsed.port is not None:
        return None

    hostname = (parsed.hostname or "").strip().rstrip(".").casefold()
    if not hostname:
        return None
    if hostname == "localhost" or hostname.endswith(_LOCAL_HOST_SUFFIXES):
        return None

    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        addr = None
    if addr is not None and (not addr.is_global or addr.is_multicast):
        return None

    if allowed_hosts is not None and hostname not in allowed_hosts:
        return None

    query = parsed.query
    if strip_query_params:
        strip_keys = {key.casefold() for key in strip_query_params}
        kept_pairs = [
            (key, val)
            for key, val in parse_qsl(parsed.query, keep_blank_values=True)
            if key.casefold() not in strip_keys
        ]
        query = urlencode(kept_pairs)

    return urlunparse(("https", hostname, parsed.path, parsed.params, query, parsed.fragment))


def matches_platform_filter(platform: str, requested_platforms: Sequence[str]) -> bool:
    """Return True when platform matches any requested platform filter (or none is set)."""
    if not requested_platforms:
        return True
    norm_platform = normalize_text(platform).strip()
    if not norm_platform:
        return False
    for raw_req in requested_platforms:
        norm_req = normalize_text(raw_req).strip()
        if not norm_req:
            continue
        if norm_req == norm_platform or norm_req in norm_platform:
            return True
    return False


def extract_udemy_slug(url: str | None) -> str | None:
    """Extract the course slug from a Udemy course URL for deduplication."""
    if not url:
        return None
    match = _UDEMY_SLUG_RE.search(url)
    if not match:
        return None
    return match.group(1).strip().casefold() or None


def find_first_udemy_url(raw_html: str) -> str | None:
    """Find the best Udemy course URL inside HTML, preferring links with a coupon."""
    if not raw_html:
        return None
    candidates: list[str] = []
    for raw_match in _UDEMY_URL_RE.findall(raw_html):
        cleaned, coupon = extract_udemy_url_and_coupon(raw_match)
        if not cleaned:
            continue
        if coupon:
            return cleaned
        candidates.append(cleaned)
    return candidates[0] if candidates else None


def _matches_single_token(token: str, normalized_haystack: str) -> bool:
    escaped = re.escape(token)
    if len(token) <= 3:
        pattern = rf"(?<![a-z0-9]){escaped}(?![a-z0-9])"
    else:
        pattern = rf"(?<![a-z0-9]){escaped}"
    return re.search(pattern, normalized_haystack) is not None


def _matches_topic(topic: str, normalized_haystack: str) -> bool:
    norm_topic = " ".join(normalize_text(topic).split())
    if not norm_topic:
        return False
    parts = norm_topic.split(" ")
    if len(parts) == 1:
        return _matches_single_token(parts[0], normalized_haystack)
    if norm_topic in normalized_haystack:
        return True
    return all(_matches_single_token(part, normalized_haystack) for part in parts)


def match_topics(topics: Sequence[str], *fields: str) -> tuple[str, ...]:
    """Return the subset of topics matching across the provided text fields."""
    if not topics:
        return ()
    combined = " ".join(normalize_text(field) for field in fields if field)
    if not combined:
        return ()
    matched: list[str] = []
    seen: set[str] = set()
    for topic in topics:
        cleaned = topic.strip()
        if not cleaned:
            continue
        key = normalize_text(cleaned)
        if key in seen:
            continue
        if _matches_topic(cleaned, combined):
            matched.append(cleaned)
            seen.add(key)
    return tuple(matched)


def normalize_language_label(label: str | None) -> LanguageCode:
    """Normalize an explicit language name or code into a canonical LanguageCode."""
    if not label:
        return "unknown"
    norm = normalize_text(label).strip()
    if not norm:
        return "unknown"
    if norm in {"pt", "pt-br", "pt_br", "portuguese", "portugues"}:
        return "pt"
    if norm in {"en", "en-us", "en_us", "english", "ingles"}:
        return "en"
    if norm in {"es", "es-es", "es_es", "spanish", "espanhol", "espanol"}:
        return "es"
    return "other"


def detect_language(title: str, description: str = "") -> LanguageCode:
    """Heuristically classify course language from title and description text."""
    combined_raw = f"{title} {description}".strip()
    if not combined_raw:
        return "unknown"
    if _NON_LATIN_SCRIPT_RE.search(combined_raw):
        return "other"
    if _PT_EXPLICIT_RE.search(combined_raw):
        return "pt"
    if _ES_EXPLICIT_RE.search(combined_raw):
        return "es"

    pt_bonus = 3 if any(ch in combined_raw.casefold() for ch in ("ã", "õ", "ç", "ê", "ô")) else 0
    es_bonus = 3 if any(ch in combined_raw.casefold() for ch in ("ñ", "¿", "¡")) else 0

    tokens = _WORD_TOKEN_RE.findall(normalize_text(combined_raw))
    token_set = set(tokens)

    pt_score = pt_bonus + sum(weight for word, weight in _PT_MARKERS if word in token_set)
    es_score = es_bonus + sum(weight for word, weight in _ES_MARKERS if word in token_set)
    en_score = sum(weight for word, weight in _EN_MARKERS if word in token_set)

    # Suffix signals for Portuguese (-ção / -ções) when diacritics are normalized.
    if any(tok.endswith(("cao", "coes")) and len(tok) > 4 for tok in tokens):
        pt_score += 2

    scores: dict[LanguageCode, int] = {"pt": pt_score, "es": es_score, "en": en_score}
    best_lang = max(scores, key=lambda lang: scores[lang])
    best_score = scores[best_lang]
    if best_score < 2:
        return "unknown"

    runner_up = max(score for lang, score in scores.items() if lang != best_lang)
    if best_score == runner_up:
        return "unknown"
    return best_lang
