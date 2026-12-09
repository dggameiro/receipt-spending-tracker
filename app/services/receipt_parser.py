from datetime import date, datetime
from typing import Literal

from app.schemas import ItemCreate, ReceiptCreate


def _parse_date(value: str) -> date:
    cleaned = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date format: '{cleaned}'. Use YYYY-MM-DD or DD/MM/YYYY.")


def _parse_number(value: str) -> float:
    return float(value.strip().replace(",", "."))


def parse_receipt_text(
    text: str,
    source: Literal["receipt", "cpf"] = "receipt",
    access_key: str | None = None,
) -> ReceiptCreate:
    """Parse raw receipt text into a structured ReceiptCreate payload.

    Expected format:
        MERCADO: Store Name (or STORE:)
        CNPJ: 12.345.678/0001-90 (optional)
        DATA: 2026-12-09 (or DATE: / DD/MM/YYYY)
        ITENS: (or ITEMS:)
        Product Name | Quantity | Unit Price | Category (optional)
    """
    store: str | None = None
    cnpj: str | None = None
    purchase_date: date | None = None
    items: list[ItemCreate] = []
    reading_items = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        upper = line.upper()
        if upper.startswith(("MERCADO:", "STORE:")):
            store = line.split(":", 1)[1].strip()
        elif upper.startswith("CNPJ:"):
            cnpj = line.split(":", 1)[1].strip() or None
        elif upper.startswith(("DATA:", "DATE:")):
            purchase_date = _parse_date(line.split(":", 1)[1])
        elif upper.startswith(("ITENS:", "ITEMS:")):
            reading_items = True
        elif reading_items or "|" in line:
            parts = [part.strip() for part in line.split("|")]
            if len(parts) < 3:
                raise ValueError(
                    f"Invalid item line: '{line}'. Expected: 'Product | Qty | Unit Price | [Category]'."
                )
            items.append(
                ItemCreate(
                    product_name=parts[0],
                    quantity=_parse_number(parts[1]),
                    unit_price=_parse_number(parts[2]),
                    category=parts[3] if len(parts) > 3 and parts[3] else None,
                )
            )

    if not store:
        raise ValueError("Required field 'MERCADO:' / 'STORE:' not found in receipt.")
    if not purchase_date:
        raise ValueError("Required field 'DATA:' / 'DATE:' not found in receipt.")
    if not items:
        raise ValueError("No valid items found in receipt.")

    return ReceiptCreate(
        store=store,
        cnpj=cnpj,
        purchase_date=purchase_date,
        access_key=access_key,
        source=source,
        items=items,
    )
