from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services.receipt_key_service import calculate_nf_check_digit
from app.services.sefaz_parser import (
    SUPPORTED_SEFAZ_STATES,
    parse_nfce_pr_html,
    validate_sefaz_pr_url,
    validate_sefaz_url,
)

PR_KEY_BASE = "4126121234567800019065001000001234100001234"
PR_KEY = PR_KEY_BASE + calculate_nf_check_digit(PR_KEY_BASE)

SAMPLE_PR_HTML = """
<!DOCTYPE html>
<html>
<body>
  <div id="conteudo">
    <div class="txtTopo">SUPERMERCADO PARANA LTDA</div>
    <div class="text">CNPJ: 12.345.678/0001-90</div>
    <table id="tabResult">
      <tr id="Item + 1">
        <td>
          <span class="txtTit">ARROZ PARBOILIZADO 5KG</span>
          <span class="Rqtd"><strong>Qtde.:</strong>2</span>
          <span class="RUN"><strong>UN: </strong>UN</span>
          <span class="RvlUnit"><strong>Vl. Unit.:</strong> 24,50</span>
        </td>
      </tr>
      <tr id="Item + 2">
        <td>
          <span class="txtTit">LEITE INTEGRAL 1L</span>
          <span class="Rqtd"><strong>Qtde.:</strong>3,000</span>
          <span class="RUN"><strong>UN: </strong>LT</span>
          <span class="RvlUnit"><strong>Vl. Unit.:</strong> 5,49</span>
        </td>
      </tr>
    </table>
    <div id="infos">
      <ul>
        <li><strong>Número: </strong>1234 <strong>Emissão: </strong>09/12/2026 14:30:00</li>
      </ul>
    </div>
  </div>
</body>
</html>
"""


def test_validate_sefaz_pr_url_prevents_ssrf():
    valid_url = f"https://www.fazenda.pr.gov.br/nfce/qrcode?p={PR_KEY}|2|1|1|HASH"
    assert validate_sefaz_pr_url(valid_url) == valid_url

    with pytest.raises(ValueError, match="not allowed"):
        validate_sefaz_pr_url("http://169.254.169.254/latest/meta-data/")

    with pytest.raises(ValueError, match="not allowed"):
        validate_sefaz_pr_url(f"https://malicious.example.com/nfce?p={PR_KEY}")

    # Multi-state allowlist check (all 27 UFs)
    assert len(SUPPORTED_SEFAZ_STATES) == 27
    assert "nfce.fazenda.sp.gov.br" in validate_sefaz_url(
        "https://www.nfce.fazenda.sp.gov.br/qrcode?p=123", state="SP"
    )
    assert "sefaz.rs.gov.br" in validate_sefaz_url(
        "https://www.sefaz.rs.gov.br/NFCE/NFCE-COM.aspx?p=123", state="RS"
    )
    assert "fazenda.rj.gov.br" in validate_sefaz_url(
        "https://consultadfe.fazenda.rj.gov.br/consultaNFCe/QRCode?p=123", state="RJ"
    )
    with pytest.raises(ValueError, match="not allowed"):
        validate_sefaz_url("https://www.fazenda.pr.gov.br/nfce/qrcode?p=123", state="SP")


def test_parse_nfce_pr_html_success():
    receipt = parse_nfce_pr_html(SAMPLE_PR_HTML, access_key=PR_KEY)

    assert receipt.store == "SUPERMERCADO PARANA LTDA"
    assert receipt.cnpj == "12.345.678/0001-90"
    assert receipt.purchase_date == date(2026, 12, 9)
    assert receipt.access_key == PR_KEY
    assert len(receipt.items) == 2
    assert receipt.items[0].product_name == "ARROZ PARBOILIZADO 5KG"
    assert receipt.items[0].quantity == 2.0
    assert receipt.items[0].unit == "UN"
    assert receipt.items[0].unit_price == 24.5
    assert receipt.items[1].quantity == 3.0
    assert receipt.items[1].unit == "LT"
    assert receipt.items[1].unit_price == 5.49


def test_parse_nfce_pr_html_txttit2():
    html_txttit2 = SAMPLE_PR_HTML.replace('class="txtTit"', 'class="txtTit2"')
    receipt = parse_nfce_pr_html(html_txttit2, access_key=PR_KEY)
    assert len(receipt.items) == 2
    assert receipt.items[0].product_name == "ARROZ PARBOILIZADO 5KG"
    assert receipt.discount == 0.0


def test_parse_nfce_pr_html_with_discount():
    html_with_discount = SAMPLE_PR_HTML.replace(
        '<div id="infos">',
        '<div id="totalNota"><div id="linhaTotal"><label>Descontos R$:</label>'
        '<span class="totalNumb">6,66</span></div></div><div id="infos">',
    )
    receipt = parse_nfce_pr_html(html_with_discount, access_key=PR_KEY)
    assert receipt.discount == 6.66


def test_parse_nfce_pr_html_detects_captcha():
    with pytest.raises(HTTPException) as exc:
        parse_nfce_pr_html("<html><body>g-recaptcha</body></html>", access_key=PR_KEY)
    assert exc.value.status_code == 503


async def test_import_pr_qrcode_via_api(client, auth_headers, monkeypatch):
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

    resp = await client.post(
        "/receipts/import-key",
        json={"key_or_url": f"https://www.fazenda.pr.gov.br/nfce/qrcode?p={PR_KEY}|2|1|1|HASH"},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["store"] == "Supermercado Parana Ltda"
    assert data["total"] == 65.47
    assert [i["category"] for i in data["items"]] == ["Mercearia", "Laticínios"]
