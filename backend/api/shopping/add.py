from flask import g, jsonify, request

from api.shopping import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import has_access
from db.session import get_db
from core.validation import str_field
from db.models import item_dict

_SELECT = """
    SELECT si.*,
           COALESCE(u1.display_name, u1.username, 'Deleted User') AS added_by_name,
           COALESCE(u2.display_name, u2.username, 'Deleted User') AS checked_by_name,
           u1.profile_image AS added_by_profile_image,
           u2.profile_image AS checked_by_profile_image
    FROM shopping_items si
    LEFT JOIN users u1 ON si.added_by   = u1.id
    LEFT JOIN users u2 ON si.checked_by = u2.id
"""


def _quantity(value) -> str:
    """Free-text quantity ("2", "500g"); plain JSON numbers are accepted too."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    return str_field(value, default="1", max_len=50) or "1"


@bp.post("/households/<int:hid>/items")
@token_required
def add_item(hid):
    if not has_access(hid):
        return jsonify({"error": t("error.no_access")}), 403
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    name = str_field(d.get("name"), max_len=200)
    if not name:
        return jsonify({"error": t("error.name_required")}), 400
    db  = get_db()
    cur = db.execute(
        "INSERT INTO shopping_items (household_id, name, quantity, category, added_by) VALUES (?, ?, ?, ?, ?)",
        (
            hid, name,
            _quantity(d.get("quantity")),
            str_field(d.get("category"), default="Sonstiges", max_len=50) or "Sonstiges",
            g.current_user["id"],
        ),
    )
    db.commit()
    item = db.execute(_SELECT + " WHERE si.id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(item_dict(item)), 201
