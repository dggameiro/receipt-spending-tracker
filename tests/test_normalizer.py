import pytest

from app.services.normalizer import clean_product_name, clean_store_name, clean_unit


@pytest.mark.parametrize(
    ("raw_unit", "expected"),
    [
        ("KG", "KG"),
        ("kg9", "KG"),
        ("UN9", "UN"),
        ("pce", "PC"),
        ("pct", "PC"),
        ("unid", "UN"),
        ("  lt  ", "LT"),
        ("", "UN"),
    ],
)
def test_clean_unit(raw_unit: str, expected: str):
    assert clean_unit(raw_unit) == expected


@pytest.mark.parametrize(
    ("raw_name", "expected"),
    [
        ("*PRO TEMPERO BR SPICES PAPRICA DEFUMAD VD", "Tempero Br Spices Paprica Defumad Vd"),
        ("MUSCULO TRAS BOV ARGUS (PED PROMOCAO", "Musculo Tras Bov Argus"),
        ("OVO BRANCO IANA GRANDE C30 PROMOCAO", "Ovo Branco Iana Grande C30"),
        ("  arroz   tipo 1  ", "Arroz Tipo 1"),
        ("Objeto Raro XYZ", "Objeto Raro XYZ"),
    ],
)
def test_clean_product_name(raw_name: str, expected: str):
    assert clean_product_name(raw_name) == expected


@pytest.mark.parametrize(
    ("raw_store", "expected"),
    [
        ("A. ANGELONI CIA LTDA", "A. Angeloni Cia Ltda"),
        ("americanas sa - 0115", "Americanas Sa - 0115"),
        ("  Casa   Viscardi S/A Comercio e Importacao ", "Casa Viscardi S/A Comercio E Importacao"),
    ],
)
def test_clean_store_name(raw_store: str, expected: str):
    assert clean_store_name(raw_store) == expected
