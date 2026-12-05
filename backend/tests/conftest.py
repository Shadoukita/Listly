"""
Shared pytest fixtures for the Listly backend.

Every test gets its own throw-away SQLite file under pytest's tmp_path. The
production database (backend/database.db) is never opened: the DATABASE env
var is pointed at a temp file before any app module is imported, and each
test then re-points every module-level DATABASE reference at its own file.
"""
import os
import sqlite3
import sys
import tempfile

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB     = os.path.abspath(os.path.join(BACKEND_DIR, "database.db"))

# Must happen before core.config is imported anywhere (it reads both at import).
os.environ["SECRET_KEY"] = "test-secret-key-" + "x" * 48
os.environ["DATABASE"]   = os.path.join(tempfile.mkdtemp(prefix="listly-tests-"), "bootstrap.db")

if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import core.config            # noqa: E402
import db.migrations          # noqa: E402
import db.session             # noqa: E402
from app import create_app    # noqa: E402
from core.security import make_token  # noqa: E402

assert os.path.abspath(core.config.DATABASE) != REAL_DB, "refusing to run against the real database"

# Every module that bound `DATABASE` at import time via `from core.config import DATABASE`.
_DB_MODULES = ["core.config", "db.migrations", "db.session", "api.auth.status", "api.invites.check"]


def point_app_at(monkeypatch, path):
    """Re-point every module-level DATABASE reference at `path`."""
    assert os.path.abspath(path) != REAL_DB
    for name in _DB_MODULES:
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "DATABASE"):
            monkeypatch.setattr(mod, "DATABASE", str(path))


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    point_app_at(monkeypatch, path)
    return path


@pytest.fixture
def app(db_path):
    db.migrations.init_db()
    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def raw_db(db_path):
    """Direct sqlite connection to the test DB, for setup and assertions."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


class Api:
    """Thin wrapper around the test client that injects a Bearer token."""

    def __init__(self, client, token):
        self.client = client
        self.token  = token

    def _h(self):
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, url):            return self.client.get(url, headers=self._h())
    def post(self, url, json=None):  return self.client.post(url, json=json, headers=self._h())
    def patch(self, url, json=None): return self.client.patch(url, json=json, headers=self._h())
    def put(self, url, json=None):   return self.client.put(url, json=json, headers=self._h())
    def delete(self, url):         return self.client.delete(url, headers=self._h())


@pytest.fixture
def make_user(client, raw_db):
    """
    Factory: create a user directly in the DB (there is no public register
    endpoint — accounts come from /setup or invites) and return an Api bound
    to a freshly issued JWT. The password hash is a dummy; these users never
    log in through /api/login.
    """
    def _make(username, role="member"):
        cur = raw_db.execute(
            "INSERT INTO users (username, password_hash, role, display_name) VALUES (?, 'x', ?, ?)",
            (username, role, username.title()),
        )
        raw_db.commit()
        user = raw_db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        api = Api(client, make_token(user))
        api.user_id = user["id"]
        return api
    return _make


@pytest.fixture
def make_household(raw_db):
    """Factory: owner creates a household via the API; returns its id."""
    def _make(owner_api, name="Home"):
        r = owner_api.post("/api/households", json={"name": name})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["id"]
    return _make


@pytest.fixture
def add_member(raw_db):
    """Factory: add a user to a household with the given household role."""
    def _add(hid, api, role="member"):
        raw_db.execute(
            "INSERT INTO household_members (household_id, user_id, role) VALUES (?, ?, ?)",
            (hid, api.user_id, role),
        )
        raw_db.commit()
    return _add


@pytest.fixture
def home(make_user, make_household):
    """An owner with a household and one storage location ("Fridge")."""
    owner = make_user("owner")
    hid   = make_household(owner)
    r = owner.post(f"/api/households/{hid}/storage/locations", json={"name": "Fridge"})
    assert r.status_code == 201, r.get_json()
    return {"owner": owner, "hid": hid, "loc": r.get_json()["id"]}


@pytest.fixture
def assets_dir(tmp_path, monkeypatch):
    """
    A throw-away ASSETS_DIR (with recipes/ and users/) plus a canary file one
    level *above* recipes/, where a traversal like "recipes/../canary.txt"
    would land. Every module that bound ASSETS_DIR at import is re-pointed.
    """
    root = tmp_path / "assets"
    (root / "recipes").mkdir(parents=True)
    (root / "users").mkdir()
    (root / "canary.txt").write_text("do not delete")
    (tmp_path / "database.db").write_text("fake db next to assets")  # target of ../../database.db
    for name in ["core.config", "api.recipes.delete", "api.uploads.upload", "app"]:
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "ASSETS_DIR"):
            monkeypatch.setattr(mod, "ASSETS_DIR", str(root))
    return root


@pytest.fixture
def fast_hash(monkeypatch):
    """Cheap PBKDF2 for tests that log in for real (600k iterations is ~0.5 s each)."""
    import core.security
    import core.ratelimit
    monkeypatch.setattr(core.security, "_ITERATIONS", 1000)
    monkeypatch.setattr(core.ratelimit, "_dummy_hash", None)


def t_en(key):
    """The English message the API returns for an i18n key (no Accept-Language sent)."""
    from lang.lang_config import _load
    return _load("en_US")[key]


def create_item(api, hid, loc, **fields):
    body = {"name": "Milk", "location_id": loc, **fields}
    return api.post(f"/api/households/{hid}/storage/items", json=body)
