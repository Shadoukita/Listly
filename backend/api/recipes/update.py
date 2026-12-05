from flask import g, jsonify, request

from api.recipes import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import get_member_role, ROLE_RANK
from core.validation import BadInput, asset_url, int_field, str_field
from db.session import get_db
from db.models import recipe_dict

_ALLOWED_FIELDS = [
    "name", "description", "image_url", "prep_time", "cook_time",
    "servings", "difficulty", "source_url", "tags_json",
    "ingredients_json", "steps_json", "methods_json", "calories", "calories_unit", "is_public",
]


@bp.patch("/recipes/<int:rid>")
@token_required
def update_recipe(rid):
    db  = get_db()
    row = db.execute("SELECT * FROM recipes WHERE id = ?", (rid,)).fetchone()
    if not row:
        return jsonify({"error": t("error.not_found")}), 404

    # Global admin can always edit
    if g.current_user.get("role") != "admin":
        my_role = get_member_role(row["household_id"])
        # Must be a member with at least 'member' rank to edit
        if not my_role or ROLE_RANK.get(my_role, 0) < ROLE_RANK["member"]:
            return jsonify({"error": t("error.no_access")}), 403

    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    updates = {f: d[f] for f in _ALLOWED_FIELDS if f in d}
    # SQLite cannot bind objects/arrays — reject them up front instead of a 500
    if any(isinstance(v, (dict, list)) for v in updates.values()):
        raise BadInput()
    if "name" in updates:
        updates["name"] = str_field(updates["name"])
        if not updates["name"]:
            return jsonify({"error": t("error.name_required")}), 400
    if "is_public" in updates:
        updates["is_public"] = 1 if updates["is_public"] else 0
    if "calories" in updates:
        updates["calories"] = int_field(updates["calories"], nullable=True, minimum=0, round_floats=True)
    if "image_url" in updates:
        updates["image_url"] = asset_url(updates["image_url"], "recipes")
    if not updates:
        return jsonify(recipe_dict(row))

    set_clause = ", ".join(f"{f} = ?" for f in updates)
    db.execute(
        f"UPDATE recipes SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        list(updates.values()) + [rid],
    )
    db.commit()
    updated = db.execute("""
        SELECT r.*, COALESCE(u.display_name, u.username) AS created_by_name
        FROM recipes r LEFT JOIN users u ON r.created_by = u.id WHERE r.id = ?
    """, (rid,)).fetchone()
    return jsonify(recipe_dict(updated))
