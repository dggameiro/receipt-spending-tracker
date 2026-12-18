# Receipt Spending Tracker

REST API assíncrona em Python (**FastAPI + SQLAlchemy Async + PostgreSQL/SQLite + Alembic**) para leitura de notas fiscais (NFC-e), classificação automática de gastos com regras personalizáveis por usuário, monitoramento de despesas e comparação de preços entre mercados, acompanhada de uma interface em **Streamlit**.

## Funcionalidades

- **Leitura de QR Code (NFC-e):** importação por imagem/câmera sob demanda (`OpenCV`), URL do QR Code (com consulta automática às SEFAZs das 27 UFs e proteção SSRF), lote de URLs ou texto estruturado.
- **Classificação e tratamento de dados:** normalização de nomes de mercados (`normalize_store_name`), limpeza de produtos e unidades (`KG`, `UN`, `PC`), captura de descontos da NFC-e, hierarquia `Categoria → Tipo de Produto` em JSON (`app/config/default_categories.json`) com match posicional por fronteira de palavra, prioridade para regras personalizadas por usuário e sugestão por similaridade (fuzzy) com base no histórico.
- **Análise e comparação:** resumo de gastos dividido em 4 sub-abas (**Visão Geral**, **Por Categoria**, **Por Tipo de Produto** com listagem de itens e **Evolução no Tempo** com filtro de período — padrão últimos 30 dias), gasto por mercado e dia (`by_day`), ticket médio, Top 10 produtos por categoria e comparação de preços entre mercados por unidade.
- **Autenticação e isolamento:** cadastro, login e troca de senha com JWT (`PBKDF2-HMAC-SHA256` + `HS256`), mantendo os dados isolados por usuário.

## Tecnologias

- **Back-end:** Python 3.13, FastAPI (`async/await`, middlewares `CORS` e `X-Process-Time`), SQLAlchemy 2.0 Async (`aiosqlite` / `asyncpg`), Alembic, Pydantic v2
- **Banco de Dados:** PostgreSQL 16 (Docker) e SQLite (local)
- **Leitura de QR Code:** OpenCV (`opencv-python-headless`)
- **Front-end:** Streamlit, Altair, Pandas, HTTPX
- **Testes & Infra:** Pytest, `pytest-asyncio` (`httpx.AsyncClient` + `ASGITransport`), Docker, Docker Compose

## Estrutura do Projeto

- `app/database.py`, `app/models.py`, `app/schemas.py` — Sessão assíncrona, tabelas relacionais (`users`, `stores`, `categories`, `purchases`, `purchase_items`, `classification_rules`) e contratos Pydantic.
- `app/config/` — Regras declarativas em JSON (`default_categories.json` e `normalization_rules.json`).
- `app/services/` — Lógica de negócio: autenticação (`auth_service.py`), normalização (`normalizer.py`), classificação (`classifier.py`), parsing/validação de NFC-e e QR Code (`receipt_parser.py`, `receipt_key_service.py`, `qrcode_service.py`, `sefaz_parser.py`), rate limiting (`rate_limiter.py`) e compras/relatórios (`purchase_service.py`).
- `app/routes/` — Rotas REST (`auth.py`, `purchases.py`, `rules.py`).
- `app/seed.py` & `app/manage.py` — Seed de demonstração e CLI administrativo.
- `frontend/app.py` — Interface Streamlit que consome a REST API.
- `tests/` — Testes unitários e de integração (`httpx.AsyncClient` + `ASGITransport` + SQLite em memória).

## Como executar localmente

1. Clone o repositório e entre na pasta:
   ```bash
   git clone <url-do-repositorio>
   cd receipt-spending-tracker
   ```

2. Crie e ative o ambiente virtual:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
   *(No Windows PowerShell: `.\venv\Scripts\Activate.ps1`)*

3. Instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```

4. Configure o arquivo `.env` a partir do exemplo e defina uma `SECRET_KEY` aleatória:
   ```bash
   cp .env.example .env
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
   *(Cole a chave gerada no campo `SECRET_KEY=` do `.env`. Nunca versione o `.env`.)*

5. Rode as migrações do Alembic (e, se quiser dados fictícios de exemplo, rode o seed):
   ```bash
   alembic upgrade head
   python -m app.seed   # opcional
   ```

6. Inicie a REST API (terminal 1):
   ```bash
   uvicorn app.main:app --reload
   ```
   Documentação interativa (Swagger) em `http://localhost:8000/docs`.

7. Inicie o front-end Streamlit (terminal 2):
   ```bash
   streamlit run frontend/app.py
   ```
   Acesse em `http://localhost:8501`.

## Como rodar com Docker

```bash
cp .env.example .env
docker compose up --build --force-recreate
```

- API (Swagger): `http://localhost:8000/docs`
- Front-end Streamlit: `http://localhost:8501`
- Banco **PostgreSQL 16** persistido no volume `postgres_data` (migrações e seed de demonstração aplicados automaticamente na subida)

## Como rodar os testes

```bash
pytest -v
```

## CLI Administrativo (`app/manage.py`)

```bash
python -m app.manage --help
python -m app.manage list-users
python -m app.manage reclassify --all
python -m app.manage import-urls data/notas_url.txt --email usuario@exemplo.com
```

## Usuários e Demonstração

- **Conta de demonstração (`demo@teste.com` / `senha123`):** criada automaticamente ao subir com Docker (`AUTO_SEED_DEMO=true`) ou manualmente via `python -m app.seed`, contendo 3 notas fictícias para testar gráficos e comparação de preços na hora.
- **Contas próprias:** fora do Docker, `AUTO_SEED_DEMO=false` é o padrão seguro. Qualquer pessoa pode criar sua conta na barra lateral do Streamlit (**Criar conta**) ou via `POST /auth/register`; todas as compras e regras de classificação são isoladas por usuário.

## Principais Endpoints

- `POST /auth/register`, `POST /auth/login`, `POST /auth/change-password`, `GET /auth/me`, `DELETE /auth/me` — Cadastro, autenticação JWT, perfil, troca de senha e exclusão da conta.
- `POST /receipts` — Cadastra nota fiscal estruturada e classifica os itens.
- `POST /receipts/import-text` — Faz parsing de nota em texto bruto, classifica e salva.
- `POST /receipts/import-key` — Valida chave de acesso / URL de QR Code NFC-e (com consulta automática para as 27 UFs) e salva.
- `POST /receipts/import-batch` — Importa até 50 URLs/chaves de uma vez retornando status por nota (`imported`, `skipped`, `error`).
- `POST /receipts/import-qrcode-image` — Decodifica imagem/foto do QR Code da NFC-e, consulta a SEFAZ e salva.
- `GET /purchases`, `GET /purchases/{id}`, `DELETE /purchases/{id}` — Lista (com `limit`/`offset`), detalha e remove compras.
- `POST /purchases/reclassify` — Reclassifica itens já salvos com as regras atuais (`only_others=true` por padrão).
- `GET /items` — Lista e filtra itens por `category` ou `product_name`.
- `PATCH /items/{item_id}` — Reclassifica um item já salvo e opcionalmente grava regra personalizada.
- `GET /spending/summary` — Resumo de gastos por categoria (com percentual), tipo de produto (`by_product_type`), mercado e dia (`by_day`), com filtro opcional de período (`days`, `start_date`, `end_date`).
- `GET /products/comparison?name=...` — Compara preços de um produto entre mercados e indica o mais barato.
- `GET /classification-rules`, `POST /classification-rules`, `DELETE /classification-rules/{id}` — Regras personalizadas de classificação por usuário.

## Autora

**Danielle Gameiro**  
[LinkedIn](https://www.linkedin.com/in/danielle-gutschow-gameiro/)

## Licença

Este projeto está sob a licença [MIT](LICENSE).
