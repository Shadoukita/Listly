import os

from flask import g, jsonify

from api.recipes import bp
from core.config import ASSETS_DIR
from core.security import token_required
from core.validation import asset_filename
from lang.lang_config import t
from core.utils import get_member_role, ROLE_RANK
from db.session import get_db


def may_delete_recipe(row) -> bool:
    """
    Shared rule for single and bulk delete: global admin, household admin/owner,
    or the recipe's creator while still at least a full member of its household.
    """
    if g.current_user.get("role") == "admin":
        return True
    rank = ROLE_RANK.get(get_member_role(row["household_id"]) or "", 0)
    if rank >= ROLE_RANK["admin"]:
        return True
    return row["created_by"] == g.current_user["id"] and rank >= ROLE_RANK["member"]


def _delete_recipe_image(image_url: str | None, recipe_id: int) -> None:
    """
    Remove a recipe's uploaded image file.

    image_url comes from the database but was originally client-supplied, so it
    is re-validated here: only an exact upload-route filename is accepted (no
    "..", wildcards or separators), the resolved path must stay inside
    assets/recipes, and the file is kept if any other recipe still uses it.
    """
    filename = asset_filename(image_url, "recipes")
    if not filename:
        return

    shared = get_db().execute(
        "SELECT 1 FROM recipes WHERE image_url = ? AND id != ? LIMIT 1",
        (image_url, recipe_id),
    ).fetchone()
    if shared:
        return

    root = os.path.realpath(os.path.join(ASSETS_DIR, "recipes"))
    path = os.path.realpath(os.path.join(root, filename))
    if not path.startswith(root + os.sep):
        return
    try:
        os.remove(path)
    except OSError:
        pass


@bp.delete("/recipes/<int:rid>")
@token_required
def delete_recipe(rid):
    db  = get_db()
    row = db.execute("SELECT * FROM recipes WHERE id = ?", (rid,)).fetchone()
    if not row:
        return jsonify({"error": t("error.not_found")}), 404

    if not may_delete_recipe(row):
        return jsonify({"error": t("error.no_access")}), 403

    _delete_recipe_image(row["image_url"], rid)
    db.execute("DELETE FROM recipes WHERE id = ?", (rid,))
    db.commit()
    return jsonify({"ok": True})
