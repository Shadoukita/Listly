from flask import jsonify, request

from api.mealplanner import bp
from core.security import token_required
from lang.lang_config import t
from core.utils import write_error
from db.session import get_db


@bp.patch("/households/<int:hid>/meal-plans/reorder")
@token_required
def reorder_meal_plans(hid):
    err = write_error(hid)
    if err:
        return jsonify({"error": t(err)}), 403

    body      = request.get_json(silent=True)
    if not isinstance(body, dict):
        body = {}
    plan_date = body.get("plan_date", "")
    ids       = body.get("ids", [])
    if not plan_date or not isinstance(plan_date, str) or not ids or not isinstance(ids, list):
        return jsonify({"error": t("error.date_required")}), 400

    db = get_db()
    for order, pid in enumerate(ids):
        db.execute(
            "UPDATE meal_plans SET sort_order = ? WHERE id = ? AND household_id = ? AND plan_date = ?",
            (order, pid, hid, plan_date),
        )
    db.commit()
    return jsonify({"ok": True})
