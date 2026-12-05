"""
Remaining security fixes: profile_image (#8), meal planner (#5/#6),
invite_code visibility (#9), favorites (#11), shopping (#5/#10), migrations.
"""
import sqlite3

import pytest

import db.migrations
from conftest import t_en


@pytest.fixture
def hh(make_user, make_household):
    owner = make_user("owner")
    return {"owner": owner, "hid": make_household(owner)}


# ── profile_image ────────────────────────────────────────────────────────────

def _avatar(raw_db, uid):
    return raw_db.execute("SELECT profile_image FROM users WHERE id = ?", (uid,)).fetchone()[0]


@pytest.mark.parametrize("value", [
    "https://attacker.example/p.gif",
    "http://x/a.png",
    "//attacker.example/p.gif",
    "/assets/users/../../database.db",
    "/assets/users/*",
    "/assets/recipes/1.png",
    "data:image/png;base64,AAAA",
    {"x": 1}, ["/assets/users/1.png"], 5, True,
])
def test_profile_image_rejected(make_user, raw_db, value):
    u = make_user("u")
    raw_db.execute("UPDATE users SET profile_image = '/assets/users/1.png' WHERE id = ?", (u.user_id,))
    raw_db.commit()
    r = u.put("/api/me/profile", json={"profile_image": value})
    assert r.status_code == 400
    assert _avatar(raw_db, u.user_id) == "/assets/users/1.png"


def test_profile_image_own_upload_accepted(make_user, raw_db):
    u = make_user("u")
    url = f"/assets/users/{u.user_id}.png"
    r = u.put("/api/me/profile", json={"profile_image": url})
    assert r.status_code == 200
    assert _avatar(raw_db, u.user_id) == url


def test_profile_image_empty_string_clears(make_user, raw_db):
    u = make_user("u")
    raw_db.execute("UPDATE users SET profile_image = '/assets/users/1.png' WHERE id = ?", (u.user_id,))
    raw_db.commit()
    assert u.put("/api/me/profile", json={"profile_image": ""}).status_code == 200
    assert _avatar(raw_db, u.user_id) == ""


def test_profile_image_omitted_leaves_it(make_user, raw_db):
    u = make_user("u")
    raw_db.execute("UPDATE users SET profile_image = '/assets/users/1.png' WHERE id = ?", (u.user_id,))
    raw_db.commit()
    assert u.put("/api/me/profile", json={"display_name": "New"}).status_code == 200
    assert _avatar(raw_db, u.user_id) == "/assets/users/1.png"


def test_profile_image_may_reference_another_users_avatar(make_user, raw_db):
    """Documented (not a fix target): the filename is not tied to the caller's id."""
    u = make_user("u")
    other = make_user("other")
    r = u.put("/api/me/profile", json={"profile_image": f"/assets/users/{other.user_id}.png"})
    assert r.status_code == 200


@pytest.mark.parametrize("field", ["display_name", "new_password", "current_password"])
def test_profile_non_string_fields_400(make_user, field):
    assert make_user("u").put("/api/me/profile", json={field: 5}).status_code == 400


# ── Meal planner ─────────────────────────────────────────────────────────────

def _plan(api, hid, title="Pasta", date="2026-12-06"):
    r = api.post(f"/api/households/{hid}/meal-plans", json={"plan_date": date, "kind": "manual", "title": title})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def _plan_row(raw_db, pid):
    row = raw_db.execute("SELECT * FROM meal_plans WHERE id = ?", (pid,)).fetchone()
    return dict(row) if row else None


@pytest.fixture
def removed_member(hh, make_user, add_member):
    """A member who created a plan and was then kicked by the owner."""
    m = make_user("member")
    add_member(hh["hid"], m, "member")
    pid = _plan(m, hh["hid"])
    r = hh["owner"].delete(f"/api/households/{hh['hid']}/members/{m.user_id}")
    assert r.status_code == 200
    return m, pid


