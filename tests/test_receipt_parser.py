from datetime import date

import pytest

from app.services.receipt_parser import parse_receipt_text


def test_parse_valid_receipt_text():
    text = """
    MERCADO: Supermercado Central
    CNPJ: 12.345.678/0001-90
    DATA: 2026-12-09
    ITENS:
    Arroz Tipo 1 | 2 | 22.90
    Leite Integral | 3 | 5.50 | Laticínios
    """
    receipt = parse_receipt_text(text, source="receipt", access_key="NFE-123")

    assert receipt.store == "Supermercado Central"
    assert receipt.cnpj == "12.345.678/0001-90"
    assert receipt.purchase_date == date(2026, 12, 9)
    assert receipt.access_key == "NFE-123"
    assert len(receipt.items) == 2
    assert receipt.items[0].product_name == "Arroz Tipo 1"
    assert receipt.items[0].category is None
    assert receipt.items[1].category == "Laticínios"


def test_parse_brazilian_date_and_decimal_format():
    text = """
    MERCADO: Mercado Bairro
    DATA: 09/12/2026
    ITENS:
    Banana Prata | 1,5 | 6,40
    """
    receipt = parse_receipt_text(text, source="cpf")

    assert receipt.purchase_date == date(2026, 12, 9)
    assert receipt.source == "cpf"
    assert receipt.items[0].quantity == 1.5
    assert receipt.items[0].unit_price == 6.4


def test_parse_missing_store_fails():
    text = """
    DATA: 2026-12-09
    ITENS:
    Arroz | 1 | 20.00
    """
    with pytest.raises(ValueError, match="MERCADO"):
        parse_receipt_text(text)


def test_parse_invalid_item_line_fails():
    text = """
    MERCADO: Mercado X
    DATA: 2026-12-09
    ITENS:
    Arroz without separators
    """
    with pytest.raises(ValueError, match="Invalid item line"):
        parse_receipt_text(text)
