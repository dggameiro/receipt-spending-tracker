import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status

from app.schemas import ItemCreate, ReceiptCreate

SEFAZ_ALLOWED_DOMAINS: dict[str, tuple[str, ...]] = {
    "AC": ("www.sefaznet.ac.gov.br", "sefaznet.ac.gov.br"),
    "AL": ("nfce.sefaz.al.gov.br", "www.sefaz.al.gov.br"),
    "AM": ("sistemas.sefaz.am.gov.br", "www.sefaz.am.gov.br"),
    "AP": ("www.sefaz.ap.gov.br", "sefaz.ap.gov.br"),
    "BA": ("nfe.sefaz.ba.gov.br", "nfce.sefaz.ba.gov.br", "www.sefaz.ba.gov.br"),
    "CE": ("nfce.sefaz.ce.gov.br", "www.sefaz.ce.gov.br"),
    "DF": ("dec.fazenda.df.gov.br", "www.fazenda.df.gov.br"),
    "ES": ("app.sefaz.es.gov.br", "nfe.sefaz.es.gov.br", "www.sefaz.es.gov.br"),
    "GO": ("nfeweb.sefaz.go.gov.br", "www.sefaz.go.gov.br", "nfce.economia.go.gov.br"),
    "MA": ("www.nfce.sefaz.ma.gov.br", "nfce.sefaz.ma.gov.br", "sistemas1.sefaz.ma.gov.br"),
    "MG": ("portalsped.fazenda.mg.gov.br", "nfce.fazenda.mg.gov.br", "www.fazenda.mg.gov.br"),
    "MS": ("www.dfe.ms.gov.br", "dfe.ms.gov.br", "www.sefaz.ms.gov.br"),
    "MT": ("www.sefaz.mt.gov.br", "sefaz.mt.gov.br"),
    "PA": ("appnfc.sefa.pa.gov.br", "www.sefa.pa.gov.br"),
    "PB": ("www.sefaz.pb.gov.br", "sefaz.pb.gov.br", "www4.sefaz.pb.gov.br"),
    "PE": ("nfce.sefaz.pe.gov.br", "www.sefaz.pe.gov.br"),
    "PI": ("webas.sefaz.pi.gov.br", "www.sefaz.pi.gov.br"),
    "PR": ("www.fazenda.pr.gov.br", "fazenda.pr.gov.br", "www.sped.fazenda.pr.gov.br"),
    "RJ": ("www4.fazenda.rj.gov.br", "consultadfe.fazenda.rj.gov.br", "www.fazenda.rj.gov.br"),
    "RN": ("nfce.set.rn.gov.br", "www.set.rn.gov.br"),
    "RO": ("www.nfce.sefin.ro.gov.br", "nfce.sefin.ro.gov.br"),
    "RR": ("www.sefaz.rr.gov.br", "sefaz.rr.gov.br"),
    "RS": ("www.sefaz.rs.gov.br", "sefaz.rs.gov.br", "nfce.sefazrs.rs.gov.br"),
    "SC": ("sat.sef.sc.gov.br", "www.sef.sc.gov.br", "sef.sc.gov.br"),
    "SE": ("www.nfce.sefaz.se.gov.br", "nfce.sefaz.se.gov.br"),
    "SP": ("www.nfce.fazenda.sp.gov.br", "nfce.fazenda.sp.gov.br", "www.fazenda.sp.gov.br"),
    "TO": ("www.sefaz.to.gov.br", "sefaz.to.gov.br"),
}

SUPPORTED_SEFAZ_STATES = frozenset(SEFAZ_ALLOWED_DOMAINS.keys())


def validate_sefaz_url(url: str, state: str = "PR") -> str:
    """Validate that the URL belongs to official SEFAZ domains for the state (SSRF prevention)."""
    allowed = SEFAZ_ALLOWED_DOMAINS.get(state.upper())
    if not allowed:
        raise ValueError(f"State '{state}' is not supported for SEFAZ QR Code lookup.")

    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Invalid URL scheme. Use http:// or https://.")

    host = (parsed.hostname or "").lower()
    if host not in allowed:
        raise ValueError(f"Domain '{host}' is not allowed for NFC-e {state.upper()} lookup.")
    return url.strip()


def validate_sefaz_pr_url(url: str) -> str:
    """Validate that the URL belongs to official Fazenda-PR domains."""
    return validate_sefaz_url(url, state="PR")


def _parse_br_number(text: str) -> float:
    cleaned = re.sub(r"[^\d,.-]", "", text).replace(".", "").replace(",", ".")
    return float(cleaned)


class _NfceHtmlParser(HTMLParser):
    """HTML parser for standard Brazilian public NFC-e DANFE pages."""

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
                for cls in ("Rqtd", "RUN", "RvlUnit"):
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


def parse_nfce_html(html: str, access_key: str, state: str = "PR") -> ReceiptCreate:
    """Extract store, CNPJ, purchase date, and items from public NFC-e HTML."""
    if "captcha" in html.lower() or "recaptcha" in html.lower():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"SEFAZ-{state.upper()} portal requested human verification (CAPTCHA). "
                "Try again or provide items manually."
            ),
        )

    parser = _NfceHtmlParser()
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

    discount_match = re.search(r"Descontos?\s*R\$:\s*([\d.,]+)", full_text, re.IGNORECASE)
    discount = round(_parse_br_number(discount_match.group(1)), 2) if discount_match else 0.0

    items: list[ItemCreate] = []
    for raw in parser.raw_items:
        name = raw.get("txtTit", "").strip()
        qty_str = raw.get("Rqtd", "")
        unit_str = raw.get("RUN", "")
        price_str = raw.get("RvlUnit", "")
        if not name or not qty_str or not price_str:
            continue
        unit = (unit_str.split(":", 1)[-1].strip().upper() or "UN")[:20] if unit_str else "UN"
        items.append(
            ItemCreate(
                product_name=name,
                quantity=_parse_br_number(qty_str.split(":", 1)[-1]),
                unit=unit,
                unit_price=_parse_br_number(price_str.split(":", 1)[-1]),
            )
        )

    if not parser.store or not items:
        raise ValueError(
            f"Could not extract NFC-e {state.upper()} receipt data from returned HTML."
        )

    return ReceiptCreate(
        store=parser.store,
        cnpj=cnpj,
        purchase_date=purchase_date,
        access_key=access_key,
        source="receipt",
        discount=discount,
        items=items,
    )


def parse_nfce_pr_html(html: str, access_key: str) -> ReceiptCreate:
    """Backward-compatible wrapper for parsing Fazenda-PR NFC-e HTML."""
    return parse_nfce_html(html, access_key=access_key, state="PR")


async def fetch_nfce(
    qrcode_url: str,
    access_key: str,
    state: str = "PR",
    timeout: float = 8.0,
) -> ReceiptCreate:
    """Fetch public SEFAZ NFC-e page by QR Code URL and parse it into ReceiptCreate."""
    safe_url = validate_sefaz_url(qrcode_url, state=state)
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            response = await client.get(safe_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to query SEFAZ-{state.upper()}: {exc}",
        ) from exc

    return parse_nfce_html(response.text, access_key=access_key, state=state)


async def fetch_nfce_pr(qrcode_url: str, access_key: str, timeout: float = 8.0) -> ReceiptCreate:
    """Fetch public Fazenda-PR NFC-e page by QR Code URL."""
    return await fetch_nfce(qrcode_url, access_key=access_key, state="PR", timeout=timeout)
