"""
Migration 007_add_storage_item_planned against a database created with the
schema as it was *before* the planned column existed.
"""
import os
import re
import sqlite3

import db.migrations
from core.config import BASE_DIR

SCHEMA = os.path.join(BASE_DIR, "db", "schema.sql")
PRE_007 = [
    "001_add_user_profile_image",
    "002_add_recipe_calories",
    "003_add_recipe_calories_unit",
    "004_rename_hh_admin_to_owner",
    "005_add_user_token_version",
    "006_add_invite_expires_at",
]


def _old_schema_sql():
    with open(SCHEMA, encoding="utf-8") as f:
        sql = f.read()
    old, n = re.subn(r"^\s*planned\s+BOOLEAN DEFAULT FALSE,\s*\n", "", sql, flags=re.M)
    assert n == 1, "could not strip the planned column from schema.sql"
    return old


def _build_old_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(_old_schema_sql())
    conn.execute("""
        CREATE TABLE _migrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            applied_at TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.executemany("INSERT INTO _migrations (name) VALUES (?)", [(m,) for m in PRE_007])
    conn.execute("INSERT INTO users (id, username, password_hash, display_name) VALUES (1, 'old', 'x', 'Old')")
    conn.execute("INSERT INTO households (id, name, invite_code, created_by) VALUES (1, 'Old home', 'code1', 1)")
    conn.execute("INSERT INTO household_members (household_id, user_id, role) VALUES (1, 1, 'owner')")
    conn.execute("INSERT INTO storage_locations (id, household_id, name) VALUES (1, 1, 'Pantry')")
    conn.executemany(
        "INSERT INTO storage_items (household_id, location_id, name, quantity, added_by) VALUES (1, 1, ?, ?, 1)",
        [("Flour", 2), ("Sugar", 0)],
    )
    conn.commit()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(storage_items)")]
    conn.close()
    assert "planned" not in cols
    return path


def _columns(path):
    conn = sqlite3.connect(path)
    try:
        return {r[1]: r for r in conn.execute("PRAGMA table_info(storage_items)")}
    finally:
        conn.close()


def test_init_db_adds_planned_column_to_old_db(db_path):
    _build_old_db(db_path)
    db.migrations.init_db()

    cols = _columns(db_path)
    assert "planned" in cols

    conn = sqlite3.connect(db_path)
    try:
        applied = {r[0] for r in conn.execute("SELECT name FROM _migrations")}
        rows = conn.execute("SELECT name, planned FROM storage_items ORDER BY id").fetchall()
    finally:
        conn.close()
    assert "007_add_storage_item_planned" in applied
    # ALTER TABLE ... DEFAULT FALSE back-fills existing rows with 0, not NULL
    assert rows == [("Flour", 0), ("Sugar", 0)]


def test_init_db_is_idempotent(db_path):
    _build_old_db(db_path)
    db.migrations.init_db()
    db.migrations.init_db()   # second run must not fail or duplicate the column
    assert list(_columns(db_path)).count("planned") == 1


def test_old_rows_come_back_planned_false_via_api(db_path):
    from app import create_app
    from core.security import make_token

    _build_old_db(db_path)
    db.migrations.init_db()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    user = conn.execute("SELECT * FROM users WHERE id = 1").fetchone()
    conn.close()

    client = create_app().test_client()
    h = {"Authorization": f"Bearer {make_token(user)}"}
    r = client.get("/api/households/1/storage/items", headers=h)
    assert r.status_code == 200
    items = r.get_json()
    assert [i["name"] for i in items] == ["Flour", "Sugar"]
    assert all(i["planned"] is False for i in items)

    # ...and the migrated column is writable through the API
    iid = items[0]["id"]
    r = client.patch(f"/api/storage/items/{iid}", json={"planned": True}, headers=h)
    assert r.status_code == 200 and r.get_json()["planned"] is True


def test_fresh_db_has_planned_from_schema(db_path):
    """On a brand-new DB the column comes from schema.sql; 007 is then recorded as applied (see test_security_misc)."""
    db.migrations.init_db()
    assert "planned" in _columns(db_path)
