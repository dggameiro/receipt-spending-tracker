# Receipt Spending Tracker

REST API assíncrona em Python (**FastAPI + SQLAlchemy Async + PostgreSQL/SQLite + Alembic**) para leitura de notas fiscais (NFC-e), classificação automática de gastos com regras personalizáveis por usuário, monitoramento de despesas e comparação de preços entre mercados, acompanhada de uma interface em **Streamlit**.

## Funcionalidades

- **Leitura de QR Code (NFC-e):** importação por imagem/câmera (`OpenCV`), URL do QR Code (com consulta automática à Fazenda-PR e proteção SSRF) ou texto estruturado.
- **Classificação de gastos:** categorias padrão em JSON (`app/config/default_categories.json`) com prioridade para regras personalizadas por usuário.
- **Análise e comparação:** resumo de gastos por categoria/mercado com filtro de período e comparação de preços entre mercados.
- **Autenticação e isolamento:** cadastro, login e troca de senha com JWT (`PBKDF2-HMAC-SHA256` + `HS256`), mantendo os dados isolados por usuário.

## Tecnologias

- **Back-end:** Python 3.13, FastAPI (`async/await`, middlewares `CORS` e `X-Process-Time`), SQLAlchemy 2.0 Async (`aiosqlite` / `asyncpg`), Alembic, Pydantic v2
- **Banco de Dados:** PostgreSQL 16 (Docker) e SQLite (local)
- **Leitura de QR Code:** OpenCV (`opencv-python-headless`)
- **Front-end:** Streamlit, HTTPX
- **Testes & Infra:** Pytest, `pytest-asyncio` (`httpx.AsyncClient` + `ASGITransport`), Docker, Docker Compose

## Estrutura do Projeto

- `app/database.py` — Configuração do banco relacional SQLite (`PRAGMA foreign_keys=ON`) e sessão SQLAlchemy.
- `app/models.py` — Tabelas relacionais: `users`, `stores`, `categories`, `purchases`, `purchase_items` e `classification_rules`.
- `app/schemas.py` — Contratos de entrada e saída (Pydantic).
- `app/config/default_categories.json` — Dicionário padrão de categorias e palavras-chave.
- `app/services/auth_service.py` — Hash de senhas (PBKDF2), geração/validação JWT e troca de senha.
- `app/services/classifier.py` — Classificação automática de produtos por categoria (regras do usuário + fallback padrão).
- `app/services/receipt_parser.py` — Parser de texto de nota fiscal para formato estruturado.
- `app/services/receipt_key_service.py` — Validação de chave de acesso (44 dígitos + módulo 11) e QR Code NFC-e.
- `app/services/qrcode_service.py` — Decodificação de QR Code a partir de imagem/foto via OpenCV.
- `app/services/sefaz_pr_parser.py` — Conector e parser HTML para NFC-e (todas as 27 UFs brasileiras) com proteção SSRF por estado.
- `app/services/rate_limiter.py` — Rate limiting em janela deslizante para rotas sensíveis (`/auth/*`, upload de QR Code).
- `app/services/purchase_service.py` — Regras de negócio, persistência, resumo de gastos, comparação de preços e regras de classificação.
- `app/routes/auth.py` — Endpoints de cadastro, login e alteração de senha.
- `app/routes/purchases.py` — Endpoints protegidos de notas, compras, resumo e comparação.
- `app/routes/rules.py` — Endpoints de regras personalizadas de classificação por usuário.
- `app/seed.py` — Script idempotente para popular dados de exemplo para `usuario@teste.com`.
- `frontend/app.py` — Interface Streamlit que consome a REST API.
- `tests/` — Testes unitários e de integração da API (`TestClient` + SQLite em memória).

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

5. Rode as migrações do Alembic e (opcional) popule o banco local com o usuário de teste (`usuario@teste.com` / senha `senha123`):
   ```bash
   alembic upgrade head
   python -m app.seed
   ```

6. Inicie a REST API (terminal 1):
   ```bash
   uvicorn app.main:app --reload
   ```
   Documentação interativa (Swagger) em `http://127.0.0.1:8000/docs`.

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
- Banco **PostgreSQL 16** persistido no volume `postgres_data` (migrações aplicadas automaticamente via `alembic upgrade head`)

## Como rodar os testes

```bash
pytest -v
```

## Principais Endpoints

- `POST /auth/register`, `POST /auth/login` e `POST /auth/change-password` — Cadastro, autenticação JWT e troca de senha.
- `POST /receipts` — Cadastra nota fiscal estruturada e classifica os itens.
- `POST /receipts/import-text` — Faz parsing de nota em texto bruto, classifica e salva.
- `POST /receipts/import-key` — Valida chave de acesso / URL de QR Code NFC-e (com consulta automática para as 27 UFs) e salva.
- `POST /receipts/import-qrcode-image` — Decodifica imagem/foto do QR Code da NFC-e, consulta a SEFAZ e salva.
- `GET /purchases`, `GET /purchases/{id}`, `DELETE /purchases/{id}` — Lista (com `limit`/`offset`), detalha e remove compras.
- `PATCH /items/{item_id}` — Reclassifica um item já salvo e opcionalmente grava regra personalizada.
- `GET /spending/summary` — Divisão de gastos por categoria (com percentual) e por mercado.
- `GET /products/comparison?name=...` — Compara preços de um produto entre mercados e indica o mais barato.
- `GET /classification-rules`, `POST /classification-rules`, `DELETE /classification-rules/{id}` — Regras personalizadas de classificação por usuário.

## Autora

**Danielle Gameiro**  
[LinkedIn](https://www.linkedin.com/in/danielle-gutschow-gameiro/)

## Licença

Este projeto está sob a licença [MIT](LICENSE).
