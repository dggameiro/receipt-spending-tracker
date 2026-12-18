import argparse
import asyncio
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, init_db
from app.models import Purchase, User
from app.seed import SEED_EMAIL, SEED_PASSWORD
from app.services.auth_service import hash_password, register_user
from app.services.purchase_service import import_receipts_batch, reclassify_user_items
from app.services.receipt_key_service import ReceiptLookupService


async def list_users_stats(db: AsyncSession) -> list[dict[str, int | str]]:
    """Return all users with their purchase counts."""
    rows = (
        await db.execute(
            select(User.id, User.email, func.count(Purchase.id))
            .outerjoin(Purchase, Purchase.user_id == User.id)
            .group_by(User.id, User.email)
            .order_by(User.id.asc())
        )
    ).all()
    return [
        {"id": user_id, "email": email, "purchase_count": purchase_count}
        for user_id, email, purchase_count in rows
    ]


async def reset_user_password(db: AsyncSession, email: str, new_password: str) -> bool:
    """Reset a user's password by email."""
    if len(new_password) < 6:
        raise ValueError("New password must have at least 6 characters.")
    user = await db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user:
        return False
    user.password_hash = hash_password(new_password)
    db.add(user)
    await db.commit()
    return True


async def delete_user_by_email(db: AsyncSession, email: str) -> bool:
    """Delete a user and all associated data by email."""
    user = await db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user:
        return False
    await db.delete(user)
    await db.commit()
    return True


async def reclassify_users(
    db: AsyncSession,
    email: str | None = None,
    only_others: bool = True,
) -> dict[str, int]:
    """Reclassify saved items for one user or all users."""
    stmt = select(User)
    if email:
        stmt = stmt.where(User.email == email.strip().lower())
    users = (await db.scalars(stmt)).all()

    total_checked = 0
    total_updated = 0
    for user in users:
        result = await reclassify_user_items(db, user_id=user.id, only_others=only_others)
        total_checked += result.checked_count
        total_updated += result.updated_count

    return {
        "users": len(users),
        "checked_count": total_checked,
        "updated_count": total_updated,
    }


async def import_urls_file(
    db: AsyncSession,
    file_path: Path,
    email: str = SEED_EMAIL,
) -> dict[str, int]:
    """Import NFC-e QR Code URLs from a text file using import_receipts_batch."""
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    urls = [
        line.strip()
        for line in file_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    user = await db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user:
        user = await register_user(db, email=email, password=SEED_PASSWORD)

    result = await import_receipts_batch(
        db,
        keys_or_urls=urls,
        user_id=user.id,
        lookup_service=ReceiptLookupService(),
    )
    return {
        "imported": result.imported_count,
        "skipped": result.skipped_count,
        "failed": result.error_count,
    }


async def _run_command(args: argparse.Namespace) -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        if args.command == "list-users":
            users = await list_users_stats(db)
            if not users:
                print("No users found.")
                return
            for u in users:
                print(f"#{u['id']} | {u['email']} | {u['purchase_count']} purchases")

        elif args.command == "reset-password":
            ok = await reset_user_password(db, email=args.email, new_password=args.new_password)
            print(
                f"Password updated for {args.email}."
                if ok
                else f"User '{args.email}' not found."
            )

        elif args.command == "delete-user":
            ok = await delete_user_by_email(db, email=args.email)
            print(
                f"User '{args.email}' deleted."
                if ok
                else f"User '{args.email}' not found."
            )

        elif args.command == "reclassify":
            summary = await reclassify_users(
                db, email=args.email, only_others=not args.all
            )
            print(
                f"Reclassified across {summary['users']} user(s): "
                f"{summary['updated_count']}/{summary['checked_count']} items updated."
            )

        elif args.command == "import-urls":
            summary = await import_urls_file(
                db, file_path=Path(args.file), email=args.email
            )
            print(
                f"Import finished for {args.email}: "
                f"{summary['imported']} imported, "
                f"{summary['skipped']} skipped, "
                f"{summary['failed']} failed."
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Database management CLI for Receipt Tracker.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list-users", help="List registered users and purchase counts")

    reset_parser = subparsers.add_parser("reset-password", help="Reset a user's password")
    reset_parser.add_argument("email")
    reset_parser.add_argument("new_password")

    delete_parser = subparsers.add_parser("delete-user", help="Delete a user and their data")
    delete_parser.add_argument("email")

    reclassify_parser = subparsers.add_parser(
        "reclassify", help="Re-run classification rules on saved items"
    )
    reclassify_parser.add_argument("--email", default=None, help="Target a single user email")
    reclassify_parser.add_argument(
        "--all", action="store_true", help="Reclassify all items, not only 'Outros'"
    )

    import_parser = subparsers.add_parser(
        "import-urls", help="Import NFC-e QR Code URLs from a .txt file"
    )
    import_parser.add_argument("file", nargs="?", default="data/notas_url.txt")
    import_parser.add_argument("--email", default=SEED_EMAIL)

    args = parser.parse_args()
    asyncio.run(_run_command(args))


if __name__ == "__main__":
    main()
