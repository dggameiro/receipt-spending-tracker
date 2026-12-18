from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Purchase, User
from app.schemas import (
    ItemCategoryUpdate,
    ItemResponse,
    ProductComparisonResponse,
    PurchaseDetailResponse,
    PurchaseResponse,
    ReceiptBatchImport,
    ReceiptBatchResponse,
    ReceiptCreate,
    ReceiptKeyImport,
    ReceiptTextImport,
    ReclassifyResponse,
    SpendingSummaryResponse,
)
from app.services import purchase_service
from app.services.auth_service import get_current_user
from app.services.qrcode_service import decode_qrcode_image
from app.services.rate_limiter import rate_limit
from app.services.receipt_key_service import (
    ReceiptLookupService,
    extract_access_key,
    get_receipt_lookup_service,
)
from app.services.receipt_parser import parse_receipt_text

_MAX_QRCODE_IMAGE_BYTES = 10 * 1024 * 1024

router = APIRouter(tags=["Receipts & Spending"])


def _to_purchase_response(purchase: Purchase) -> PurchaseResponse:
    return PurchaseResponse(
        id=purchase.id,
        store=purchase.store.name,
        cnpj=purchase.store.cnpj,
        purchase_date=purchase.purchase_date,
        access_key=purchase.access_key,
        source=purchase.source,
        discount=purchase.discount,
        total=purchase.total,
    )


def _to_purchase_detail_response(purchase: Purchase) -> PurchaseDetailResponse:
    return PurchaseDetailResponse(
        id=purchase.id,
        store=purchase.store.name,
        cnpj=purchase.store.cnpj,
        purchase_date=purchase.purchase_date,
        access_key=purchase.access_key,
        source=purchase.source,
        discount=purchase.discount,
        total=purchase.total,
        items=[
            ItemResponse(
                id=item.id,
                product_name=item.product_name,
                product_type=item.product_type,
                quantity=item.quantity,
                unit=item.unit,
                unit_price=item.unit_price,
                total_price=item.total_price,
                category=item.category.name,
            )
            for item in purchase.items
        ],
    )


