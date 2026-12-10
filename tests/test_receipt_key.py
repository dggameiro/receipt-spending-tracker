from datetime import date

import pytest

from app.services.receipt_key_service import (
    calculate_nf_check_digit,
    extract_access_key,
    extract_key_metadata,
)

KEY_BASE = "3526121234567800019065001000001234100001234"
VALID_KEY = KEY_BASE + calculate_nf_check_digit(KEY_BASE)


def test_extract_access_key_from_digits_and_qrcode():
    formatted = "3526 1212 3456 7800 0190 6500 1000 0012 3410 0001 2343"
    assert extract_access_key(formatted) == VALID_KEY

    qrcode_url = f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={VALID_KEY}|2|1|1|ABC123"
    assert extract_access_key(qrcode_url) == VALID_KEY


def test_extract_invalid_access_key():
    bad_dv_key = KEY_BASE + ("0" if VALID_KEY[-1] != "0" else "1")
    with pytest.raises(ValueError, match="check digit"):
        extract_access_key(bad_dv_key)

    with pytest.raises(ValueError, match="state code"):
        invalid_state_base = "99" + KEY_BASE[2:]
        extract_access_key(invalid_state_base + calculate_nf_check_digit(invalid_state_base))


def test_extract_key_metadata():
    meta = extract_key_metadata(VALID_KEY)
    assert meta["state"] == "SP"
    assert meta["cnpj"] == "12.345.678/0001-90"
    assert meta["reference_date"] == date(2026, 12, 1)
    assert meta["model"] == "NFC-e"


async def test_import_receipt_by_key_api(client, auth_headers):
    resp_501 = await client.post(
        "/receipts/import-key",
        json={"key_or_url": VALID_KEY},
        headers=auth_headers,
    )
    assert resp_501.status_code == 501

    bad_dv_key = KEY_BASE + ("0" if VALID_KEY[-1] != "0" else "1")
    resp_422 = await client.post(
        "/receipts/import-key",
        json={"key_or_url": bad_dv_key, "simulate": True},
        headers=auth_headers,
    )
    assert resp_422.status_code == 422

    resp_201 = await client.post(
        "/receipts/import-key",
        json={
            "key_or_url": f"https://www.nfce.fazenda.sp.gov.br/qrcode?p={VALID_KEY}|2|1|1|XYZ",
            "simulate": True,
        },
        headers=auth_headers,
    )
    assert resp_201.status_code == 201
    data = resp_201.json()
    assert data["access_key"] == VALID_KEY
    assert data["cnpj"] == "12.345.678/0001-90"
    assert len(data["items"]) == 2
