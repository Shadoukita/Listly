"""
Regression coverage for the pre-existing storage endpoints: location CRUD,
item CRUD, and moving items between locations.
"""
import pytest

from conftest import create_item, t_en


# ── Locations ────────────────────────────────────────────────────────────────

def test_location_crud(home):
    owner, hid = home["owner"], home["hid"]

    r = owner.post(f"/api/households/{hid}/storage/locations", json={"name": "Freezer", "icon": "snow", "tone": "#fff"})
    assert r.status_code == 201
    freezer = r.get_json()
    assert freezer["name"] == "Freezer" and freezer["icon"] == "snow" and freezer["tone"] == "#fff"
    assert freezer["sort_order"] == 1          # Fridge from the fixture is 0

    locs = owner.get(f"/api/households/{hid}/storage/locations").get_json()
    assert [l["name"] for l in locs] == ["Fridge", "Freezer"]

    r = owner.patch(f"/api/storage/locations/{freezer['id']}", json={"name": "Deep freezer", "sort_order": -1})
    assert r.status_code == 200 and r.get_json()["name"] == "Deep freezer"
    locs = owner.get(f"/api/households/{hid}/storage/locations").get_json()
    assert [l["name"] for l in locs] == ["Deep freezer", "Fridge"]

    # PATCH ignores non-whitelisted fields
    r = owner.patch(f"/api/storage/locations/{freezer['id']}", json={"household_id": 999})
    assert r.get_json()["household_id"] == hid

    assert owner.delete(f"/api/storage/locations/{freezer['id']}").status_code == 200
    locs = owner.get(f"/api/households/{hid}/storage/locations").get_json()
    assert [l["name"] for l in locs] == ["Fridge"]


def test_location_create_requires_name(home):
    r = home["owner"].post(f"/api/households/{home['hid']}/storage/locations", json={"name": "  "})
    assert r.status_code == 400


def test_location_404s(home):
    owner = home["owner"]
    assert owner.patch("/api/storage/locations/9999", json={"name": "x"}).status_code == 404
    assert owner.delete("/api/storage/locations/9999").status_code == 404


def test_plain_member_cannot_manage_locations(home, make_user, add_member):
    member = make_user("member")
    add_member(home["hid"], member, "member")
    hid, loc = home["hid"], home["loc"]
    assert member.post(f"/api/households/{hid}/storage/locations", json={"name": "X"}).status_code == 403
    assert member.patch(f"/api/storage/locations/{loc}", json={"name": "X"}).status_code == 403
    assert member.delete(f"/api/storage/locations/{loc}").status_code == 403


def test_household_admin_can_manage_locations(home, make_user, add_member):
    admin = make_user("hhadmin")
    add_member(home["hid"], admin, "admin")
    r = admin.post(f"/api/households/{home['hid']}/storage/locations", json={"name": "Cellar"})
    assert r.status_code == 201
    assert admin.delete(f"/api/storage/locations/{r.get_json()['id']}").status_code == 200


def test_deleting_location_cascades_items(home, raw_db):
    owner, hid, loc = home["owner"], home["hid"], home["loc"]
    iid = create_item(owner, hid, loc, planned=True).get_json()["id"]
    assert owner.delete(f"/api/storage/locations/{loc}").status_code == 200
    assert raw_db.execute("SELECT 1 FROM storage_items WHERE id = ?", (iid,)).fetchone() is None
    assert owner.get(f"/api/households/{hid}/storage/items").get_json() == []


def test_outsider_cannot_list_locations(home, make_user):
    assert make_user("x").get(f"/api/households/{home['hid']}/storage/locations").status_code == 403


# ── Items ────────────────────────────────────────────────────────────────────

def test_item_create_fields_and_derived_values(home):
    r = create_item(home["owner"], home["hid"], home["loc"], quantity=1, unit="l", low_threshold=2)
    assert r.status_code == 201
    body = r.get_json()
    assert body["quantity"] == 1 and body["unit"] == "l" and body["low_threshold"] == 2
    assert body["is_low"] is True
    assert body["added_by_name"] == "Owner"
    assert body["household_id"] == home["hid"] and body["location_id"] == home["loc"]


@pytest.mark.parametrize("body,status", [
    ({"name": "", "location_id": "LOC"}, 400),
    ({"name": "Milk"}, 400),
    ({"name": "Milk", "location_id": 9999}, 400),
])
def test_item_create_validation(home, body, status):
    body = {k: (home["loc"] if v == "LOC" else v) for k, v in body.items()}
    r = home["owner"].post(f"/api/households/{home['hid']}/storage/items", json=body)
    assert r.status_code == status