@router.post("/receipts", response_model=PurchaseDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_receipt(
    payload: ReceiptCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Register a structured receipt and classify its items automatically."""
    purchase = await purchase_service.register_purchase(db, payload, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-text",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_receipt_text(
    payload: ReceiptTextImport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Parse raw receipt text, classify items, and persist the purchase."""
    try:
        receipt = parse_receipt_text(
            text=payload.text,
            source=payload.source,
            access_key=payload.access_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    purchase = await purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-batch",
    response_model=ReceiptBatchResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def import_receipts_batch(
    payload: ReceiptBatchImport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Import up to 50 access keys or NFC-e QR Code URLs in a single request."""
    return await purchase_service.import_receipts_batch(
        db,
        keys_or_urls=payload.keys_or_urls,
        user_id=current_user.id,
        lookup_service=lookup_service,
        simulate=payload.simulate,
    )


@router.post(
    "/receipts/import-key",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_receipt_key(
    payload: ReceiptKeyImport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Import a receipt from a 44-digit access key or NFC-e QR Code URL."""
    try:
        access_key = extract_access_key(payload.key_or_url)
        raw = payload.key_or_url.strip()
        qrcode_url = raw if raw.startswith(("http://", "https://")) else None
        receipt = await lookup_service.lookup(
            access_key=access_key,
            qrcode_url=qrcode_url,
            manual_items=payload.items,
            store_name=payload.store,
            simulate=payload.simulate,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    purchase = await purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-batch",
    response_model=ReceiptBatchResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def import_receipts_batch(
    payload: ReceiptBatchImport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Import up to 50 access keys or NFC-e QR Code URLs in a single request."""
    return await purchase_service.import_receipts_batch(
        db,
        keys_or_urls=payload.keys_or_urls,
        user_id=current_user.id,
        lookup_service=lookup_service,
        simulate=payload.simulate,
    )


@router.post(
    "/receipts/import-qrcode-image",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(max_requests=20, window_seconds=60))],
)
async def import_receipt_qrcode_image(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Decode an NFC-e QR Code from an uploaded image, fetch receipt data, and save it."""
    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file must be an image.",
        )

    image_bytes = await file.read()
    if len(image_bytes) > _MAX_QRCODE_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Image exceeds the 10 MB size limit.",
        )

    try:
        decoded_text = decode_qrcode_image(image_bytes)
        access_key = extract_access_key(decoded_text)
        qrcode_url = decoded_text if decoded_text.startswith(("http://", "https://")) else None
        receipt = await lookup_service.lookup(access_key=access_key, qrcode_url=qrcode_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    purchase = await purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-batch",
    response_model=ReceiptBatchResponse,
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def import_receipts_batch(
    payload: ReceiptBatchImport,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Import up to 50 access keys or NFC-e QR Code URLs in a single request."""
    return await purchase_service.import_receipts_batch(
        db,
        keys_or_urls=payload.keys_or_urls,
        user_id=current_user.id,
        lookup_service=lookup_service,
        simulate=payload.simulate,
    )


@router.get("/purchases", response_model=list[PurchaseResponse])
async def list_purchases(
    store: str | None = Query(default=None, description="Filter by store name"),
    limit: int = Query(default=50, ge=1, le=200, description="Max purchases to return"),
    offset: int = Query(default=0, ge=0, description="Number of purchases to skip"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List user purchases with optional store filter and pagination."""
    purchases = await purchase_service.list_purchases(
        db, user_id=current_user.id, store=store, limit=limit, offset=offset
    )
    return [_to_purchase_response(p) for p in purchases]


@router.get("/purchases/{purchase_id}", response_model=PurchaseDetailResponse)
async def get_purchase(
    purchase_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return details and items for a specific purchase."""
    purchase = await purchase_service.get_purchase(db, purchase_id, user_id=current_user.id)
    if not purchase:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found.")
    return _to_purchase_detail_response(purchase)


@router.delete("/purchases/{purchase_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_purchase(
    purchase_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a purchase and its associated items."""
    deleted = await purchase_service.delete_purchase(db, purchase_id, user_id=current_user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found.")


@router.get("/items", response_model=list[ItemResponse])
async def list_items(
    category: str | None = Query(default=None, description="Filter by category name"),
    product_type: str | None = Query(default=None, description="Filter by product type"),
    product_name: str | None = Query(default=None, description="Filter by product name"),
    limit: int = Query(default=100, ge=1, le=500, description="Max items to return"),
    offset: int = Query(default=0, ge=0, description="Number of items to skip"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List user purchase items with optional category, product type, and name filters."""
    return await purchase_service.list_items(
        db,
        user_id=current_user.id,
        category=category,
        product_type=product_type,
        product_name=product_name,
        limit=limit,
        offset=offset,
    )


@router.post("/purchases/reclassify", response_model=ReclassifyResponse)
async def reclassify_purchases(
    only_others: bool = Query(
        default=True,
        description="When true, reclassify only items currently in 'Outros'",
    ),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Re-run automatic classification on saved items for the authenticated user."""
    return await purchase_service.reclassify_user_items(
        db, user_id=current_user.id, only_others=only_others
    )


@router.patch("/items/{item_id}", response_model=ItemResponse)
async def update_item_category(
    item_id: int,
    payload: ItemCategoryUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Reclassify an existing purchase item and optionally save a user rule."""
    updated = await purchase_service.update_item_category(
        db, item_id=item_id, user_id=current_user.id, payload=payload
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    return updated


@router.get("/spending/summary", response_model=SpendingSummaryResponse)
async def spending_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return spending breakdown by category and by store."""
    return await purchase_service.get_spending_summary(
        db, user_id=current_user.id, start_date=start_date, end_date=end_date
    )


@router.get("/products/comparison", response_model=ProductComparisonResponse)
async def compare_product_prices(
    name: str = Query(..., min_length=1, description="Product name or partial match"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compare unit prices of a product across stores."""
    return await purchase_service.compare_product_prices(
        db, product_name=name, user_id=current_user.id
    )
