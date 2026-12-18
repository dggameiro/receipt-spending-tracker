import os
from datetime import date, timedelta

import altair as alt
import httpx
import pandas as pd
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
        with st.expander("Excluir minha conta"):
            confirm_delete = st.checkbox("Confirmo que quero apagar minha conta e notas")
            if st.button("Excluir conta permanentemente", disabled=not confirm_delete):
                del_acc = _api_request("DELETE", "/auth/me")
                if del_acc is not None and del_acc.status_code == 204:
                    st.session_state.pop("token", None)
                    st.session_state.pop("user_email", None)
                    st.success("Conta excluída.")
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
        [
            "Imagem/Câmera do QR Code",
            "URL do QR Code (NFC-e)",
            "Lista de URLs (em lote)",
            "Texto da nota",
        ],
        horizontal=True,
    )

    if input_mode == "Imagem/Câmera do QR Code":
        col_cam, col_up = st.columns(2)
        with col_cam:
            if not st.session_state.get("show_camera", False):
                if st.button("📷 Abrir câmera"):
                    st.session_state["show_camera"] = True
                    st.rerun()
                camera_photo = None
            else:
                camera_photo = st.camera_input("Fotografar QR Code")
                if st.button("Fechar câmera"):
                    st.session_state["show_camera"] = False
                    st.rerun()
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
    elif input_mode == "Lista de URLs (em lote)":
        with st.form("import_batch_form"):
            uploaded_txt = st.file_uploader("Enviar arquivo .txt (1 URL por linha)", type=["txt"])
            batch_text = st.text_area(
                "Ou cole as URLs de QR Code (uma por linha, até 50 por vez)",
                height=180,
                placeholder="https://www.fazenda.pr.gov.br/nfce/qrcode?p=...\nhttps://www.fazenda.pr.gov.br/nfce/qrcode?p=...",
            )
            simulate_batch = st.checkbox("Modo demonstração (simular itens)", value=False)
            submitted_batch = st.form_submit_button("Importar lote")

        if submitted_batch:
            raw_content = (
                uploaded_txt.getvalue().decode("utf-8", errors="ignore")
                if uploaded_txt is not None
                else batch_text
            )
            urls = [line.strip() for line in raw_content.splitlines() if line.strip()]
            if not urls:
                st.warning("Informe ao menos uma URL ou envie um arquivo .txt.")
            else:
                resp = _api_request(
                    "POST",
                    "/receipts/import-batch",
                    json={"keys_or_urls": urls[:50], "simulate": simulate_batch},
                )
                if resp is not None:
                    if resp.status_code == 200:
                        batch = resp.json()
                        c1, c2, c3 = st.columns(3)
                        c1.metric("Importadas", batch["imported_count"])
                        c2.metric("Duplicadas (puladas)", batch["skipped_count"])
                        c3.metric("Erros", batch["error_count"])
                        st.dataframe(batch["results"], width="stretch")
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
    hoje = date.today()
    col_p1, col_p2, col_p3 = st.columns([1.2, 1, 1])
    periodo = col_p1.selectbox(
        "Período de análise",
        ["Últimos 90 dias", "Últimos 30 dias", "Este mês", "Personalizado", "Todo o histórico"],
        index=0,
    )

    params: dict[str, str] = {}
    if periodo == "Últimos 90 dias":
        params = {"start_date": (hoje - timedelta(days=90)).isoformat(), "end_date": hoje.isoformat()}
    elif periodo == "Últimos 30 dias":
        params = {"start_date": (hoje - timedelta(days=30)).isoformat(), "end_date": hoje.isoformat()}
    elif periodo == "Este mês":
        params = {"start_date": hoje.replace(day=1).isoformat(), "end_date": hoje.isoformat()}
    elif periodo == "Personalizado":
        custom_start = col_p2.date_input("Data inicial", value=hoje - timedelta(days=30))
        custom_end = col_p3.date_input("Data final", value=hoje)
        params = {"start_date": custom_start.isoformat(), "end_date": custom_end.isoformat()}

    resp = _api_request("GET", "/spending/summary", params=params)
    if resp is not None and resp.status_code == 200:
        summary = resp.json()
        m1, m2, m3 = st.columns(3)
        m1.metric("Total gasto no período", f"R$ {summary['grand_total']:.2f}")
        m2.metric("Compras registradas", summary["purchase_count"])
        m3.metric("Ticket médio", f"R$ {summary['average_ticket']:.2f}")

        if not summary["by_category"]:
            st.info("Nenhuma compra registrada para o período selecionado.")
        else:
            sub_geral, sub_tempo, sub_tipos = st.tabs(
                ["📌 Visão Geral", "📈 Evolução Temporal", "🏷️ Por Tipo de Produto"]
            )

            with sub_geral:
                col_cat, col_store = st.columns(2)
                with col_cat:
                    st.markdown("**Por categoria**")
                    df_cat = pd.DataFrame(summary["by_category"])
                    chart_cat = (
                        alt.Chart(df_cat)
                        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                        .encode(
                            x=alt.X("total_spent:Q", title="Total (R$)"),
                            y=alt.Y("category:N", sort="-x", title="Categoria"),
                            color=alt.Color("category:N", legend=None),
                            tooltip=[
                                alt.Tooltip("category:N", title="Categoria"),
                                alt.Tooltip("total_spent:Q", title="Total (R$)", format=".2f"),
                                alt.Tooltip("percentage:Q", title="Participação (%)", format=".1f"),
                                alt.Tooltip("item_count:Q", title="Itens"),
                            ],
                        )
                        .properties(height=300)
                    )
                    st.altair_chart(chart_cat, width="stretch")
                    st.dataframe(df_cat, width="stretch")

                with col_store:
                    st.markdown("**Por mercado**")
                    df_store = pd.DataFrame(summary["by_store"])
                    chart_store = (
                        alt.Chart(df_store)
                        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                        .encode(
                            x=alt.X("total_spent:Q", title="Total (R$)"),
                            y=alt.Y("store:N", sort="-x", title="Mercado"),
                            tooltip=[
                                alt.Tooltip("store:N", title="Mercado"),
                                alt.Tooltip("total_spent:Q", title="Total (R$)", format=".2f"),
                                alt.Tooltip("purchase_count:Q", title="Compras"),
                            ],
                        )
                        .properties(height=300)
                    )
                    st.altair_chart(chart_store, width="stretch")
                    st.dataframe(df_store, width="stretch")

                st.divider()
                st.markdown("**Top 10 produtos dentro de uma categoria**")
                categories_list = [c["category"] for c in summary["by_category"]]
                selected_category = st.selectbox("Escolha a categoria", options=categories_list)
                resp_cat_items = _api_request(
                    "GET", "/items", params={"category": selected_category, "limit": 500}
                )
                if resp_cat_items is not None and resp_cat_items.status_code == 200:
                    cat_items = resp_cat_items.json()
                    if cat_items:
                        df_items = pd.DataFrame(cat_items)
                        df_top = (
                            df_items.groupby(["product_name", "unit"], as_index=False)
                            .agg(
                                total_spent=("total_price", "sum"),
                                total_qty=("quantity", "sum"),
                                occurrences=("id", "count"),
                            )
                            .sort_values("total_spent", ascending=False)
                            .head(10)
                        )
                        chart_top = (
                            alt.Chart(df_top)
                            .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                            .encode(
                                x=alt.X("total_spent:Q", title="Total gasto (R$)"),
                                y=alt.Y("product_name:N", sort="-x", title="Produto"),
                                tooltip=[
                                    alt.Tooltip("product_name:N", title="Produto"),
                                    alt.Tooltip("total_spent:Q", title="Total (R$)", format=".2f"),
                                    alt.Tooltip("total_qty:Q", title="Qtd total", format=".3f"),
                                    alt.Tooltip("unit:N", title="Unidade"),
                                    alt.Tooltip("occurrences:Q", title="Vezes comprado"),
                                ],
                            )
                            .properties(height=320)
                        )
                        st.altair_chart(chart_top, width="stretch")
                        st.dataframe(df_top, width="stretch")

            with sub_tempo:
                if summary["by_day"]:
                    st.markdown("**Evolução de gastos por dia**")
                    df_day = pd.DataFrame(summary["by_day"])
                    chart_day = (
                        alt.Chart(df_day)
                        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("purchase_date:T", title="Data"),
                            y=alt.Y("total_spent:Q", title="Total gasto (R$)"),
                            tooltip=[
                                alt.Tooltip("purchase_date:T", title="Data"),
                                alt.Tooltip("total_spent:Q", title="Total (R$)", format=".2f"),
                                alt.Tooltip("purchase_count:Q", title="Notas no dia"),
                            ],
                        )
                        .properties(height=320)
                    )
                    st.altair_chart(chart_day, width="stretch")
                    st.dataframe(df_day, width="stretch")
                else:
                    st.info("Sem dados diários para o período selecionado.")

            with sub_tipos:
                if summary.get("by_product_type"):
                    st.markdown("**Gastos por Tipo de Produto (Top 15)**")
                    df_types_all = pd.DataFrame(summary["by_product_type"])
                    df_types = df_types_all.head(15)
                    chart_types = (
                        alt.Chart(df_types)
                        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                        .encode(
                            x=alt.X("total_spent:Q", title="Total gasto (R$)"),
                            y=alt.Y("product_type:N", sort="-x", title="Tipo de Produto"),
                            color=alt.Color("category:N", title="Categoria"),
                            tooltip=[
                                alt.Tooltip("product_type:N", title="Tipo"),
                                alt.Tooltip("category:N", title="Categoria"),
                                alt.Tooltip("total_spent:Q", title="Total (R$)", format=".2f"),
                                alt.Tooltip("item_count:Q", title="Itens"),
                            ],
                        )
                        .properties(height=360)
                    )
                    st.altair_chart(chart_types, width="stretch")

                    st.divider()
                    st.markdown("**Listar itens de um Tipo de Produto**")
                    selected_type = st.selectbox(
                        "Escolha o Tipo de Produto",
                        options=df_types_all["product_type"].tolist(),
                    )
                    resp_type_items = _api_request(
                        "GET", "/items", params={"product_type": selected_type, "limit": 500}
                    )
                    if resp_type_items is not None and resp_type_items.status_code == 200:
                        type_items = resp_type_items.json()
                        if type_items:
                            st.dataframe(type_items, width="stretch")
                        else:
                            st.info("Nenhum item encontrado para esse tipo.")
                else:
                    st.info("Nenhum tipo de produto classificado ainda.")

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

    st.divider()
    st.subheader("Buscar itens por categoria ou nome")
    col_i1, col_i2 = st.columns(2)
    filter_category = col_i1.text_input("Filtrar por categoria", placeholder="Ex.: Outros")
    filter_product = col_i2.text_input("Filtrar por produto", placeholder="Ex.: Leite")
    if st.button("Buscar itens"):
        item_params = {}
        if filter_category.strip():
            item_params["category"] = filter_category.strip()
        if filter_product.strip():
            item_params["product_name"] = filter_product.strip()
        resp_items = _api_request("GET", "/items", params=item_params)
        if resp_items is not None and resp_items.status_code == 200:
            found_items = resp_items.json()
            if found_items:
                st.dataframe(found_items, width="stretch")
            else:
                st.info("Nenhum item encontrado com esses filtros.")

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

    st.divider()
    st.subheader("Aplicar regras em notas já salvas")
    only_others = st.checkbox("Reclassificar apenas itens em 'Outros'", value=True)
    if st.button("Reclassificar itens com regras atuais"):
        resp_rec = _api_request(
            "POST", "/purchases/reclassify", params={"only_others": only_others}
        )
        if resp_rec is not None and resp_rec.status_code == 200:
            rec_data = resp_rec.json()
            st.success(
                f"{rec_data['updated_count']} de {rec_data['checked_count']} itens reclassificados!"
            )
