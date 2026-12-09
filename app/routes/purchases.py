from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Purchase, User
from app.schemas import (
    ItemResponse,
    ProductComparisonResponse,
    PurchaseDetailResponse,
    PurchaseResponse,
    ReceiptCreate,
    ReceiptKeyImport,
    ReceiptTextImport,
    SpendingSummaryResponse,
)
from app.services import purchase_service
from app.services.auth_service import get_current_user
from app.services.qrcode_service import decode_qrcode_image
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
        total=purchase.total,
        items=[
            ItemResponse(
                id=item.id,
                product_name=item.product_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                total_price=item.total_price,
                category=item.category.name,
            )
            for item in purchase.items
        ],
    )


@router.post("/receipts", response_model=PurchaseDetailResponse, status_code=status.HTTP_201_CREATED)
def create_receipt(
    payload: ReceiptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Register a structured receipt and classify its items automatically."""
    purchase = purchase_service.register_purchase(db, payload, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-text",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_receipt_text(
    payload: ReceiptTextImport,
    db: Session = Depends(get_db),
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

    purchase = purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-qrcode-image",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_receipt_qrcode_image(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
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
        receipt = lookup_service.lookup(access_key=access_key, qrcode_url=qrcode_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    purchase = purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-key",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_receipt_key(
    payload: ReceiptKeyImport,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lookup_service: ReceiptLookupService = Depends(get_receipt_lookup_service),
):
    """Import a receipt from a 44-digit access key or NFC-e QR Code URL."""
    try:
        access_key = extract_access_key(payload.key_or_url)
        raw = payload.key_or_url.strip()
        qrcode_url = raw if raw.startswith(("http://", "https://")) else None
        receipt = lookup_service.lookup(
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

    purchase = purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.post(
    "/receipts/import-qrcode-image",
    response_model=PurchaseDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_receipt_qrcode_image(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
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
        receipt = lookup_service.lookup(access_key=access_key, qrcode_url=qrcode_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    purchase = purchase_service.register_purchase(db, receipt, user_id=current_user.id)
    return _to_purchase_detail_response(purchase)


@router.get("/purchases", response_model=list[PurchaseResponse])
def list_purchases(
    store: str | None = Query(default=None, description="Filter by store name"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List user purchases with optional store filter."""
    purchases = purchase_service.list_purchases(db, user_id=current_user.id, store=store)
    return [_to_purchase_response(p) for p in purchases]


@router.get("/purchases/{purchase_id}", response_model=PurchaseDetailResponse)
def get_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return details and items for a specific purchase."""
    purchase = purchase_service.get_purchase(db, purchase_id, user_id=current_user.id)
    if not purchase:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found.")
    return _to_purchase_detail_response(purchase)


@router.delete("/purchases/{purchase_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a purchase and its associated items."""
    deleted = purchase_service.delete_purchase(db, purchase_id, user_id=current_user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found.")


@router.get("/spending/summary", response_model=SpendingSummaryResponse)
def spending_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return spending breakdown by category and by store."""
    return purchase_service.get_spending_summary(
        db, user_id=current_user.id, start_date=start_date, end_date=end_date
    )


@router.get("/products/comparison", response_model=ProductComparisonResponse)
def compare_product_prices(
    name: str = Query(..., min_length=1, description="Product name or partial match"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compare unit prices of a product across stores."""
    return purchase_service.compare_product_prices(
        db, product_name=name, user_id=current_user.id
    )
