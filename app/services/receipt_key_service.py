import re
from datetime import date
from urllib.parse import parse_qs, urlparse

from fastapi import HTTPException, status

from app.schemas import ItemCreate, ReceiptCreate
from app.services.sefaz_pr_parser import SUPPORTED_SEFAZ_STATES, fetch_nfce

_STATE_CODES = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def calculate_nf_check_digit(key_43: str) -> str:
    """Compute the modulo-11 check digit for the first 43 digits of an NF-e/NFC-e key."""
    if len(key_43) != 43 or not key_43.isdigit():
        raise ValueError("Access key base must contain exactly 43 numeric digits.")

    total = 0
    weight = 2
    for digit in reversed(key_43):
        total += int(digit) * weight
        weight = 2 if weight == 9 else weight + 1

    remainder = total % 11
    check_digit = 0 if remainder in (0, 1) else 11 - remainder
    return str(check_digit)


def extract_access_key(raw_input: str) -> str:
    """Extract and validate a 44-digit NF-e/NFC-e access key from digits or QR Code URL."""
    text = raw_input.strip()
    key: str | None = None

    if text.startswith(("http://", "https://")):
        parsed = urlparse(text)
        qs = parse_qs(parsed.query)
        for param in ("p", "chNFe", "chave"):
            if param in qs and qs[param]:
                candidate = qs[param][0].split("|")[0]
                digits = re.sub(r"\D", "", candidate)
                if len(digits) == 44:
                    key = digits
                    break
        if not key:
            match = re.search(r"(\d{44})", text)
            if match:
                key = match.group(1)
    else:
        digits = re.sub(r"\D", "", text)
        if len(digits) == 44:
            key = digits

    if not key:
        raise ValueError("Invalid access key. Provide 44 digits or an NFC-e QR Code URL.")

    if key[:2] not in _STATE_CODES:
        raise ValueError(f"Invalid state code in access key: '{key[:2]}'.")

    if calculate_nf_check_digit(key[:43]) != key[43]:
        raise ValueError("Invalid access key check digit.")

    return key


def extract_key_metadata(access_key: str) -> dict[str, str | date]:
    """Extract state (UF), formatted CNPJ, and reference date from a 44-digit key."""
    state = _STATE_CODES[access_key[:2]]
    year = 2000 + int(access_key[2:4])
    month = int(access_key[4:6])
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid month in access key: '{access_key[4:6]}'.")

    cnpj_raw = access_key[6:20]
    cnpj_fmt = f"{cnpj_raw[:2]}.{cnpj_raw[2:5]}.{cnpj_raw[5:8]}/{cnpj_raw[8:12]}-{cnpj_raw[12:14]}"
    model = "NFC-e" if access_key[20:22] == "65" else "NF-e"

    return {
        "state": state,
        "cnpj": cnpj_fmt,
        "reference_date": date(year, month, 1),
        "model": model,
    }


class ReceiptLookupService:
    """Modular adapter to retrieve receipt items from an access key or QR Code URL."""

    async def lookup(
        self,
        access_key: str,
        qrcode_url: str | None = None,
        manual_items: list[ItemCreate] | None = None,
        store_name: str | None = None,
        simulate: bool = False,
    ) -> ReceiptCreate:
        meta = extract_key_metadata(access_key)
        cnpj = str(meta["cnpj"])
        ref_date = meta["reference_date"]
        assert isinstance(ref_date, date)
        store = (store_name or "").strip() or f"Store {cnpj} ({meta['state']})"

        if manual_items:
            return ReceiptCreate(
                store=store,
                cnpj=cnpj,
                purchase_date=ref_date,
                access_key=access_key,
                source="receipt",
                items=manual_items,
            )

        if simulate:
            return ReceiptCreate(
                store=store,
                cnpj=cnpj,
                purchase_date=ref_date,
                access_key=access_key,
                source="receipt",
                items=[
                    ItemCreate(product_name="Arroz Tipo 1", quantity=1, unit_price=24.90),
                    ItemCreate(product_name="Leite Integral", quantity=2, unit_price=5.49),
                ],
            )

        state = str(meta["state"])
        if state in SUPPORTED_SEFAZ_STATES and qrcode_url:
            return await fetch_nfce(qrcode_url=qrcode_url, access_key=access_key, state=state)

        supported_list = ", ".join(sorted(SUPPORTED_SEFAZ_STATES))
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"Automatic lookup for state '{state}' is not configured yet "
                f"(supported states with QR Code URL: {supported_list}; "
                "otherwise pass 'items' or 'simulate=true')."
            ),
        )


def get_receipt_lookup_service() -> ReceiptLookupService:
    """FastAPI dependency allowing injection of a custom SEFAZ connector."""
    return ReceiptLookupService()
