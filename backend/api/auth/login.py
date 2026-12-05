from flask import jsonify, request

from api.auth import bp
from core import ratelimit
from core.security import hash_pw, make_token, needs_rehash, verify_pw
from lang.lang_config import t
from core.validation import str_field
from db.session import get_db
from db.models import udict


@bp.post("/login")
def login():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    username = str_field(d.get("username"), max_len=150)
    password = str_field(d.get("password"), strip=False, max_len=1024)
    db       = get_db()

    # Throttle before touching the password, so a locked account costs an
    # attacker a request without costing us a PBKDF2 derivation.
    keys = ratelimit.login_keys(username, request.remote_addr or "unknown")
    if retry_after := ratelimit.locked_for(db, keys):
        resp = jsonify({"error": t("error.too_many_attempts")})
        resp.headers["Retry-After"] = str(retry_after)
        return resp, 429

    user = db.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    # Unknown users still pay for one PBKDF2 derivation, so response time
    # doesn't reveal which usernames exist
    ok = verify_pw(password, user["password_hash"] if user else ratelimit.dummy_hash())
    if not user or not ok:
        ratelimit.register_failure(db, keys)
        return jsonify({"error": t("error.invalid_credentials")}), 401

    ratelimit.clear(db, keys)

    # Transparently upgrade legacy/low-iteration hashes now that we hold the
    # plaintext and know it is correct.
    if needs_rehash(user["password_hash"]):
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_pw(password), user["id"]),
        )
        db.commit()

    return jsonify({
        "token": make_token(user, d.get("remember", False)),
        "user":  udict(user),
    })
