from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """Authenticated user owning purchases and classification rules."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)

    purchases: Mapped[list["Purchase"]] = relationship(
        "Purchase",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    classification_rules: Mapped[list["ClassificationRule"]] = relationship(
        "ClassificationRule",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Store(Base):
    """Commercial establishment where a purchase was made."""

    __tablename__ = "stores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    cnpj: Mapped[str | None] = mapped_column(String(18), nullable=True)

    purchases: Mapped[list["Purchase"]] = relationship("Purchase", back_populates="store")


class Category(Base):
    """Spending category used to classify receipt items."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)

    items: Mapped[list["PurchaseItem"]] = relationship("PurchaseItem", back_populates="category")


class Purchase(Base):
    """Receipt or purchase record."""

    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("user_id", "access_key", name="uq_user_access_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), nullable=False)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    access_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="receipt")
    discount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total: Mapped[float] = mapped_column(Float, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="purchases")
    store: Mapped["Store"] = relationship("Store", back_populates="purchases")
    items: Mapped[list["PurchaseItem"]] = relationship(
        "PurchaseItem",
        back_populates="purchase",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PurchaseItem(Base):
    """Individual item belonging to a purchase."""

    __tablename__ = "purchase_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_id: Mapped[int] = mapped_column(
        ForeignKey("purchases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    product_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    product_type: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="UN")
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    total_price: Mapped[float] = mapped_column(Float, nullable=False)

    purchase: Mapped["Purchase"] = relationship("Purchase", back_populates="items")
    category: Mapped["Category"] = relationship("Category", back_populates="items")


class ClassificationRule(Base):
    """Custom keyword -> category rule scoped to a user."""

    __tablename__ = "classification_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "keyword", name="uq_user_keyword"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    keyword: Mapped[str] = mapped_column(String(100), nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="classification_rules")
    category: Mapped["Category"] = relationship("Category")
