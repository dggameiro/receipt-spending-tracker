from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import (
    ClassificationRuleCreate,
    ClassificationRuleResponse,
    ClassificationRulesResponse,
)
from app.services import purchase_service
from app.services.auth_service import get_current_user

router = APIRouter(prefix="/classification-rules", tags=["Classification Rules"])


@router.get("", response_model=ClassificationRulesResponse)
def list_rules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List user custom rules alongside default category keywords."""
    return purchase_service.list_classification_rules(db, user_id=current_user.id)


@router.post("", response_model=ClassificationRuleResponse, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: ClassificationRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a custom keyword -> category rule for the authenticated user."""
    return purchase_service.create_classification_rule(
        db,
        user_id=current_user.id,
        keyword=payload.keyword,
        category_name=payload.category,
    )


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a user custom classification rule."""
    deleted = purchase_service.delete_classification_rule(
        db, rule_id=rule_id, user_id=current_user.id
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classification rule not found.",
        )
