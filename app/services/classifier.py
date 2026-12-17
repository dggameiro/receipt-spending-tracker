import difflib
import json
import re
import unicodedata
from pathlib import Path

_CATEGORIES_FILE = Path(__file__).resolve().parent.parent / "config" / "default_categories.json"


def _compile_keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Compile a word-start boundary regex; trailing space enforces full-word end."""
    if keyword.endswith(" "):
        return re.compile(rf"(?<!\w){re.escape(keyword.rstrip())}(?!\w)")
    return re.compile(rf"(?<!\w){re.escape(keyword)}")


def _load_default_rules() -> (
    tuple[dict[str, tuple[str, ...]], list[tuple[re.Pattern[str], str, str, int]]]
):
    raw = json.loads(_CATEGORIES_FILE.read_text(encoding="utf-8"))
    flat_categories: dict[str, tuple[str, ...]] = {}
    raw_entries: list[tuple[str, str, str]] = []

    for category, content in raw.items():
        if isinstance(content, dict):
            all_words: list[str] = []
            for product_type, keywords in content.items():
                all_words.extend(keywords)
                for kw in keywords:
                    raw_entries.append((kw, category, product_type))
            flat_categories[category] = tuple(all_words)
        else:
            flat_categories[category] = tuple(content)
            for kw in content:
                raw_entries.append((kw, category, category))

    raw_entries.sort(key=lambda entry: len(entry[0].strip()), reverse=True)
    compiled_index = [
        (_compile_keyword_pattern(kw), category, product_type, len(kw.strip()))
        for kw, category, product_type in raw_entries
    ]
    return flat_categories, compiled_index


DEFAULT_CATEGORY_KEYWORDS, _DEFAULT_KEYWORD_INDEX = _load_default_rules()


def normalize_text(text: str) -> str:
    """Strip accents, normalize whitespace, and lowercase text."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return " ".join(ascii_text.lower().strip().split())


def classify_product_details(
    product_name: str,
    user_rules: list[tuple[str, str]] | None = None,
) -> tuple[str, str | None]:
    """Return (category, product_type) prioritizing user rules, then longest word-boundary match."""
    normalized_name = normalize_text(product_name)

    if user_rules:
        for keyword, category in sorted(user_rules, key=lambda rule: len(rule[0]), reverse=True):
            if _compile_keyword_pattern(keyword).search(normalized_name):
                return category, None

    best_match: tuple[int, int, str, str] | None = None
    for pattern, category, product_type, length in _DEFAULT_KEYWORD_INDEX:
        match = pattern.search(normalized_name)
        if match:
            candidate = (match.start(), -length, category, product_type)
            if best_match is None or candidate < best_match:
                best_match = candidate

    if best_match is not None:
        return best_match[2], best_match[3]

    return "Outros", None


def classify_product(
    product_name: str,
    user_rules: list[tuple[str, str]] | None = None,
) -> str:
    """Classify a product into a spending category."""
    category, _product_type = classify_product_details(product_name, user_rules=user_rules)
    return category


def suggest_from_history(
    product_name: str,
    history_items: list[tuple[str, str, str | None]],
    threshold: float = 0.55,
) -> tuple[str, str | None]:
    """Fuzzy fallback against the user's already-classified items when rules return Outros."""
    query = normalize_text(product_name)
    q_tokens = set(query.split())
    if not q_tokens or not history_items:
        return "Outros", None

    best_score = 0.0
    best_match: tuple[str, str | None] = ("Outros", None)

    for hist_name, hist_category, hist_type in history_items:
        target = normalize_text(hist_name)
        seq_score = difflib.SequenceMatcher(None, query, target).ratio()
        t_tokens = set(target.split())
        jaccard = len(q_tokens & t_tokens) / len(q_tokens | t_tokens) if (q_tokens | t_tokens) else 0.0
        score = 0.6 * seq_score + 0.4 * jaccard
        if score > best_score:
            best_score = score
            best_match = (hist_category, hist_type)

    if best_score >= threshold:
        return best_match
    return "Outros", None
