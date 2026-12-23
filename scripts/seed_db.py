"""
Module 8 Database Setup & Seeding Script.
Creates MongoDB collections, schema validators, indexes, and seeds Mumbai/Pune/Nashik.
Optionally creates the initial admin account from env vars or interactive getpass prompt
(never hardcodes default admin credentials).

Usage:
    .venv\\Scripts\\python.exe scripts\\seed_db.py
    .venv\\Scripts\\python.exe scripts\\seed_db.py --create-admin
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app import create_app  # noqa: E402
from app.db.schema import (  # noqa: E402
    create_admin_user,
    ensure_collections_and_indexes,
    seed_default_cities,
)
from app.extensions import close_mongo, get_db  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize CivicPulse MongoDB schema and seed data.")
    parser.add_argument(
        "--create-admin",
        action="store_true",
        help="Create an initial admin account using env vars or interactive terminal prompts.",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        db = get_db()
        existing_collections = set(db.list_collection_names())

        if args.create_admin and "users" in existing_collections:
            print(
                f"[OK] Using existing 'users' collection in '{db.name}' "
                "(existing schema and data preserved)."
            )
        else:
            schema_info = ensure_collections_and_indexes(db)
            new_cities = seed_default_cities(db)
            print(f"[OK] Database '{db.name}' schema and indexes verified.")
            print(f"     Collections: {', '.join(schema_info['collections'])}")
            print(f"     Cities seeded (new): {new_cities}")

        if args.create_admin:
            admin_name = os.getenv("CIVICPULSE_ADMIN_NAME", "").strip()
            admin_email = os.getenv("CIVICPULSE_ADMIN_EMAIL", "").strip()
            admin_password = os.getenv("CIVICPULSE_ADMIN_PASSWORD", "")
            admin_city = os.getenv("CIVICPULSE_ADMIN_CITY", "Mumbai").strip() or "Mumbai"

            if not admin_name:
                admin_name = input("Admin Full Name: ").strip()
            if not admin_email:
                admin_email = input("Admin Email: ").strip()
            if not admin_password:
                admin_password = getpass.getpass("Admin Password (min 8 chars, letter + digit): ")

            try:
                created = create_admin_user(db, admin_name, admin_email, admin_password, admin_city)
                print(f"[OK] Admin user created: {created['email']} (city: {created['city']})")
            except ValueError as exc:
                print(f"[INFO] Admin creation skipped or invalid: {exc}")
                close_mongo()
                return 1

    close_mongo()
    return 0


if __name__ == "__main__":
    sys.exit(main())
