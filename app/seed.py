import asyncio
import os
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, init_db
from app.models import Purchase, User
from app.schemas import ItemCreate, ReceiptCreate
from app.services.auth_service import register_user
from app.services.purchase_service import register_purchase

SEED_EMAIL = "usuario@teste.com"
SEED_PASSWORD = os.getenv("SEED_USER_PASSWORD", "senha123")


def _sample_receipts() -> list[ReceiptCreate]:
    return [
        ReceiptCreate(
            store="Supermercado Bom Preço",
            cnpj="12.345.678/0001-90",
            purchase_date=date(2026, 12, 2),
            access_key="SEED-NFE-001",
            source="receipt",
            items=[
                ItemCreate(product_name="Arroz Tipo 1 5kg", quantity=1, unit_price=26.90),
                ItemCreate(product_name="Feijão Carioca 1kg", quantity=2, unit_price=7.80),
                ItemCreate(product_name="Leite Integral 1L", quantity=6, unit_price=5.49),
                ItemCreate(product_name="Detergente Neutro", quantity=3, unit_price=2.89),
            ],
        ),
        ReceiptCreate(
            store="Atacadão Central",
            cnpj="98.765.432/0001-10",
            purchase_date=date(2026, 12, 5),
            access_key="SEED-NFE-002",
            source="receipt",
            items=[
                ItemCreate(product_name="Arroz Tipo 1 5kg", quantity=2, unit_price=22.50),
                ItemCreate(product_name="Peito de Frango 1kg", quantity=2, unit_price=18.90),
                ItemCreate(product_name="Café Torrado 500g", quantity=2, unit_price=16.50),
                ItemCreate(product_name="Sabão em Pó 1kg", quantity=1, unit_price=14.90),
            ],
        ),
        ReceiptCreate(
            store="Mercado Bairro",
            cnpj="45.678.901/0001-22",
            purchase_date=date(2026, 12, 8),
            access_key="SEED-NFE-003",
            source="cpf",
            items=[
                ItemCreate(product_name="Banana Prata 1kg", quantity=1.5, unit_price=6.40),
                ItemCreate(product_name="Tomate Italiano 1kg", quantity=1.2, unit_price=8.90),
                ItemCreate(product_name="Pão Francês", quantity=1, unit_price=9.50),
                ItemCreate(product_name="Papel Higiênico 12 rolos", quantity=1, unit_price=21.90),
            ],
        ),
    ]


async def seed_database(db: AsyncSession) -> dict[str, int | str]:
    """Populate the database with the test user and sample purchases idempotently."""
    user = await db.scalar(select(User).where(User.email == SEED_EMAIL))
    if not user:
        user = await register_user(db, email=SEED_EMAIL, password=SEED_PASSWORD)

    created_count = 0
    for receipt in _sample_receipts():
        existing = await db.scalar(
            select(Purchase).where(
                Purchase.user_id == user.id,
                Purchase.access_key == receipt.access_key,
            )
        )
        if not existing:
            await register_purchase(db, receipt, user_id=user.id)
            created_count += 1

    return {"email": user.email, "created_count": created_count}


async def _async_main() -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        result = await seed_database(db)
    print(
        f"Seed finished for {result['email']} "
        f"({result['created_count']} new receipts inserted)."
    )


def main() -> None:
    asyncio.run(_async_main())


if __name__ == "__main__":
    main()