def test_removed_member_cannot_patch_own_plan(removed_member, raw_db):
    m, pid = removed_member
    before = _plan_row(raw_db, pid)
    r = m.patch(f"/api/meal-plans/{pid}", json={"title": "injected"})
    assert r.status_code == 403
    assert _plan_row(raw_db, pid) == before


def test_removed_member_cannot_delete_own_plan(removed_member, raw_db):
    m, pid = removed_member
    assert m.delete(f"/api/meal-plans/{pid}").status_code == 403
    assert _plan_row(raw_db, pid) is not None


def test_removed_member_bulk_delete_denied(removed_member, raw_db):
    m, pid = removed_member
    r = m.client.delete("/api/meal-plans/bulk", json={"ids": [pid]}, headers=m._h())
    assert r.status_code == 200 and r.get_json() == {"deleted": [], "denied": [pid]}
    assert _plan_row(raw_db, pid) is not None


def test_demoted_to_restricted_cannot_edit_own_plan(hh, make_user, add_member, raw_db):
    m = make_user("member")
    add_member(hh["hid"], m, "member")
    pid = _plan(m, hh["hid"])
    hh["owner"].put(f"/api/households/{hh['hid']}/members/{m.user_id}/role", json={"role": "restricted"})
    assert m.patch(f"/api/meal-plans/{pid}", json={"title": "x"}).status_code == 403
    assert m.delete(f"/api/meal-plans/{pid}").status_code == 403


def test_member_still_can_edit_and_delete_own_plan(hh, make_user, add_member):
    m = make_user("member")
    add_member(hh["hid"], m, "member")
    pid = _plan(m, hh["hid"])
    r = m.patch(f"/api/meal-plans/{pid}", json={"title": "Risotto"})
    assert r.status_code == 200 and r.get_json()["title"] == "Risotto"
    assert m.delete(f"/api/meal-plans/{pid}").status_code == 200


def test_member_cannot_edit_someone_elses_plan(hh, make_user, add_member):
    pid = _plan(hh["owner"], hh["hid"])
    m = make_user("member")
    add_member(hh["hid"], m, "member")
    assert m.patch(f"/api/meal-plans/{pid}", json={"title": "x"}).status_code == 403


@pytest.fixture
def restricted(hh, make_user, add_member):
    r = make_user("viewer")
    add_member(hh["hid"], r, "restricted")
    return r


def test_restricted_cannot_reorder(hh, restricted, raw_db):
    a = _plan(hh["owner"], hh["hid"], "A")
    b = _plan(hh["owner"], hh["hid"], "B")
    before = [_plan_row(raw_db, a)["sort_order"], _plan_row(raw_db, b)["sort_order"]]
    r = restricted.patch(f"/api/households/{hh['hid']}/meal-plans/reorder",
                         json={"plan_date": "2026-12-06", "ids": [b, a]})
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert [_plan_row(raw_db, a)["sort_order"], _plan_row(raw_db, b)["sort_order"]] == before


def test_member_can_reorder(hh, make_user, add_member, raw_db):
    a = _plan(hh["owner"], hh["hid"], "A")
    b = _plan(hh["owner"], hh["hid"], "B")
    m = make_user("member")
    add_member(hh["hid"], m, "member")
    r = m.patch(f"/api/households/{hh['hid']}/meal-plans/reorder",
                json={"plan_date": "2026-12-06", "ids": [b, a]})
    assert r.status_code == 200
    assert _plan_row(raw_db, b)["sort_order"] < _plan_row(raw_db, a)["sort_order"]


@pytest.mark.parametrize("body", [[1], {"plan_date": 5, "ids": [1]}, {"plan_date": "2026-12-06", "ids": "1"}, {}])
def test_reorder_bad_body_400(hh, body):
    r = hh["owner"].patch(f"/api/households/{hh['hid']}/meal-plans/reorder", json=body)
    assert r.status_code == 400


