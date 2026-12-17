import pytest

from app.services.classifier import (
    classify_product,
    classify_product_details,
    suggest_from_history,
)


@pytest.mark.parametrize(
    ("product_name", "expected_category"),
    [
        ("Maçã Gala", "Hortifruti"),
        ("LEITE INTEGRAL 1L", "Laticínios"),
        ("Peito de Frango Resfriado", "Açougue"),
        ("Pão Francês", "Padaria"),
        ("Café Torrado 500g", "Bebidas"),
        ("Detergente Neutro Ypê", "Limpeza"),
        ("Papel Higiênico 12 rolos", "Higiene"),
        ("Arroz Tipo 1 5kg", "Mercearia"),
        ("*PRO TEMPERO BR SPICES PAPRICA DEFUMAD VD", "Mercearia"),
        ("LIMAO TAHITY KG", "Hortifruti"),
        ("QJO MUSSARELA FATIADO", "Laticínios"),
        ("DET LIQ NEUTRO 500ML", "Limpeza"),
        ("Refrig Fanta Uva Lt 350Ml", "Bebidas"),
        ("Macarrao Nissin 85G", "Mercearia"),
        ("Extrato Tomate Elefante", "Mercearia"),
        ("Luva de Limpeza M", "Outros"),
        ("Sal", "Mercearia"),
        ("Pilha Alcalina AA", "Outros"),
    ],
)
def test_classify_product(product_name: str, expected_category: str):
    assert classify_product(product_name) == expected_category


@pytest.mark.parametrize(
    ("product_name", "expected_category", "expected_type"),
    [
        ("Tablete Talento Opereta 85g Garoto", "Mercearia", "Chocolate"),
        ("Trento Speciale Avelas 26g Peccin", "Mercearia", "Chocolate"),
        ("Confeito M Ms Crispy Choc", "Mercearia", "Chocolate"),
        ("Bisc Isabela Due Choc Bcofr Vm Pct 14", "Mercearia", "Biscoitos & Doces"),
        ("Bolo de Chocolate 500g", "Padaria", "Bolos & Confeitaria"),
        ("Refrig Fanta Uva Lt 350Ml", "Bebidas", "Refrigerante"),
        ("Pilha Alcalina AA", "Outros", None),
    ],
)
def test_classify_product_details(
    product_name: str,
    expected_category: str,
    expected_type: str | None,
):
    category, product_type = classify_product_details(product_name)
    assert category == expected_category
    assert product_type == expected_type


def test_suggest_from_history_fuzzy_fallback():
    history = [
        ("Pote Hermetico Vidro 500ml", "Utilidades", "Potes"),
        ("Arroz Camil T1 2kg", "Mercearia", "Arroz & Grãos"),
    ]
    assert suggest_from_history("Pote Hermetico Vidro 1L", history) == ("Utilidades", "Potes")
    assert suggest_from_history("Cabo USB-C 2m", history) == ("Outros", None)
