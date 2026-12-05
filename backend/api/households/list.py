from flask import g, jsonify

from api.households import bp
from core.security import token_required
from db.session import get_db
from core.utils import ROLE_RANK
from db.models import hh_dict


@bp.get("/households")
@token_required
def list_households():
    rows = get_db().execute("""
        SELECT h.*, hm.role,
               (SELECT COUNT(*) FROM household_members WHERE household_id = h.id) AS member_count
        FROM households h
        JOIN household_members hm ON h.id = hm.household_id
        WHERE hm.user_id = ?
        ORDER BY h.created_at DESC
    """, (g.current_user["id"],)).fetchall()
    out = []
    for r in rows:
        d = hh_dict(r)
        # Anyone holding the code joins as a full member — never hand it to a
        # role below admin (a restricted member could escalate a friend)
        if ROLE_RANK.get(d.get("role") or "", 0) < ROLE_RANK["admin"]:
            d.pop("invite_code", None)
        out.append(d)
    return jsonify(out)