def test_outsider_cannot_reorder(hh, make_user):
    r = make_user("x").patch(f"/api/households/{hh['hid']}/meal-plans/reorder",
                             json={"plan_date": "2026-12-06", "ids": [1]})
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.no_access")


def test_restricted_cannot_create_plan(hh, restricted, raw_db):
    r = restricted.post(f"/api/households/{hh['hid']}/meal-plans",
                        json={"plan_date": "2026-12-06", "kind": "manual", "title": "x"})
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert raw_db.execute("SELECT COUNT(*) FROM meal_plans").fetchone()[0] == 0


# Fix #10 says type confusion should be a 400 everywhere; the meal planner
# create/update/bulk routes were not converted to core.validation.

def test_create_plan_non_string_date_400(hh):
    r = hh["owner"].post(f"/api/households/{hh['hid']}/meal-plans",
                         json={"plan_date": 20261206, "kind": "manual", "title": "x"})
    assert r.status_code == 400


def test_update_plan_dict_field_400(hh):
    pid = _plan(hh["owner"], hh["hid"])
    r = hh["owner"].patch(f"/api/meal-plans/{pid}", json={"title": {"x": 1}})
    assert r.status_code == 400


def test_bulk_delete_plans_list_body_400(hh):
    r = hh["owner"].client.delete("/api/meal-plans/bulk", json=[1], headers=hh["owner"]._h())
    assert r.status_code == 400


# ── Households list: invite_code visibility ──────────────────────────────────

@pytest.mark.parametrize("role,visible", [
    ("owner", True), ("admin", True), ("member", False), ("restricted", False),
])
def test_invite_code_visibility(hh, make_user, add_member, raw_db, role, visible):
    if role == "owner":
        api = hh["owner"]
    else:
        api = make_user("u")
        add_member(hh["hid"], api, role)
    code = raw_db.execute("SELECT invite_code FROM households WHERE id = ?", (hh["hid"],)).fetchone()[0]

    r = api.get("/api/households")
    assert r.status_code == 200
    entry = next(h for h in r.get_json() if h["id"] == hh["hid"])
    assert entry["role"] == role
    assert ("invite_code" in entry) is visible
    assert (code in r.get_data(as_text=True)) is visible


def test_invite_code_per_household_role(make_user, make_household, add_member):
    """Same user: owner of one household (sees code), restricted in another (doesn't)."""
    u = make_user("u")
    own = make_household(u, "Mine")
    other_owner = make_user("o2")
    other = make_household(other_owner, "Theirs")
    add_member(other, u, "restricted")
    by_id = {h["id"]: h for h in u.get("/api/households").get_json()}
    assert "invite_code" in by_id[own]
    assert "invite_code" not in by_id[other]


# ── Favorites ────────────────────────────────────────────────────────────────

def _recipe(api, hid, **kw):
    r = api.post(f"/api/households/{hid}/recipes", json={"name": "R", **kw})
    assert r.status_code == 201
    return r.get_json()["id"]


def test_favorite_other_households_private_recipe_404(hh, make_user, make_household, raw_db):
    other = make_user("other")
    ohid = make_household(other, "Other")
    rid = _recipe(other, ohid, is_public=False)
    r = hh["owner"].post(f"/api/recipes/{rid}/favorite")
    assert r.status_code == 404
    assert r.get_json()["error"] == t_en("error.not_found")
    assert raw_db.execute("SELECT COUNT(*) FROM recipe_favorites").fetchone()[0] == 0


def test_favorite_nonexistent_recipe_404(hh):
    assert hh["owner"].post("/api/recipes/99999/favorite").status_code == 404


def test_favorite_private_and_missing_are_indistinguishable(hh, make_user, make_household):
    other = make_user("other")
    rid = _recipe(other, make_household(other, "Other"), is_public=False)
    a = hh["owner"].post(f"/api/recipes/{rid}/favorite")
    b = hh["owner"].post("/api/recipes/99999/favorite")
    assert (a.status_code, a.get_json()) == (b.status_code, b.get_json())


