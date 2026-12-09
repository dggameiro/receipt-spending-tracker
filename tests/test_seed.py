from sqlalchemy import select

from app.models import User
from app.seed import SEED_EMAIL, seed_database
from app.services.purchase_service import compare_product_prices, list_purchases


def test_seed_database_is_idempotent(db_session):
    first = seed_database(db_session)
    assert first["email"] == SEED_EMAIL
    assert first["created_count"] == 3

    second = seed_database(db_session)
    assert second["created_count"] == 0

    user = db_session.scalar(select(User).where(User.email == SEED_EMAIL))
    assert user is not None
    assert len(list_purchases(db_session, user_id=user.id)) == 3

    comparison = compare_product_prices(db_session, "Arroz", user_id=user.id)
    assert comparison.cheapest_store == "Atacadão Central"
