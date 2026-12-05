from flask import jsonify, request

from api.recipes import bp
from api.recipes.delete import _delete_recipe_image, may_delete_recipe
from core.security import token_required
from lang.lang_config import t
from db.session import get_db


@bp.delete("/recipes/bulk")
@token_required
def bulk_delete_recipes():
    ids = request.get_json(silent=True) or {}
    ids = ids.get("ids", []) if isinstance(ids, dict) else []
    if not ids or not isinstance(ids, list):
        return jsonify({"error": t("error.bulk_ids_required")}), 400

    db      = get_db()
    deleted = []
    denied  = []

    for rid in ids:
        if not isinstance(rid, int) or isinstance(rid, bool):
            continue
        row = db.execute("SELECT * FROM recipes WHERE id = ?", (rid,)).fetchone()
        if not row:
            continue
        if not may_delete_recipe(row):
            denied.append(rid)
            continue
        _delete_recipe_image(row["image_url"], rid)
        db.execute("DELETE FROM recipes WHERE id = ?", (rid,))
        deleted.append(rid)

    db.commit()
    return jsonify({"deleted": deleted, "denied": denied})