def test_favorite_public_foreign_and_own_private_ok(hh, make_user, make_household):
    other = make_user("other")
    pub = _recipe(other, make_household(other, "Other"), is_public=True)
    own = _recipe(hh["owner"], hh["hid"], is_public=False)
    assert hh["owner"].post(f"/api/recipes/{pub}/favorite").get_json() == {"is_favorited": True}
    assert hh["owner"].post(f"/api/recipes/{own}/favorite").status_code == 200
    assert hh["owner"].post(f"/api/recipes/{own}/favorite").status_code == 200   # idempotent


# ── Shopping ─────────────────────────────────────────────────────────────────

def test_shopping_add_includes_added_by_profile_image(hh, raw_db):
    raw_db.execute("UPDATE users SET profile_image = '/assets/users/1.png' WHERE id = ?", (hh["owner"].user_id,))
    raw_db.commit()
    r = hh["owner"].post(f"/api/households/{hh['hid']}/items", json={"name": "Milk"})
    assert r.status_code == 201
    body = r.get_json()
    assert body["added_by_profile_image"] == "/assets/users/1.png"
    assert "checked_by_profile_image" in body and body["checked_by_profile_image"] is None
    assert body["checked"] is False


@pytest.mark.parametrize("quantity,stored", [
    (2, "2"), (1.5, "1.5"), (0, "0"), ("500g", "500g"), (" 3 ", "3"), (None, "1"), ("", "1"),
])
def test_shopping_add_quantity(hh, quantity, stored):
    r = hh["owner"].post(f"/api/households/{hh['hid']}/items", json={"name": "Milk", "quantity": quantity})
    assert r.status_code == 201
    assert r.get_json()["quantity"] == stored


@pytest.mark.parametrize("payload", [
    {"name": 5}, {"name": ["Milk"]}, {"name": "Milk", "quantity": True},
    {"name": "Milk", "quantity": {"n": 1}}, {"name": "Milk", "category": 7},
    {"name": "x" * 201}, {"name": "Milk", "quantity": "x" * 51},
])
def test_shopping_add_bad_types_400(hh, raw_db, payload):
    assert hh["owner"].post(f"/api/households/{hh['hid']}/items", json=payload).status_code == 400
    assert raw_db.execute("SELECT COUNT(*) FROM shopping_items").fetchone()[0] == 0


def test_restricted_can_still_add_and_toggle_shopping(hh, restricted):
    """Intentional for now: shopping stays open to restricted (product decision pending)."""
    r = restricted.post(f"/api/households/{hh['hid']}/items", json={"name": "Bread"})
    assert r.status_code == 201
    iid = r.get_json()["id"]
    r = restricted.patch(f"/api/items/{iid}/toggle")
    assert r.status_code == 200 and r.get_json()["checked"] is True


def test_outsider_cannot_add_shopping(hh, make_user):
    assert make_user("x").post(f"/api/households/{hh['hid']}/items", json={"name": "B"}).status_code == 403


# ── Migrations on a fresh DB ─────────────────────────────────────────────────

def test_fresh_db_records_all_migrations_without_skipped(db_path, capsys):
    db.migrations.init_db()
    out = capsys.readouterr().out
    assert "skipped" not in out

    conn = sqlite3.connect(db_path)
    names = [r[0] for r in conn.execute("SELECT name FROM _migrations ORDER BY name")]
    conn.close()
    assert [n[:3] for n in names] == ["001", "002", "003", "004", "005", "006", "007"]
    assert "007_add_storage_item_planned" in names

    # second start: nothing applied, nothing skipped
    db.migrations.init_db()
    out = capsys.readouterr().out
    assert "skipped" not in out and "applied" not in out
