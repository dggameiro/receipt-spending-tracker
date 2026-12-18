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
    ReceiptBatchItemResult,
    ReceiptBatchResponse,
    ReceiptCreate,
    ReclassifyResponse,
    SpendingByCategory,
    SpendingByDay,
    SpendingByProductType,
    SpendingByStore,
    SpendingSummaryResponse,
    StorePriceComparison,
)
from app.services.classifier import (
    DEFAULT_CATEGORY_KEYWORDS,
    classify_product_details,
    normalize_text,
    suggest_from_history,
)
from app.services.normalizer import clean_product_name, clean_store_name, clean_unit
from app.services.receipt_key_service import ReceiptLookupService, extract_access_key


async def _get_or_create_store(db: AsyncSession, name: str, cnpj: str | None) -> Store:
    cleaned_name = clean_store_name(name)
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
    history_items: list[tuple[str, str, str | None]] | None = None

    for item_in in payload.items:
        cleaned_name = clean_product_name(item_in.product_name)
        cleaned_unit = clean_unit(item_in.unit)
        detected_category, detected_type = classify_product_details(
            cleaned_name, user_rules=user_rules
        )
        if not item_in.category and detected_category == "Outros":
            if history_items is None:
                hist_result = await db.execute(
                    select(PurchaseItem.product_name, Category.name, PurchaseItem.product_type)
                    .join(PurchaseItem.purchase)
                    .join(PurchaseItem.category)
                    .where(
                        Purchase.user_id == user_id,
                        func.lower(Category.name) != "outros",
                    )
                    .limit(500)
                )
                history_items = [
                    (p_name, cat_name, p_type) for p_name, cat_name, p_type in hist_result.all()
                ]
            detected_category, detected_type = suggest_from_history(cleaned_name, history_items)

        category_name = item_in.category or detected_category
        category = await _get_or_create_category(db, category_name)
        total_price = round(item_in.quantity * item_in.unit_price, 2)
        purchase_total += total_price

        item_models.append(
            PurchaseItem(
                category_id=category.id,
                product_name=cleaned_name,
                product_type=detected_type,
                quantity=item_in.quantity,
                unit=cleaned_unit,
                unit_price=item_in.unit_price,
                total_price=total_price,
            )
        )

    discount = round(float(payload.discount), 2)
    final_total = round(max(0.0, purchase_total - discount), 2)

    purchase = Purchase(
        user_id=user_id,
        store_id=store.id,
        purchase_date=payload.purchase_date,
        access_key=payload.access_key,
        source=payload.source,
        discount=discount,
        total=final_total,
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

    day_result = await db.execute(
        select(
            Purchase.purchase_date,
            func.sum(Purchase.total),
            func.count(Purchase.id),
        )
        .where(*filters)
        .group_by(Purchase.purchase_date)
        .order_by(Purchase.purchase_date.asc())
    )

    by_day = [
        SpendingByDay(
            purchase_date=p_date,
            total_spent=round(float(total), 2),
            purchase_count=count,
        )
        for p_date, total, count in day_result.all()
    ]

    type_result = await db.execute(
        select(
            PurchaseItem.product_type,
            Category.name,
            func.sum(PurchaseItem.total_price),
            func.count(PurchaseItem.id),
        )
        .join(PurchaseItem.category)
        .join(PurchaseItem.purchase)
        .where(*filters, PurchaseItem.product_type.is_not(None))
        .group_by(PurchaseItem.product_type, Category.name)
        .order_by(func.sum(PurchaseItem.total_price).desc())
    )

    by_product_type = [
        SpendingByProductType(
            product_type=p_type,
            category=cat_name,
            total_spent=round(float(total), 2),
            item_count=count,
        )
        for p_type, cat_name, total, count in type_result.all()
    ]

    total_purchases = sum(item.purchase_count for item in by_store)
    average_ticket = round(grand_total / total_purchases, 2) if total_purchases > 0 else 0.0

    return SpendingSummaryResponse(
        grand_total=grand_total,
        purchase_count=total_purchases,
        average_ticket=average_ticket,
        by_category=by_category,
        by_store=by_store,
        by_day=by_day,
        by_product_type=by_product_type,
    )


async def compare_product_prices(
    db: AsyncSession,
    product_name: str,
    user_id: int,
) -> ProductComparisonResponse:
    """Compare unit prices of a product across stores grouped by measurement unit."""
    result = await db.execute(
        select(
            Store.name,
            PurchaseItem.unit,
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
        .group_by(Store.id, Store.name, PurchaseItem.unit)
        .order_by(func.avg(PurchaseItem.unit_price).asc())
    )

    results = [
        StorePriceComparison(
            store=store_name,
            unit=unit,
            avg_price=round(float(avg), 2),
            min_price=round(float(min_p), 2),
            max_price=round(float(max_p), 2),
            occurrences=occurrences,
        )
        for store_name, unit, avg, min_p, max_p, occurrences in result.all()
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
        product_type=item.product_type,
        quantity=item.quantity,
        unit=item.unit,
        unit_price=item.unit_price,
        total_price=item.total_price,
        category=category.name,
    )


async def import_receipts_batch(
    db: AsyncSession,
    keys_or_urls: list[str],
    user_id: int,
    lookup_service: ReceiptLookupService,
    simulate: bool = False,
) -> ReceiptBatchResponse:
    """Import a batch of access keys or QR Code URLs without aborting on per-item errors."""
    results: list[ReceiptBatchItemResult] = []
    imported_count = 0
    skipped_count = 0
    error_count = 0

    for raw in keys_or_urls:
        entry = raw.strip()
        if not entry:
            continue
        try:
            access_key = extract_access_key(entry)
            existing = await db.scalar(
                select(Purchase).where(
                    Purchase.user_id == user_id,
                    Purchase.access_key == access_key,
                )
            )
            if existing:
                skipped_count += 1
                results.append(
                    ReceiptBatchItemResult(
                        input=entry,
                        status="skipped",
                        purchase_id=existing.id,
                        detail="Receipt already registered.",
                    )
                )
                continue

            qrcode_url = entry if entry.startswith(("http://", "https://")) else None
            receipt = await lookup_service.lookup(
                access_key=access_key,
                qrcode_url=qrcode_url,
                simulate=simulate,
            )
            purchase = await register_purchase(db, receipt, user_id=user_id)
            imported_count += 1
            results.append(
                ReceiptBatchItemResult(
                    input=entry,
                    status="imported",
                    purchase_id=purchase.id,
                    store=purchase.store.name,
                    total=purchase.total,
                )
            )
        except (ValueError, HTTPException) as exc:
            error_count += 1
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            results.append(
                ReceiptBatchItemResult(
                    input=entry,
                    status="error",
                    detail=detail,
                )
            )

    return ReceiptBatchResponse(
        total_received=len(results),
        imported_count=imported_count,
        skipped_count=skipped_count,
        error_count=error_count,
        results=results,
    )


async def list_items(
    db: AsyncSession,
    user_id: int,
    category: str | None = None,
    product_type: str | None = None,
    product_name: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[ItemResponse]:
    """List user purchase items with optional category, product type, and name filters."""
    stmt = (
        select(PurchaseItem, Category.name)
        .join(PurchaseItem.purchase)
        .join(PurchaseItem.category)
        .where(Purchase.user_id == user_id)
        .order_by(Purchase.purchase_date.desc(), PurchaseItem.id.desc())
    )
    if category:
        stmt = stmt.where(func.lower(Category.name) == category.strip().lower())
    if product_type:
        stmt = stmt.where(func.lower(PurchaseItem.product_type) == product_type.strip().lower())
    if product_name:
        stmt = stmt.where(
            func.lower(PurchaseItem.product_name).contains(product_name.strip().lower())
        )
    stmt = stmt.limit(limit).offset(offset)
    rows = (await db.execute(stmt)).all()
    return [
        ItemResponse(
            id=item.id,
            product_name=item.product_name,
            product_type=item.product_type,
            quantity=item.quantity,
            unit=item.unit,
            unit_price=item.unit_price,
            total_price=item.total_price,
            category=cat_name,
        )
        for item, cat_name in rows
    ]


async def reclassify_user_items(
    db: AsyncSession,
    user_id: int,
    only_others: bool = True,
) -> ReclassifyResponse:
    """Re-run product classification on saved items using user rules and default dictionary."""
    rules_result = await db.execute(
        select(ClassificationRule.keyword, Category.name)
        .join(ClassificationRule.category)
        .where(ClassificationRule.user_id == user_id)
    )
    user_rules = [(keyword, cat_name) for keyword, cat_name in rules_result.all()]

    stmt = (
        select(PurchaseItem, Category.name)
        .join(PurchaseItem.purchase)
        .join(PurchaseItem.category)
        .where(Purchase.user_id == user_id)
    )
    if only_others:
        stmt = stmt.where(func.lower(Category.name) == "outros")

    rows = (await db.execute(stmt)).all()
    updated_count = 0

    for item, current_category in rows:
        target_name, target_type = classify_product_details(
            item.product_name, user_rules=user_rules
        )
        changed = False
        if target_name != current_category:
            category = await _get_or_create_category(db, target_name)
            item.category_id = category.id
            changed = True
        if target_type != item.product_type:
            item.product_type = target_type
            changed = True
        if changed:
            updated_count += 1

    if updated_count > 0:
        await db.commit()

    return ReclassifyResponse(checked_count=len(rows), updated_count=updated_count)
