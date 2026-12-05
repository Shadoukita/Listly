"""
Login throttling (fix #4) and non-string credentials (fix #10) on /login,
/setup and /invite/<token>/register.
"""
import secrets

import pytest

from conftest import t_en

A = {"REMOTE_ADDR": "203.0.113.1"}
B = {"REMOTE_ADDR": "198.51.100.7"}


@pytest.fixture
def real_user(fast_hash, raw_db):
    from core.security import hash_pw
    raw_db.execute(
        "INSERT INTO users (username, password_hash, role, display_name) VALUES ('alice', ?, 'admin', 'Alice')",
        (hash_pw("correct-horse"),),
    )
    raw_db.commit()
    return "alice", "correct-horse"


def login(client, username, password, env):
    return client.post("/api/login", json={"username": username, "password": password}, environ_base=env)


def test_eight_failures_from_ip_a_do_not_lock_out_ip_b(client, real_user):
    user, pw = real_user
    for _ in range(8):
        assert login(client, user, "wrong", A).status_code == 401

    r = login(client, user, pw, B)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["token"]


def test_ip_a_is_locked_after_eight_failures(client, real_user):
    user, pw = real_user
    for _ in range(8):
        login(client, user, "wrong", A)
    r = login(client, user, pw, A)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0
    assert r.get_json()["error"] == t_en("error.too_many_attempts")


def test_seven_failures_do_not_lock(client, real_user):
    user, pw = real_user
    for _ in range(7):
        login(client, user, "wrong", A)
    assert login(client, user, pw, A).status_code == 200


def test_username_key_is_case_insensitive(client, real_user):
    user, pw = real_user
    for i in range(8):
        login(client, user.upper() if i % 2 else user, "wrong", A)
    assert login(client, user, pw, A).status_code == 429


def test_success_from_b_does_not_unlock_a(client, real_user):
    user, pw = real_user
    for _ in range(8):
        login(client, user, "wrong", A)
    assert login(client, user, pw, B).status_code == 200
    # clear() on success wipes userip:B, user:, ip:B — but not userip:A
    assert login(client, user, pw, A).status_code == 429


def test_unknown_user_failures_are_counted(client, real_user):
    for _ in range(8):
        assert login(client, "nobody", "x", A).status_code == 401
    assert login(client, "nobody", "x", A).status_code == 429


@pytest.mark.parametrize("username", [5, None, True, ["alice"], {"u": "alice"}])
def test_login_non_string_username_400(client, username):
    r = client.post("/api/login", json={"username": username, "password": "x"}, environ_base=A)
    if username is None:
        assert r.status_code == 401          # None -> "" -> unknown user
    else:
        assert r.status_code == 400
        assert r.get_json()["error"] == t_en("error.invalid_input")


@pytest.mark.parametrize("password", [123456, ["pw"], {"p": 1}, True])
def test_login_non_string_password_400(client, real_user, password):
    r = client.post("/api/login", json={"username": "alice", "password": password}, environ_base=A)
    assert r.status_code == 400


@pytest.mark.parametrize("body", [[1, 2], "alice", 5, None])
def test_login_non_object_body_is_not_500(client, body):
    r = client.post("/api/login", json=body, environ_base=A)
    assert r.status_code == 401


def test_login_overlong_username_400(client):
    r = client.post("/api/login", json={"username": "a" * 151, "password": "x"}, environ_base=A)
    assert r.status_code == 400


# ── /setup ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("payload", [
    {"username": 5, "password": "secret1"},
    {"username": ["admin"], "password": "secret1"},
    {"username": "admin", "password": 123456},
    {"username": "admin", "password": "secret1", "endpoint_url": {"x": 1}},
])
def test_setup_non_string_fields_400(client, raw_db, payload):
    r = client.post("/api/setup", json=payload)
    assert r.status_code == 400
    assert raw_db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert raw_db.execute("SELECT setup_done FROM settings WHERE id = 1").fetchone()[0] in (0, None)


def test_setup_then_login_happy_path(client, fast_hash):
    r = client.post("/api/setup", json={"username": "root", "password": "secret1"})
    assert r.status_code == 201
    assert login(client, "root", "secret1", A).status_code == 200


# ── /invite/<token>/register ─────────────────────────────────────────────────

@pytest.fixture
def invite_token(raw_db):
    token = secrets.token_urlsafe(24)
    raw_db.execute("INSERT INTO users (id, username, password_hash, role) VALUES (1, 'root', 'x', 'admin')")
    raw_db.execute(
        "INSERT INTO invite_links (token, created_by, expires_at) VALUES (?, 1, datetime('now', '+1 day'))",
        (token,),
    )
    raw_db.commit()
    return token


@pytest.mark.parametrize("payload", [
    {"username": 5, "password": "secret1"},
    {"username": {"a": 1}, "password": "secret1"},
    {"username": "bob", "password": ["secret1"]},
])
def test_register_non_string_fields_400(client, raw_db, invite_token, payload):
    r = client.post(f"/api/invite/{invite_token}/register", json=payload)
    assert r.status_code == 400
    assert raw_db.execute("SELECT used FROM invite_links WHERE token = ?", (invite_token,)).fetchone()[0] in (0, None)


def test_register_happy_path(client, raw_db, invite_token, fast_hash):
    r = client.post(f"/api/invite/{invite_token}/register", json={"username": "bob", "password": "secret1"})
    assert r.status_code == 201
