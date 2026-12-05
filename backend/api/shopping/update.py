from flask import jsonify, request

from api.shopping import bp
from api.shopping.add import _SELECT, _quantity
from core.security import token_required
from core.utils import has_access
from core.validation import BadInput, str_field
from lang.lang_config import t
from db.session import get_db
from db.models import item_dict


@bp.patch("/items/<int:iid>")
@token_required
def update_item(iid):
    """Edit a shopping item's name and/or quantity in place."""
    db   = get_db()
    item = db.execute("SELECT * FROM shopping_items WHERE id = ?", (iid,)).fetchone()
    if not item:
        return jsonify({"error": t("error.not_found")}), 404
    # Same bar as add/toggle/delete: the shopping list is open to every member
    if not has_access(item["household_id"]):
        return jsonify({"error": t("error.no_access")}), 403

    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    updates = {}
    if "name" in d:
        updates["name"] = str_field(d["name"], max_len=200)
        if not updates["name"]:
            raise BadInput("error.name_required")
    if "quantity" in d:
        updates["quantity"] = _quantity(d["quantity"])

    if updates:
        set_clause = ", ".join(f"{f} = ?" for f in updates)
        db.execute(
            f"UPDATE shopping_items SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            list(updates.values()) + [iid],
        )
        db.commit()

    row = db.execute(_SELECT + " WHERE si.id = ?", (iid,)).fetchone()
    return jsonify(item_dict(row))
