import os
from datetime import date

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")

SAMPLE_RECEIPT_TEXT = """MERCADO: Supermercado Bom Preço
CNPJ: 12.345.678/0001-90
DATA: 2026-12-09
ITENS:
Arroz Tipo 1 | 2 | 22.90
Leite Integral | 3 | 5.49
Detergente Neutro | 2 | 2.99
Banana Prata | 1.5 | 6.40"""

st.set_page_config(page_title="Receipt Spending Tracker", page_icon="🛒", layout="wide")
st.title("🛒 Receipt Spending Tracker — Notas Fiscais e Gastos")


def _api_request(method: str, path: str, auth: bool = True, **kwargs) -> httpx.Response | None:
    headers = dict(kwargs.pop("headers", {}))
    token = st.session_state.get("token")
    if auth and token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        with httpx.Client(base_url=API_URL, timeout=10.0) as client:
            return client.request(method, path, headers=headers, **kwargs)
    except httpx.RequestError as exc:
        st.error(f"Não foi possível conectar na API ({API_URL}): {exc}")
        return None


with st.sidebar:
    st.subheader("Status da API")
    health = _api_request("GET", "/health", auth=False)
    if health and health.status_code == 200:
        st.success("API online")
    else:
        st.warning("Inicie a API com: uvicorn app.main:app --reload")

    st.divider()
    st.subheader("Conta")
    if st.session_state.get("token"):
        st.info(f"Conectado como **{st.session_state.get('user_email')}**")
        with st.expander("Alterar senha"):
            with st.form("change_password_form"):
                current_password = st.text_input("Senha atual", type="password")
                new_password = st.text_input("Nova senha", type="password")
                if st.form_submit_button("Atualizar senha"):
                    resp_pw = _api_request(
                        "POST",
                        "/auth/change-password",
                        json={
                            "current_password": current_password,
                            "new_password": new_password,
                        },
                    )
                    if resp_pw is not None and resp_pw.status_code == 200:
                        st.success("Senha alterada com sucesso!")
                    elif resp_pw is not None:
                        st.error(resp_pw.json().get("detail", resp_pw.text))
        if st.button("Sair"):
            st.session_state.pop("token", None)
            st.session_state.pop("user_email", None)
            st.rerun()
    else:
        mode = st.radio("Acesso", ["Entrar", "Criar conta"], horizontal=True)
        email = st.text_input("E-mail", placeholder="usuario@teste.com")
        password = st.text_input("Senha", type="password", placeholder="Mínimo 6 caracteres")
        if st.button(mode):
            if mode == "Criar conta":
                reg = _api_request(
                    "POST", "/auth/register", auth=False, json={"email": email, "password": password}
                )
                if reg is not None and reg.status_code == 201:
                    st.success("Conta criada! Fazendo login...")
                    mode = "Entrar"
                elif reg is not None:
                    st.error(reg.json().get("detail", reg.text))

            if mode == "Entrar":
                login = _api_request(
                    "POST", "/auth/login", auth=False, json={"email": email, "password": password}
                )
                if login is not None and login.status_code == 200:
                    st.session_state["token"] = login.json()["access_token"]
                    st.session_state["user_email"] = email
                    st.rerun()
                elif login is not None:
                    st.error(login.json().get("detail", login.text))


if not st.session_state.get("token"):
    st.info("Faça login ou crie uma conta na barra lateral para registrar e visualizar suas notas fiscais.")
    st.stop()


tab_import, tab_summary, tab_compare, tab_history, tab_categories = st.tabs(
    [
        "📄 Importar Nota",
        "📊 Resumo de Gastos",
        "🏷️ Comparar Preços",
        "🧾 Histórico",
        "⚙️ Categorias",
    ]
)

