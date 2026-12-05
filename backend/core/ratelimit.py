"""
Failed-login throttling, backed by SQLite so the counters are shared across
Gunicorn workers (an in-process counter would be per-worker and trivially
bypassed by hitting a different worker).

Three independent keys are tracked:
  userip:<username>|<address> — the real defence; strict threshold. Scoped to
                     the source address so a stranger hammering a username
                     locks out only themselves, not the account's owner.
  user:<username>  — distributed brute force against one account; a high
                     ceiling, so locking a victim out takes a botnet, not a
                     loop of 8 requests.
  ip:<address>     — catches spraying across many usernames; looser threshold,
                     because behind a reverse proxy every request can share one
                     source address (see TRUSTED_PROXY_COUNT in core/config).
"""
import secrets
import time

_USERIP_MAX_FAILS = 8
_USER_MAX_FAILS   = 100
_IP_MAX_FAILS     = 30
_WINDOW           = 300    # failures older than this start a fresh window
_LOCKOUT          = 900    # how long a tripped key stays locked

_dummy_hash: str | None = None


def login_keys(username: str, address: str) -> list[str]:
    name = username.lower()
    return [f"userip:{name}|{address}", f"user:{name}", f"ip:{address}"]


def dummy_hash() -> str:
    """A real hash of a random password, so unknown usernames cost the same time."""
    global _dummy_hash
    if _dummy_hash is None:
        from core.security import hash_pw
        _dummy_hash = hash_pw(secrets.token_hex(16))
    return _dummy_hash


def _limit_for(key: str) -> int:
    if key.startswith("ip:"):
        return _IP_MAX_FAILS
    if key.startswith("userip:"):
        return _USERIP_MAX_FAILS
    return _USER_MAX_FAILS


def locked_for(db, keys: list[str]) -> int:
    """Seconds remaining on the longest active lockout across keys (0 if none)."""
    now       = time.time()
    remaining = 0
    for key in keys:
        row = db.execute(
            "SELECT locked_until FROM login_attempts WHERE key = ?", (key,)
        ).fetchone()
        if row and row["locked_until"] > now:
            remaining = max(remaining, int(row["locked_until"] - now))
    return remaining


def register_failure(db, keys: list[str]) -> None:
    """Count a failed attempt against each key, locking any that trips its limit."""
    now = time.time()
    for key in keys:
        row = db.execute(
            "SELECT fails, window_start FROM login_attempts WHERE key = ?", (key,)
        ).fetchone()

        if row and (now - row["window_start"]) < _WINDOW:
            fails = row["fails"] + 1
            start = row["window_start"]
        else:
            fails = 1
            start = now

        locked_until = now + _LOCKOUT if fails >= _limit_for(key) else 0
        db.execute(
            "INSERT INTO login_attempts (key, fails, window_start, locked_until) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "  fails = excluded.fails, "
            "  window_start = excluded.window_start, "
            "  locked_until = excluded.locked_until",
            (key, fails, start, locked_until),
        )
    db.commit()


def clear(db, keys: list[str]) -> None:
    """Wipe the counters for these keys after a successful login."""
    for key in keys:
        db.execute("DELETE FROM login_attempts WHERE key = ?", (key,))
    db.commit()
