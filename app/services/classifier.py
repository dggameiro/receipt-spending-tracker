import json
import unicodedata
from pathlib import Path

_CATEGORIES_FILE = Path(__file__).resolve().parent.parent / "config" / "default_categories.json"


def _load_default_categories() -> dict[str, tuple[str, ...]]:
    data = json.loads(_CATEGORIES_FILE.read_text(encoding="utf-8"))
    return {category: tuple(keywords) for category, keywords in data.items()}


DEFAULT_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = _load_default_categories()


def normalize_text(text: str) -> str:
    """Strip accents, normalize whitespace, and lowercase text."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return " ".join(ascii_text.lower().strip().split())


def classify_product(
    product_name: str,
    user_rules: list[tuple[str, str]] | None = None,
) -> str:
    """Classify a product using user-defined rules first, falling back to defaults."""
    normalized_name = normalize_text(product_name)

    if user_rules:
        for keyword, category in sorted(user_rules, key=lambda rule: len(rule[0]), reverse=True):
            if keyword in normalized_name:
                return category

    for category, keywords in DEFAULT_CATEGORY_KEYWORDS.items():
        if any(keyword in normalized_name for keyword in keywords):
            return category
    return "Outros"
