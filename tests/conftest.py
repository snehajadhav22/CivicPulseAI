"""
Pytest fixtures for Phase 3 backend and MongoDB tests.
Strictly isolated to 'civicpulse_test_db' — never modifies 'civicpulse_db'.
"""

import sys
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app  # noqa: E402
from app.db.schema import ensure_collections_and_indexes, seed_default_cities  # noqa: E402
from app.extensions import close_mongo, get_db  # noqa: E402


@pytest.fixture(scope="session")
def test_app():
    """Create a Flask app configured exclusively for isolated testing."""
    app = create_app("testing")
    with app.app_context():
        db = get_db()
        assert db.name == "civicpulse_test_db"
        assert db.name != "civicpulse_db"
        ensure_collections_and_indexes(db)
        seed_default_cities(db)
    yield app
    with app.app_context():
        db = get_db()
        assert db.name == "civicpulse_test_db"
        for coll_name in db.list_collection_names():
            db.drop_collection(coll_name)
    close_mongo()


@pytest.fixture()
def test_db(test_app):
    """Provide a clean civicpulse_test_db handle for each test."""
    with test_app.app_context():
        db = get_db()
        assert db.name == "civicpulse_test_db"
        for coll_name in ["users", "complaints", "admin_activity_logs", "duplicate_suggestions", "counters"]:
            if coll_name in db.list_collection_names():
                db[coll_name].delete_many({})
        seed_default_cities(db)
        yield db
