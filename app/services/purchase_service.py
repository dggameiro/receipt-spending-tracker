from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models import Category, ClassificationRule, Purchase, PurchaseItem, Store
from app.schemas import (
    ClassificationRuleResponse,
    ClassificationRulesResponse,
    ItemCategoryUpdate,
    ItemResponse,
    ProductComparisonResponse,
    ReceiptCreate,
    SpendingByCategory,
    SpendingByStore,
    SpendingSummaryResponse,
    StorePriceComparison,
)
from app.services.classifier import (
    DEFAULT_CATEGORY_KEYWORDS,
    classify_product,
    normalize_text,
)


async def _get_or_create_store(db: AsyncSession, name: str, cnpj: str | None) -> Store:
    cleaned_name = " ".join(name.strip().split())
    store = await db.scalar(select(Store).where(func.lower(Store.name) == cleaned_name.lower()))
    if store:
        if cnpj and not store.cnpj:
            store.cnpj = cnpj
        return store

    store = Store(name=cleaned_name, cnpj=cnpj)
    db.add(store)
    await db.flush()
    return store


async def _get_or_create_category(db: AsyncSession, name: str) -> Category:
    cleaned_name = " ".join(name.strip().split())
    category = await db.scalar(
        select(Category).where(func.lower(Category.name) == cleaned_name.lower())
    )
    if category:
        return category

    category = Category(name=cleaned_name)
    db.add(category)
    await db.flush()
    return category


async def register_purchase(
    db: AsyncSession,
    payload: ReceiptCreate,
    user_id: int,
) -> Purchase:
    """Register a receipt with classified items and computed total."""
    if payload.access_key:
        existing = await db.scalar(
            select(Purchase).where(
                Purchase.user_id == user_id,
                Purchase.access_key == payload.access_key,
            )
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Receipt with access_key '{payload.access_key}' already registered.",
            )

    store = await _get_or_create_store(db, payload.store, payload.cnpj)
    rules_result = await db.execute(
        select(ClassificationRule.keyword, Category.name)
        .join(ClassificationRule.category)
        .where(ClassificationRule.user_id == user_id)
    )
    user_rules = [(keyword, category_name) for keyword, category_name in rules_result.all()]

    item_models: list[PurchaseItem] = []
    purchase_total = 0.0

    for item_in in payload.items:
        category_name = item_in.category or classify_product(
            item_in.product_name, user_rules=user_rules
        )
        category = await _get_or_create_category(db, category_name)
        total_price = round(item_in.quantity * item_in.unit_price, 2)
        purchase_total += total_price

        item_models.append(
            PurchaseItem(
                category_id=category.id,
                product_name=item_in.product_name.strip(),
                quantity=item_in.quantity,
                unit_price=item_in.unit_price,
                total_price=total_price,
            )
        )

    purchase = Purchase(
        user_id=user_id,
        store_id=store.id,
        purchase_date=payload.purchase_date,
        access_key=payload.access_key,
        source=payload.source,
        total=round(purchase_total, 2),
        items=item_models,
    )
    db.add(purchase)
    await db.commit()
    return await get_purchase(db, purchase.id, user_id=user_id)  # type: ignore[return-value]


async def list_purchases(
    db: AsyncSession,
    user_id: int,
    store: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Purchase]:
    """List user purchases ordered from newest to oldest with pagination."""
    stmt = (
        select(Purchase)
        .options(joinedload(Purchase.store))
        .where(Purchase.user_id == user_id)
        .order_by(Purchase.purchase_date.desc(), Purchase.id.desc())
    )
    if store:
        stmt = stmt.join(Purchase.store).where(func.lower(Store.name).contains(store.lower()))
    stmt = stmt.limit(limit).offset(offset)
    result = await db.scalars(stmt)
    return list(result.all())


async def get_purchase(db: AsyncSession, purchase_id: int, user_id: int) -> Purchase | None:
    """Fetch a single purchase with store and items loaded."""
    stmt = (
        select(Purchase)
        .options(
            joinedload(Purchase.store),
            joinedload(Purchase.items).joinedload(PurchaseItem.category),
        )
        .where(Purchase.id == purchase_id, Purchase.user_id == user_id)
    )
    result = await db.scalars(stmt)
    return result.unique().first()


async def delete_purchase(db: AsyncSession, purchase_id: int, user_id: int) -> bool:
    """Delete a user purchase and its associated items."""
    purchase = await db.scalar(
        select(Purchase).where(Purchase.id == purchase_id, Purchase.user_id == user_id)
    )
    if not purchase:
        return False
    await db.delete(purchase)
    await db.commit()
    return True


