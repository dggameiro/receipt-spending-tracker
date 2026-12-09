import pytest

from app.services.classifier import classify_product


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
        ("Pilha Alcalina AA", "Outros"),
    ],
)
def test_classify_product(product_name: str, expected_category: str):
    assert classify_product(product_name) == expected_category
