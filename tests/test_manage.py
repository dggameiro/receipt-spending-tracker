from datetime import date

import pytest

from app.manage import (
    delete_user_by_email,
    list_users_stats,
    reclassify_users,
    reset_user_password,
)
from app.schemas import ItemCreate, ReceiptCreate
from app.services.auth_service import authenticate_user, register_user
from app.services.purchase_service import create_classification_rule, register_purchase


async def test_manage_cli_helpers(db_session):
    user = await register_user(db_session, email="cli@teste.com", password="password-123")
    await register_purchase(
        db_session,
        ReceiptCreate(
            store="Mercado CLI",
            purchase_date=date(2026, 12, 10),
            items=[ItemCreate(product_name="Item Misterioso XYZ", quantity=1, unit_price=10.0)],
        ),
        user_id=user.id,
    )

    stats = await list_users_stats(db_session)
    assert len(stats) == 1
    assert stats[0]["email"] == "cli@teste.com"
    assert stats[0]["purchase_count"] == 1

    # Cria regra e reclassifica pelo helper administrativo
    await create_classification_rule(
        db_session, user_id=user.id, keyword="item misterioso", category_name="Especial"
    )
    summary = await reclassify_users(db_session, email="cli@teste.com", only_others=True)
    assert summary == {"users": 1, "checked_count": 1, "updated_count": 1}

    # Reset de senha
    with pytest.raises(ValueError, match="at least 6"):
        await reset_user_password(db_session, "cli@teste.com", "123")
    assert await reset_user_password(db_session, "cli@teste.com", "new-pass-789") is True
    assert await reset_user_password(db_session, "naoexiste@teste.com", "new-pass-789") is False
    authed = await authenticate_user(db_session, "cli@teste.com", "new-pass-789")
    assert authed.id == user.id

    # Exclusão de usuário
    assert await delete_user_by_email(db_session, "cli@teste.com") is True
    assert await delete_user_by_email(db_session, "cli@teste.com") is False
    assert await list_users_stats(db_session) == []