async def get_spending_summary(
    db: AsyncSession,
    user_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> SpendingSummaryResponse:
    """Compute spending breakdown by category and by store for a user."""
    filters = [Purchase.user_id == user_id]
    if start_date:
        filters.append(Purchase.purchase_date >= start_date)
    if end_date:
        filters.append(Purchase.purchase_date <= end_date)

    grand_total = (
        await db.scalar(select(func.coalesce(func.sum(Purchase.total), 0.0)).where(*filters))
        or 0.0
    )
    grand_total = round(float(grand_total), 2)

    category_result = await db.execute(
        select(
            Category.name,
            func.sum(PurchaseItem.total_price),
            func.count(PurchaseItem.id),
        )
        .join(PurchaseItem.category)
        .join(PurchaseItem.purchase)
        .where(*filters)
        .group_by(Category.id, Category.name)
        .order_by(func.sum(PurchaseItem.total_price).desc())
    )

    by_category = [
        SpendingByCategory(
            category=name,
            total_spent=round(float(total), 2),
            percentage=round((float(total) / grand_total) * 100, 2) if grand_total > 0 else 0.0,
            item_count=count,
        )
        for name, total, count in category_result.all()
    ]

    store_result = await db.execute(
        select(
            Store.name,
            func.sum(Purchase.total),
            func.count(Purchase.id),
        )
        .join(Purchase.store)
        .where(*filters)
        .group_by(Store.id, Store.name)
        .order_by(func.sum(Purchase.total).desc())
    )

    by_store = [
        SpendingByStore(
            store=name,
            total_spent=round(float(total), 2),
            purchase_count=count,
        )
        for name, total, count in store_result.all()
    ]

    return SpendingSummaryResponse(
        grand_total=grand_total,
        by_category=by_category,
        by_store=by_store,
    )


async def compare_product_prices(
    db: AsyncSession,
    product_name: str,
    user_id: int,
) -> ProductComparisonResponse:
    """Compare unit prices of a product across stores."""
    result = await db.execute(
        select(
            Store.name,
            func.avg(PurchaseItem.unit_price),
            func.min(PurchaseItem.unit_price),
            func.max(PurchaseItem.unit_price),
            func.count(PurchaseItem.id),
        )
        .join(PurchaseItem.purchase)
        .join(Purchase.store)
        .where(
            Purchase.user_id == user_id,
            func.lower(PurchaseItem.product_name).contains(product_name.strip().lower()),
        )
        .group_by(Store.id, Store.name)
        .order_by(func.avg(PurchaseItem.unit_price).asc())
    )

    results = [
        StorePriceComparison(
            store=store_name,
            avg_price=round(float(avg), 2),
            min_price=round(float(min_p), 2),
            max_price=round(float(max_p), 2),
            occurrences=occurrences,
        )
        for store_name, avg, min_p, max_p, occurrences in result.all()
    ]

    return ProductComparisonResponse(
        search_term=product_name,
        cheapest_store=results[0].store if results else None,
        results=results,
    )


async def list_classification_rules(
    db: AsyncSession,
    user_id: int,
) -> ClassificationRulesResponse:
    """Return user-defined classification rules alongside default categories."""
    result = await db.execute(
        select(ClassificationRule.id, ClassificationRule.keyword, Category.name)
        .join(ClassificationRule.category)
        .where(ClassificationRule.user_id == user_id)
        .order_by(ClassificationRule.keyword.asc())
    )

    custom = [
        ClassificationRuleResponse(id=rule_id, keyword=keyword, category=category_name)
        for rule_id, keyword, category_name in result.all()
    ]
    defaults = {cat: list(keywords) for cat, keywords in DEFAULT_CATEGORY_KEYWORDS.items()}
    return ClassificationRulesResponse(custom=custom, defaults=defaults)


async def create_classification_rule(
    db: AsyncSession,
    user_id: int,
    keyword: str,
    category_name: str,
) -> ClassificationRuleResponse:
    """Create a custom keyword -> category classification rule for a user."""
    normalized_keyword = normalize_text(keyword)
    if len(normalized_keyword) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Keyword must have at least 2 valid characters.",
        )

    existing = await db.scalar(
        select(ClassificationRule).where(
            ClassificationRule.user_id == user_id,
            ClassificationRule.keyword == normalized_keyword,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Rule for '{normalized_keyword}' already exists.",
        )

    category = await _get_or_create_category(db, category_name)
    rule = ClassificationRule(
        user_id=user_id,
        category_id=category.id,
        keyword=normalized_keyword,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return ClassificationRuleResponse(
        id=rule.id,
        keyword=rule.keyword,
        category=category.name,
    )


async def delete_classification_rule(db: AsyncSession, rule_id: int, user_id: int) -> bool:
    """Delete a user's custom classification rule."""
    rule = await db.scalar(
        select(ClassificationRule).where(
            ClassificationRule.id == rule_id,
            ClassificationRule.user_id == user_id,
        )
    )
    if not rule:
        return False
    await db.delete(rule)
    await db.commit()
    return True


async def update_item_category(
    db: AsyncSession,
    item_id: int,
    user_id: int,
    payload: ItemCategoryUpdate,
) -> ItemResponse | None:
    """Reclassify an existing purchase item and optionally save a user rule."""
    item = await db.scalar(
        select(PurchaseItem)
        .join(PurchaseItem.purchase)
        .where(PurchaseItem.id == item_id, Purchase.user_id == user_id)
    )
    if not item:
        return None

    category = await _get_or_create_category(db, payload.category)
    item.category_id = category.id

    if payload.save_rule:
        raw_keyword = payload.keyword or item.product_name
        normalized_keyword = normalize_text(raw_keyword)
        if len(normalized_keyword) >= 2:
            existing_rule = await db.scalar(
                select(ClassificationRule).where(
                    ClassificationRule.user_id == user_id,
                    ClassificationRule.keyword == normalized_keyword,
                )
            )
            if existing_rule:
                existing_rule.category_id = category.id
            else:
                db.add(
                    ClassificationRule(
                        user_id=user_id,
                        category_id=category.id,
                        keyword=normalized_keyword,
                    )
                )

    await db.commit()
    await db.refresh(item)
    return ItemResponse(
        id=item.id,
        product_name=item.product_name,
        quantity=item.quantity,
        unit_price=item.unit_price,
        total_price=item.total_price,
        category=category.name,
    )
