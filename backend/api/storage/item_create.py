from flask import g, jsonify, request

from api.storage import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import location_in_household, write_error
from core.validation import int_field, str_field
from db.session import get_db
from db.models import storage_item_dict


@bp.post("/households/<int:hid>/storage/items")
@token_required
def create_storage_item(hid):
    err = write_error(hid)
    if err:
        return jsonify({"error": t(err)}), 403

    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    name = str_field(d.get("name"), max_len=200)
    if not name:
        return jsonify({"error": t("error.name_required")}), 400

    location_id = int_field(d.get("location_id"), default=None)
    if not location_id:
        return jsonify({"error": t("error.not_found")}), 400
    # Must be a location of *this* household, not an arbitrary ID
    if not location_in_household(location_id, hid):
        return jsonify({"error": t("error.not_found")}), 400

    db  = get_db()
    cur = db.execute(
        """
        INSERT INTO storage_items
            (household_id, location_id, name, quantity, unit, low_threshold, planned, added_by)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        (
            hid, location_id, name,
            int_field(d.get("quantity"), minimum=0),
            str_field(d.get("unit"), max_len=40),
            int_field(d.get("low_threshold"), minimum=0),
            1 if d.get("planned") in (True, 1) else 0,
            g.current_user["id"],
        ),
    )
    db.commit()
    row = db.execute(
        """
        SELECT si.*,
               COALESCE(u.display_name, u.username) AS added_by_name
        FROM storage_items si
        LEFT JOIN users u ON si.added_by = u.id
        WHERE si.id = ?
        """,
        (cur.lastrowid,),
    ).fetchone()
    return jsonify(storage_item_dict(row)), 201
