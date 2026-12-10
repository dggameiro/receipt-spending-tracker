import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status

from app.schemas import ItemCreate, ReceiptCreate

_PR_ALLOWED_DOMAINS = (
    "www.fazenda.pr.gov.br",
    "fazenda.pr.gov.br",
    "www.sped.fazenda.pr.gov.br",
)


def validate_sefaz_pr_url(url: str) -> str:
    """Validate that the URL belongs to official Fazenda-PR domains (SSRF prevention)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Invalid URL scheme. Use http:// or https://.")
    host = (parsed.hostname or "").lower()
    if host not in _PR_ALLOWED_DOMAINS:
        raise ValueError(f"Domain '{host}' is not allowed for NFC-e PR lookup.")
    return url.strip()


def _parse_br_number(text: str) -> float:
    cleaned = re.sub(r"[^\d,.-]", "", text).replace(".", "").replace(",", ".")
    return float(cleaned)


class _NfcePrHtmlParser(HTMLParser):
    """HTML parser for the public NFC-e PR receipt layout."""

    def __init__(self) -> None:
        super().__init__()
        self.store: str = ""
        self.general_texts: list[str] = []
        self.raw_items: list[dict[str, str]] = []

        self._in_items_table = False
        self._current_item: dict[str, str] | None = None
        self._current_field: str | None = None
        self._capturing_header = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_dict = dict(attrs)
        classes = set((attr_dict.get("class") or "").split())
        tag_id = attr_dict.get("id") or ""

        if tag == "div" and "txtTopo" in classes and not self.store:
            self._capturing_header = True
            self._buffer = []
        elif tag == "table" and tag_id == "tabResult":
            self._in_items_table = True
        elif self._in_items_table and tag == "tr":
            self._current_item = {}
        elif self._current_item is not None and tag == "span":
            if "txtTit" in classes or "txtTit2" in classes:
                self._current_field = "txtTit"
                self._buffer = []
            else:
                for cls in ("Rqtd", "RvlUnit"):
                    if cls in classes:
                        self._current_field = cls
                        self._buffer = []
                        break

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._capturing_header:
            self.store = " ".join("".join(self._buffer).split())
            self._capturing_header = False
        elif self._in_items_table and tag == "table":
            self._in_items_table = False
        elif self._current_item is not None and tag == "tr":
            if "txtTit" in self._current_item:
                self.raw_items.append(self._current_item)
            self._current_item = None
        elif self._current_field is not None and tag == "span":
            if self._current_item is not None:
                self._current_item[self._current_field] = " ".join("".join(self._buffer).split())
            self._current_field = None

    def handle_data(self, data: str) -> None:
        if self._capturing_header or self._current_field is not None:
            self._buffer.append(data)
        else:
            cleaned = " ".join(data.split())
            if cleaned:
                self.general_texts.append(cleaned)


def parse_nfce_pr_html(html: str, access_key: str) -> ReceiptCreate:
    """Extract store, CNPJ, purchase date, and items from Fazenda-PR NFC-e HTML."""
    if "captcha" in html.lower() or "recaptcha" in html.lower():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fazenda-PR portal requested human verification (CAPTCHA). Try again or provide items manually.",
        )

    parser = _NfcePrHtmlParser()
    parser.feed(html)

    full_text = " ".join(parser.general_texts)

    cnpj_match = re.search(r"CNPJ:\s*([\d./-]+)", full_text, re.IGNORECASE)
    cnpj = cnpj_match.group(1) if cnpj_match else None

    date_match = re.search(r"Emiss[ãa]o:\s*(\d{2}/\d{2}/\d{4})", full_text, re.IGNORECASE)
    if date_match:
        purchase_date = datetime.strptime(date_match.group(1), "%d/%m/%Y").date()
    else:
        year = 2000 + int(access_key[2:4])
        month = int(access_key[4:6])
        purchase_date = date(year, month, 1)

    items: list[ItemCreate] = []
    for raw in parser.raw_items:
        name = raw.get("txtTit", "").strip()
        qty_str = raw.get("Rqtd", "")
        price_str = raw.get("RvlUnit", "")
        if not name or not qty_str or not price_str:
            continue
        items.append(
            ItemCreate(
                product_name=name,
                quantity=_parse_br_number(qty_str.split(":", 1)[-1]),
                unit_price=_parse_br_number(price_str.split(":", 1)[-1]),
            )
        )

    if not parser.store or not items:
        raise ValueError("Could not extract NFC-e PR receipt data from returned HTML.")

    return ReceiptCreate(
        store=parser.store,
        cnpj=cnpj,
        purchase_date=purchase_date,
        access_key=access_key,
        source="receipt",
        items=items,
    )


async def fetch_nfce_pr(qrcode_url: str, access_key: str, timeout: float = 8.0) -> ReceiptCreate:
    """Fetch public Fazenda-PR NFC-e page by QR Code URL and parse it into ReceiptCreate."""
    safe_url = validate_sefaz_pr_url(qrcode_url)
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            response = await client.get(safe_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to query Fazenda-PR: {exc}",
        ) from exc

    return parse_nfce_pr_html(response.text, access_key=access_key)
