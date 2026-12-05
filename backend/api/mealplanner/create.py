from flask import g, jsonify, request

from api.mealplanner import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import can_view_recipe, write_error
from core.validation import BadInput, int_field, str_field
from db.session import get_db
from db.models import meal_plan_dict


@bp.post("/households/<int:hid>/meal-plans")
@token_required
def create_meal_plan(hid):
    err = write_error(hid)
    if err:
        return jsonify({"error": t(err)}), 403

    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        d = {}
    # SQLite cannot bind objects/arrays — reject them up front instead of a 500
    if any(isinstance(v, (dict, list)) for v in d.values()):
        raise BadInput()
    date = str_field(d.get("plan_date"), max_len=10)
    kind = d.get("kind", "manual")
    if "recipe_id" in d:
        d["recipe_id"] = int_field(d["recipe_id"], nullable=True)
    for field in ("title", "description", "notes"):
        if field in d:
            d[field] = str_field(d[field], default=None)

    if not date:
        return jsonify({"error": t("error.date_required")}), 400
    if kind == "recipe" and not d.get("recipe_id"):
        return jsonify({"error": t("error.recipe_required")}), 400

    # A recipe_id the caller cannot see must be rejected: the list query joins
    # recipes and returns their name and description, so storing an arbitrary
    # ID would leak private recipes from other households.
    if d.get("recipe_id") is not None and not can_view_recipe(d["recipe_id"]):
        return jsonify({"error": t("error.no_access")}), 403
    if kind == "manual" and not (d.get("title") or "").strip():
        return jsonify({"error": t("error.title_required")}), 400

    db  = get_db()
    nxt = db.execute(
        "SELECT COALESCE(MAX(sort_order)+1, 0) AS n FROM meal_plans "
        "WHERE household_id=? AND plan_date=? AND user_id=?",
        (hid, date, g.current_user["id"]),
    ).fetchone()["n"]

    cur = db.execute(
        """
        INSERT INTO meal_plans
            (household_id, user_id, plan_date, kind, recipe_id,
             title, description, notes, sort_order)
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        (
            hid, g.current_user["id"], date, kind,
            d.get("recipe_id"),
            d.get("title"), d.get("description"), d.get("notes"),
            nxt,
        ),
    )
    db.commit()
    row = db.execute(
        """
        SELECT mp.*,
               r.name        AS recipe_name,
               r.description AS recipe_description,
               COALESCE(u.display_name, u.username) AS user_name
        FROM meal_plans mp
        LEFT JOIN recipes r ON mp.recipe_id = r.id
        LEFT JOIN users   u ON mp.user_id    = u.id
        WHERE mp.id = ?
        """,
        (cur.lastrowid,),
    ).fetchone()
    return jsonify(meal_plan_dict(row)), 201
