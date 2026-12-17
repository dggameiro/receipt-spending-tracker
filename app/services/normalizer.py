import json
import re
from pathlib import Path

_RULES_FILE = Path(__file__).resolve().parent.parent / "config" / "normalization_rules.json"


def _load_normalization_rules() -> tuple[dict[str, str], re.Pattern[str], re.Pattern[str]]:
    data = json.loads(_RULES_FILE.read_text(encoding="utf-8"))
    unit_aliases = {k.upper(): v.upper() for k, v in data.get("unit_aliases", {}).items()}

    prefixes = sorted((re.escape(p.strip()) for p in data.get("promo_prefixes", [])), key=len, reverse=True)
    suffixes = sorted((re.escape(s.strip()) for s in data.get("promo_suffixes", [])), key=len, reverse=True)

    prefix_pattern = "|".join(prefixes) if prefixes else r"(?!)"
    suffix_pattern = "|".join(suffixes) if suffixes else r"(?!)"

    prefix_re = re.compile(rf"^(?:{prefix_pattern})\s+", re.IGNORECASE)
    suffix_re = re.compile(rf"\s*\(?\b(?:{suffix_pattern})\b\)?$", re.IGNORECASE)
    return unit_aliases, prefix_re, suffix_re


_UNIT_ALIASES, _PROMO_PREFIX_RE, _PROMO_SUFFIX_RE = _load_normalization_rules()


def clean_unit(raw_unit: str) -> str:
    """Normalize measurement units (e.g. KG9 -> KG, UN9 -> UN, PCE -> PC)."""
    cleaned = " ".join(raw_unit.strip().upper().split())
    cleaned = re.sub(r"\d+$", "", cleaned).strip()
    if not cleaned:
        return "UN"
    cleaned = _UNIT_ALIASES.get(cleaned, cleaned)
    return cleaned[:20]


def clean_product_name(raw_name: str) -> str:
    """Strip promotional markers, collapse spaces, and normalize uniform casing."""
    text = " ".join(raw_name.strip().split())
    text = _PROMO_PREFIX_RE.sub("", text).strip()
    text = _PROMO_SUFFIX_RE.sub("", text).strip()
    text = " ".join(text.split())

    if text.isupper() or text.islower():
        text = text.title()

    return text[:150]


def clean_store_name(raw_name: str) -> str:
    """Collapse spaces and apply Title Case to store names."""
    text = " ".join(raw_name.strip().split())
    if not text:
        return text
    return text.title()[:150]
