from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from app.services.qrcode_service import decode_qrcode_image
from app.services.receipt_key_service import calculate_nf_check_digit
from tests.test_sefaz_parser import SAMPLE_PR_HTML

PR_KEY_BASE = "4126121234567800019065001000001234100001234"
PR_KEY = PR_KEY_BASE + calculate_nf_check_digit(PR_KEY_BASE)


def _generate_qr_png(content: str) -> bytes:
    encoder = cv2.QRCodeEncoder.create()
    matrix = encoder.encode(content)
    scaled = cv2.resize(matrix, (240, 240), interpolation=cv2.INTER_NEAREST)
    bordered = cv2.copyMakeBorder(scaled, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
    ok, encoded = cv2.imencode(".png", bordered)
    assert ok
    return encoded.tobytes()


def test_decode_qrcode_image_success_and_errors():
    url = f"https://www.fazenda.pr.gov.br/nfce/qrcode?p={PR_KEY}|2|1|1|HASH123"
    png_bytes = _generate_qr_png(url)

    assert decode_qrcode_image(png_bytes) == url

    with pytest.raises(ValueError, match="Empty"):
        decode_qrcode_image(b"")

    with pytest.raises(ValueError, match="Invalid"):
        decode_qrcode_image(b"not-an-image")

    blank = np.full((100, 100, 3), 255, dtype=np.uint8)
    ok, blank_png = cv2.imencode(".png", blank)
    assert ok
    with pytest.raises(ValueError, match="No QR Code"):
        decode_qrcode_image(blank_png.tobytes())


async def test_import_qrcode_image_endpoint(client, auth_headers, monkeypatch):
    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url):
            assert "fazenda.pr.gov.br" in url
            return SimpleNamespace(text=SAMPLE_PR_HTML, raise_for_status=lambda: None)

    monkeypatch.setattr("app.services.sefaz_parser.httpx.AsyncClient", FakeAsyncClient)

    url = f"https://www.fazenda.pr.gov.br/nfce/qrcode?p={PR_KEY}|2|1|1|HASH123"
    png_bytes = _generate_qr_png(url)

    resp = await client.post(
        "/receipts/import-qrcode-image",
        files={"file": ("qrcode.png", png_bytes, "image/png")},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["store"] == "Supermercado Parana Ltda"
    assert data["access_key"] == PR_KEY
    assert data["total"] == 65.47

    bad_type = await client.post(
        "/receipts/import-qrcode-image",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=auth_headers,
    )
    assert bad_type.status_code == 422