with tab_import:
    st.subheader("Importar nota fiscal")
    input_mode = st.radio(
        "Formato de entrada",
        ["Imagem/Câmera do QR Code", "URL do QR Code (NFC-e)", "Texto da nota"],
        horizontal=True,
    )

    if input_mode == "Imagem/Câmera do QR Code":
        col_cam, col_up = st.columns(2)
        camera_photo = col_cam.camera_input("Fotografar QR Code")
        uploaded_photo = col_up.file_uploader(
            "Ou enviar imagem do QR Code",
            type=["png", "jpg", "jpeg", "webp"],
        )
        selected_image = camera_photo or uploaded_photo
        if selected_image is not None and st.button("Ler QR Code e importar nota"):
            files = {
                "file": (
                    selected_image.name,
                    selected_image.getvalue(),
                    selected_image.type or "image/png",
                )
            }
            resp = _api_request("POST", "/receipts/import-qrcode-image", files=files)
            if resp is not None:
                if resp.status_code == 201:
                    data = resp.json()
                    st.success(
                        f"Nota #{data['id']} ({data['store']}) registrada! "
                        f"Total: R$ {data['total']:.2f}"
                    )
                    st.dataframe(data["items"], width="stretch")
                else:
                    st.error(f"Erro ({resp.status_code}): {resp.json().get('detail', resp.text)}")

    elif input_mode == "URL do QR Code (NFC-e)":
        with st.form("import_key_form"):
            key_or_url = st.text_input(
                "Cole a URL do QR Code da nota fiscal",
                placeholder="https://www.fazenda.pr.gov.br/nfce/qrcode?p=...",
            )
            with st.expander("Opções avançadas"):
                optional_store = st.text_input(
                    "Nome do mercado (opcional)",
                    placeholder="Sobrescreve apenas no modo demonstração",
                )
                simulate = st.checkbox(
                    "Modo demonstração (simular itens sem consultar SEFAZ)",
                    value=False,
                )
            submitted_key = st.form_submit_button("Importar nota")

        if submitted_key:
            if not key_or_url.strip():
                st.warning("Informe a URL do QR Code da nota fiscal.")
            else:
                resp = _api_request(
                    "POST",
                    "/receipts/import-key",
                    json={
                        "key_or_url": key_or_url,
                        "store": optional_store.strip() or None,
                        "simulate": simulate,
                    },
                )
                if resp is not None:
                    if resp.status_code == 201:
                        data = resp.json()
                        st.success(
                            f"Nota #{data['id']} ({data['store']}) registrada! "
                            f"Total: R$ {data['total']:.2f}"
                        )
                        st.dataframe(data["items"], width="stretch")
                    else:
                        st.error(f"Erro ({resp.status_code}): {resp.json().get('detail', resp.text)}")
    else:
        with st.form("import_text_form"):
            col1, col2 = st.columns(2)
            source = col1.selectbox("Origem", options=["receipt", "cpf"])
            access_key = col2.text_input("Chave de acesso (opcional)", placeholder="Ex.: NFE-2026-001")
            receipt_text = st.text_area("Conteúdo da nota", value=SAMPLE_RECEIPT_TEXT, height=200)
            submitted_text = st.form_submit_button("Registrar nota")

        if submitted_text:
            payload = {
                "text": receipt_text,
                "source": source,
                "access_key": access_key.strip() or None,
            }
            resp = _api_request("POST", "/receipts/import-text", json=payload)
            if resp is not None:
                if resp.status_code == 201:
                    data = resp.json()
                    st.success(f"Nota #{data['id']} registrada! Total: R$ {data['total']:.2f}")
                    st.dataframe(data["items"], width="stretch")
                else:
                    st.error(f"Erro ({resp.status_code}): {resp.json().get('detail', resp.text)}")

with tab_summary:
    st.subheader("Divisão e monitoramento de gastos")
    col_f1, col_f2, col_f3 = st.columns([1, 1, 1])
    use_filter = col_f1.checkbox("Filtrar por período", value=False)
    start_date = col_f2.date_input("Data inicial", value=date.today().replace(day=1), disabled=not use_filter)
    end_date = col_f3.date_input("Data final", value=date.today(), disabled=not use_filter)

    params = {}
    if use_filter:
        params["start_date"] = start_date.isoformat()
        params["end_date"] = end_date.isoformat()

    resp = _api_request("GET", "/spending/summary", params=params)
    if resp is not None and resp.status_code == 200:
        summary = resp.json()
        st.metric("Total gasto no período", f"R$ {summary['grand_total']:.2f}")

        if summary["by_category"]:
            col_cat, col_store = st.columns(2)
            with col_cat:
                st.markdown("**Por categoria**")
                st.bar_chart(
                    {item["category"]: item["total_spent"] for item in summary["by_category"]}
                )
                st.dataframe(summary["by_category"], width="stretch")
            with col_store:
                st.markdown("**Por mercado**")
                st.bar_chart(
                    {item["store"]: item["total_spent"] for item in summary["by_store"]}
                )
                st.dataframe(summary["by_store"], width="stretch")
        else:
            st.info("Nenhuma compra registrada para o período selecionado.")

with tab_compare:
    st.subheader("Encontrar mercado mais barato por produto")
    term = st.text_input("Nome do produto", value="Arroz")
    if st.button("Comparar preços") and term.strip():
        resp = _api_request("GET", "/products/comparison", params={"name": term.strip()})
        if resp is not None and resp.status_code == 200:
            comparison = resp.json()
            if comparison["cheapest_store"]:
                st.success(f"Mercado mais barato encontrado: **{comparison['cheapest_store']}**")
                st.dataframe(comparison["results"], width="stretch")
            else:
                st.info("Nenhum item encontrado com esse nome.")

