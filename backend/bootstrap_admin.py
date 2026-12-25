"""Create the initial administrator interactively, once, on the app host."""
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from sqlalchemy import func, select

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from .auth import normalize_username, password_hasher  # noqa: E402
from .database import Base, SessionLocal, engine  # noqa: E402
from .models import User  # noqa: E402


def main():
    username = normalize_username(input("Administrator username: "))
    password = getpass("Temporary password (at least 12 characters): ")
    confirmation = getpass("Confirm temporary password: ")
    if len(password) < 12 or len(password) > 1024 or password != confirmation:
        raise SystemExit("Passwords must match and be 12–1024 characters.")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)):
            raise SystemExit("An account already exists; bootstrap is only available for a new installation.")
        db.add(User(id=str(uuid4()), username=username, password_hash=password_hasher.hash(password), role="admin", active=True, must_change_password=True, failed_attempts=0))
        db.commit()
    print("Administrator created. Sign in and change the temporary password.")


if __name__ == "__main__":
    main()
