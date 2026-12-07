import argparse
import asyncio
import getpass
import sys

from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.modules.auth.models import User, UserRole
from app.modules.auth.repositories import UserRepository


async def create_user(name: str, email: str, password: str, role: UserRole, samity_id: int | None) -> None:
    async with SessionLocal() as session:
        repo = UserRepository(session)
        user = User(
            name=name,
            email=email.lower(),
            password_hash=hash_password(password),
            role=role,
            samity_id=samity_id,
        )
        try:
            user = await repo.create(user)
        except IntegrityError:
            sys.exit(f"Error: {email} is already registered.")
        print(f"Created {user.role} #{user.id}: {user.email}")
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Create a superadmin, admin or staff account (public sign-up only makes customers). "
            "Admin and staff need --samity: the id of the samity they work for."
        )
    )
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=[r.value for r in UserRole], default="admin")
    parser.add_argument("--samity", type=int, help="Samity id (required for admin and staff)")
    args = parser.parse_args()
    if args.role in (UserRole.ADMIN, UserRole.STAFF) and args.samity is None:
        sys.exit("Error: admin and staff accounts need --samity <id>.")
    if args.role == UserRole.SUPERADMIN and args.samity is not None:
        sys.exit("Error: a superadmin works across all samities; leave out --samity.")

    password = getpass.getpass("Password (min 8 characters): ")
    if len(password) < 8:
        sys.exit("Error: password must be at least 8 characters.")
    if password != getpass.getpass("Repeat password: "):
        sys.exit("Error: passwords do not match.")

    asyncio.run(create_user(args.name, args.email, password, UserRole(args.role), args.samity))


if __name__ == "__main__":
    main()