def test_item_update_and_delete(home, raw_db):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"], quantity=5, low_threshold=2).get_json()["id"]

    r = owner.patch(f"/api/storage/items/{iid}", json={"quantity": 2, "unit": "pcs"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["quantity"] == 2 and body["unit"] == "pcs" and body["is_low"] is True
    assert body["added_by_name"] == "Owner"

    # Non-whitelisted fields are ignored
    r = owner.patch(f"/api/storage/items/{iid}", json={"household_id": 999, "added_by": 999})
    assert r.get_json()["household_id"] == home["hid"]

    assert owner.delete(f"/api/storage/items/{iid}").status_code == 200
    assert owner.delete(f"/api/storage/items/{iid}").status_code == 404


def test_move_item_between_locations(home, raw_db):
    owner, hid, loc = home["owner"], home["hid"], home["loc"]
    pantry = owner.post(f"/api/households/{hid}/storage/locations", json={"name": "Pantry"}).get_json()["id"]
    iid = create_item(owner, hid, loc, planned=True, quantity=3).get_json()["id"]

    r = owner.patch(f"/api/storage/items/{iid}", json={"location_id": pantry})
    assert r.status_code == 200
    body = r.get_json()
    assert body["location_id"] == pantry
    # moving must not reset other fields
    assert body["planned"] is True and body["quantity"] == 3

    items = owner.get(f"/api/households/{hid}/storage/items").get_json()
    assert [(i["id"], i["location_id"]) for i in items] == [(iid, pantry)]

    # and back again
    r = owner.patch(f"/api/storage/items/{iid}", json={"location_id": loc})
    assert r.get_json()["location_id"] == loc


def test_move_to_nonexistent_location_rejected(home, raw_db):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"]).get_json()["id"]
    assert owner.patch(f"/api/storage/items/{iid}", json={"location_id": 9999}).status_code == 400
    assert owner.patch(f"/api/storage/items/{iid}", json={"location_id": None}).status_code == 400
    loc_now = raw_db.execute("SELECT location_id FROM storage_items WHERE id = ?", (iid,)).fetchone()[0]
    assert loc_now == home["loc"]


def test_items_are_scoped_per_household(home, make_user, make_household):
    other = make_user("other")
    other_hid = make_household(other, "Other")
    other_loc = other.post(f"/api/households/{other_hid}/storage/locations", json={"name": "Shelf"}).get_json()["id"]
    create_item(other, other_hid, other_loc, name="Theirs")
    create_item(home["owner"], home["hid"], home["loc"], name="Mine")

    mine = home["owner"].get(f"/api/households/{home['hid']}/storage/items").get_json()
    assert [i["name"] for i in mine] == ["Mine"]


# ── Bad input is a 400, never a 500 (security fix #10) ───────────────────────

def test_patch_non_numeric_quantity_is_400(home):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"]).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={"quantity": "lots"})
    assert r.status_code == 400
    assert r.get_json()["error"] == t_en("error.invalid_input")


def test_create_non_numeric_quantity_is_400(home, raw_db):
    r = create_item(home["owner"], home["hid"], home["loc"], quantity="lots")
    assert r.status_code == 400
    assert raw_db.execute("SELECT COUNT(*) FROM storage_items").fetchone()[0] == 0


@pytest.mark.parametrize("field,value", [
    ("quantity", -1), ("quantity", 1.5), ("quantity", True), ("quantity", [1]),
    ("low_threshold", "abc"), ("location_id", {"id": 1}),
    ("name", 5), ("name", "x" * 201), ("unit", ["kg"]),
])
def test_patch_bad_types_are_400_and_change_nothing(home, raw_db, field, value):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"], quantity=2).get_json()["id"]
    before = dict(raw_db.execute("SELECT * FROM storage_items WHERE id = ?", (iid,)).fetchone())
    r = owner.patch(f"/api/storage/items/{iid}", json={field: value})
    assert r.status_code == 400
    after = dict(raw_db.execute("SELECT * FROM storage_items WHERE id = ?", (iid,)).fetchone())
    assert after == before


def test_patch_numeric_string_quantity_accepted(home):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"]).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={"quantity": " 7 "})
    assert r.status_code == 200 and r.get_json()["quantity"] == 7
