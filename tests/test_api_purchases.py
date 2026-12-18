async def test_health_check(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert "x-process-time" in resp.headers


async def test_create_receipt_and_classify_spending(client, auth_headers):
    payload = {
        "store": "Supermercado Alfa",
        "cnpj": "11.111.111/0001-11",
        "purchase_date": "2026-12-01",
        "access_key": "CHAVE-001",
        "source": "receipt",
        "discount": 4.0,
        "items": [
            {"product_name": "Arroz Tipo 1", "quantity": 2, "unit_price": 25.0},
            {"product_name": "Detergente Neutro", "quantity": 3, "unit_price": 3.0},
        ],
    }

    resp = await client.post("/receipts", json=payload, headers=auth_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["store"] == "Supermercado Alfa"
    assert data["discount"] == 4.0
    assert data["total"] == 55.0
    assert data["items"][0]["category"] == "Mercearia"
    assert data["items"][1]["category"] == "Limpeza"

    dup = await client.post("/receipts", json=payload, headers=auth_headers)
    assert dup.status_code == 409


async def test_import_receipt_text_and_validation_errors(client, auth_headers):
    text = """
    MERCADO: Mercado Beta
    DATA: 2026-12-05
    ITENS:
    Leite Integral | 4 | 5.00
    Pão Francês | 2 | 4.50
    """
    resp = await client.post(
        "/receipts/import-text",
        json={"text": text, "source": "cpf"},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["source"] == "cpf"
    assert data["total"] == 29.0
    assert [i["category"] for i in data["items"]] == ["Laticínios", "Padaria"]

    invalid = await client.post(
        "/receipts/import-text",
        json={"text": "unstructured text"},
        headers=auth_headers,
    )
    assert invalid.status_code == 422

    too_large = await client.post(
        "/receipts/import-text",
        json={"text": "a" * 20001},
        headers=auth_headers,
    )
    assert too_large.status_code == 422


async def test_spending_summary_and_price_comparison(client, auth_headers):
    await client.post(
        "/receipts",
        json={
            "store": "Mercado Caro",
            "purchase_date": "2026-12-01",
            "items": [
                {"product_name": "Arroz Tipo 1", "quantity": 1, "unit_price": 30.0},
                {"product_name": "Leite Integral", "quantity": 2, "unit_price": 6.0},
            ],
        },
        headers=auth_headers,
    )
    await client.post(
        "/receipts",
        json={
            "store": "Mercado Barato",
            "purchase_date": "2026-12-08",
            "items": [
                {"product_name": "Arroz Tipo 1", "quantity": 1, "unit_price": 22.0},
            ],
        },
        headers=auth_headers,
    )

    summary_resp = await client.get("/spending/summary", headers=auth_headers)
    summary = summary_resp.json()
    assert summary["grand_total"] == 64.0
    assert summary["purchase_count"] == 2
    assert summary["average_ticket"] == 32.0
    assert summary["by_category"][0]["category"] == "Mercearia"
    assert summary["by_category"][0]["total_spent"] == 52.0
    assert len(summary["by_store"]) == 2
    assert len(summary["by_day"]) == 2
    assert summary["by_day"][0]["purchase_date"] == "2026-12-01"
    assert summary["by_day"][1]["total_spent"] == 22.0
    assert any(t["product_type"] == "Arroz & Grãos" for t in summary["by_product_type"])

    comp_resp = await client.get(
        "/products/comparison", params={"name": "Arroz"}, headers=auth_headers
    )
    comparison = comp_resp.json()
    assert comparison["cheapest_store"] == "Mercado Barato"
    assert comparison["results"][0]["unit"] == "UN"
    assert comparison["results"][0]["avg_price"] == 22.0
    assert comparison["results"][1]["avg_price"] == 30.0


async def test_get_and_delete_purchase(client, auth_headers):
    created_resp = await client.post(
        "/receipts",
        json={
            "store": "Mercado Teste",
            "purchase_date": "2026-12-09",
            "items": [{"product_name": "Café", "quantity": 1, "unit_price": 15.0}],
        },
        headers=auth_headers,
    )
    purchase_id = created_resp.json()["id"]

    assert (await client.get(f"/purchases/{purchase_id}", headers=auth_headers)).status_code == 200
    assert (await client.delete(f"/purchases/{purchase_id}", headers=auth_headers)).status_code == 204
    assert (await client.get(f"/purchases/{purchase_id}", headers=auth_headers)).status_code == 404
    assert (await client.delete(f"/purchases/{purchase_id}", headers=auth_headers)).status_code == 404


async def test_pagination_and_reclassify_item(client, auth_headers):
    for idx in range(3):
        await client.post(
            "/receipts",
            json={
                "store": f"Mercado {idx}",
                "purchase_date": f"2026-12-0{idx + 1}",
                "items": [{"product_name": "Produto Desconhecido XYZ", "quantity": 1, "unit_price": 10.0}],
            },
            headers=auth_headers,
        )

    page_1 = (await client.get("/purchases", params={"limit": 2, "offset": 0}, headers=auth_headers)).json()
    page_2 = (await client.get("/purchases", params={"limit": 2, "offset": 2}, headers=auth_headers)).json()
    assert len(page_1) == 2
    assert len(page_2) == 1

    # Reclassifica item e salva regra
    det = (await client.get(f"/purchases/{page_1[0]['id']}", headers=auth_headers)).json()
    item_id = det["items"][0]["id"]
    assert det["items"][0]["category"] == "Outros"

    upd = await client.patch(
        f"/items/{item_id}",
        json={"category": "Eletrônicos", "save_rule": True, "keyword": "produto desconhecido"},
        headers=auth_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["category"] == "Eletrônicos"

    # Próxima nota já classifica automaticamente usando a regra salva
    nova = await client.post(
        "/receipts",
        json={
            "store": "Mercado Novo",
            "purchase_date": "2026-12-09",
            "items": [{"product_name": "Produto Desconhecido ABC", "quantity": 1, "unit_price": 15.0}],
        },
        headers=auth_headers,
    )
    assert nova.json()["items"][0]["category"] == "Eletrônicos"

    # Item inexistente -> 404
    assert (
        await client.patch("/items/99999", json={"category": "Outros"}, headers=auth_headers)
    ).status_code == 404


async def test_import_receipts_batch(client, auth_headers):
    from app.services.receipt_key_service import calculate_nf_check_digit

    base1 = "3526121234567800019065001000001234100001234"
    key1 = base1 + calculate_nf_check_digit(base1)
    url1 = f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={key1}|2|1|1|ABC"

    # Primeiro lote: 1 válida (simulada), 1 duplicada da primeira, 1 inválida
    resp = await client.post(
        "/receipts/import-batch",
        json={"keys_or_urls": [url1, url1, "chave-invalida"], "simulate": True},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_received"] == 3
    assert data["imported_count"] == 1
    assert data["skipped_count"] == 1
    assert data["error_count"] == 1
    assert [r["status"] for r in data["results"]] == ["imported", "skipped", "error"]

    # Lote acima de 50 itens -> 422
    too_many = await client.post(
        "/receipts/import-batch",
        json={"keys_or_urls": [url1] * 51, "simulate": True},
        headers=auth_headers,
    )
    assert too_many.status_code == 422


async def test_list_items_and_reclassify_endpoint(client, auth_headers):
    await client.post(
        "/receipts",
        json={
            "store": "Mercado Filtros",
            "purchase_date": "2026-12-10",
            "items": [
                {"product_name": "Arroz Tipo 1", "quantity": 1, "unit_price": 20.0},
                {"product_name": "Objeto Raro XYZ", "quantity": 1, "unit_price": 30.0},
            ],
        },
        headers=auth_headers,
    )

    outros = (await client.get("/items", params={"category": "Outros"}, headers=auth_headers)).json()
    assert len(outros) == 1
    assert outros[0]["product_name"] == "Objeto Raro XYZ"

    # Cria regra personalizada e reclassifica em lote
    await client.post(
        "/classification-rules",
        json={"keyword": "objeto raro", "category": "Colecionáveis"},
        headers=auth_headers,
    )
    rec = await client.post("/purchases/reclassify", headers=auth_headers)
    assert rec.status_code == 200
    assert rec.json() == {"checked_count": 1, "updated_count": 1}

    assert (await client.get("/items", params={"category": "Outros"}, headers=auth_headers)).json() == []
    colec = (
        await client.get("/items", params={"category": "Colecionáveis"}, headers=auth_headers)
    ).json()
    assert len(colec) == 1