with tab_history:
    st.subheader("Compras registradas")
    resp = _api_request("GET", "/purchases")
    if resp is not None and resp.status_code == 200:
        purchases = resp.json()
        if not purchases:
            st.info("Nenhuma compra registrada ainda.")
        else:
            st.dataframe(purchases, width="stretch")
            options = {
                p["id"]: f"#{p['id']} — {p['store']} ({p['purchase_date']}) — R$ {p['total']:.2f}"
                for p in purchases
            }
            purchase_id = st.selectbox(
                "Selecionar compra para detalhes/exclusão",
                options=list(options.keys()),
                format_func=lambda pid: options[pid],
            )
            col_det, col_del = st.columns(2)
            if col_det.button("Ver itens da compra"):
                st.session_state["selected_purchase_id"] = purchase_id
            if col_del.button("Excluir compra"):
                rem = _api_request("DELETE", f"/purchases/{purchase_id}")
                if rem is not None and rem.status_code == 204:
                    st.session_state.pop("selected_purchase_id", None)
                    st.success(f"Compra #{purchase_id} removida.")
                    st.rerun()

            if st.session_state.get("selected_purchase_id") == purchase_id:
                det = _api_request("GET", f"/purchases/{purchase_id}")
                if det is not None and det.status_code == 200:
                    items = det.json()["items"]
                    st.dataframe(items, width="stretch")
                    if items:
                        with st.expander("Reclassificar um item desta compra"):
                            item_options = {
                                i["id"]: f"#{i['id']} — {i['product_name']} ({i['category']})"
                                for i in items
                            }
                            with st.form("reclassify_item_form"):
                                item_id = st.selectbox(
                                    "Item",
                                    options=list(item_options.keys()),
                                    format_func=lambda iid: item_options[iid],
                                )
                                new_category = st.text_input("Nova categoria", placeholder="Ex.: Mercearia")
                                save_rule = st.checkbox("Salvar regra para próximas notas", value=True)
                                if st.form_submit_button("Atualizar categoria"):
                                    upd = _api_request(
                                        "PATCH",
                                        f"/items/{item_id}",
                                        json={"category": new_category, "save_rule": save_rule},
                                    )
                                    if upd is not None and upd.status_code == 200:
                                        st.success("Categoria atualizada!")
                                        st.rerun()
                                    elif upd is not None:
                                        st.error(upd.json().get("detail", upd.text))

with tab_categories:
    st.subheader("Regras personalizadas de classificação")
    st.caption("Suas regras têm prioridade sobre as categorias padrão do sistema.")

    with st.form("new_rule_form"):
        col_k, col_c = st.columns(2)
        keyword = col_k.text_input("Palavra-chave do produto", placeholder="Ex.: racao")
        category_name = col_c.text_input("Categoria desejada", placeholder="Ex.: Pet")
        if st.form_submit_button("Adicionar regra"):
            resp_rule = _api_request(
                "POST",
                "/classification-rules",
                json={"keyword": keyword, "category": category_name},
            )
            if resp_rule is not None and resp_rule.status_code == 201:
                st.success("Regra cadastrada!")
                st.rerun()
            elif resp_rule is not None:
                st.error(resp_rule.json().get("detail", resp_rule.text))

    resp_rules = _api_request("GET", "/classification-rules")
    if resp_rules is not None and resp_rules.status_code == 200:
        rules_data = resp_rules.json()
        custom_rules = rules_data["custom"]
        if custom_rules:
            st.markdown("**Suas regras personalizadas**")
            st.dataframe(custom_rules, width="stretch")
            rule_options = {
                r["id"]: f"{r['keyword']} → {r['category']}" for r in custom_rules
            }
            rule_id = st.selectbox(
                "Selecionar regra para remover",
                options=list(rule_options.keys()),
                format_func=lambda rid: rule_options[rid],
            )
            if st.button("Remover regra"):
                rem_r = _api_request("DELETE", f"/classification-rules/{rule_id}")
                if rem_r is not None and rem_r.status_code == 204:
                    st.success("Regra removida.")
                    st.rerun()
        else:
            st.info("Você ainda não criou regras personalizadas.")

        with st.expander("Ver categorias padrão do sistema"):
            for cat, keywords in rules_data["defaults"].items():
                st.markdown(f"- **{cat}:** {', '.join(keywords)}")
