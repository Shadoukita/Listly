from flask import jsonify, request

from api.storage import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import location_in_household, write_error
from core.validation import BadInput, int_field, str_field
from db.session import get_db
from db.models import storage_item_dict

_ALLOWED_FIELDS = ["name", "location_id", "quantity", "unit", "low_threshold", "planned"]


@bp.patch("/storage/items/<int:iid>")
@token_required
def update_storage_item(iid):
    db  = get_db()
    row = db.execute("SELECT * FROM storage_items WHERE id = ?", (iid,)).fetchone()
    if not row:
        return jsonify({"error": t("error.not_found")}), 404

    err = write_error(row["household_id"])
    if err:
        return jsonify({"error": t(err)}), 403

    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    updates = {f: d[f] for f in _ALLOWED_FIELDS if f in d}
    # Validate types — bad input is a 400 (core.validation), never a 500
    for field in ("quantity", "low_threshold", "location_id"):
        if field in updates:
            updates[field] = int_field(updates[field], minimum=0)
    if "name" in updates:
        updates["name"] = str_field(updates["name"], max_len=200)
        if not updates["name"]:
            raise BadInput("error.name_required")
    if "unit" in updates:
        updates["unit"] = str_field(updates["unit"], max_len=40)
    # Strict: only JSON true / 1 count, so a string like "false" can't flip it on
    if "planned" in updates:
        updates["planned"] = 1 if updates["planned"] in (True, 1) else 0

    # A location from another household would let that household's owner
    # delete this item via ON DELETE CASCADE.
    if "location_id" in updates and not location_in_household(
        updates["location_id"], row["household_id"]
    ):
        return jsonify({"error": t("error.not_found")}), 400

    if not updates:
        return jsonify(storage_item_dict(row))

    set_clause = ", ".join(f"{f} = ?" for f in updates)
    db.execute(
        f"UPDATE storage_items SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        list(updates.values()) + [iid],
    )
    db.commit()
    updated = db.execute(
        """
        SELECT si.*,
               COALESCE(u.display_name, u.username) AS added_by_name
        FROM storage_items si
        LEFT JOIN users u ON si.added_by = u.id
        WHERE si.id = ?
        """,
        (iid,),
    ).fetchone()
    return jsonify(storage_item_dict(updated))
