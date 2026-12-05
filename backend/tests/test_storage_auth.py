"""
Authorization around storage items, with focus on the `planned` flag.

Restricted members are view-only: they may read but not create, edit or
delete (security fix #3).
"""
import pytest

from conftest import create_item, t_en


@pytest.fixture
def item(home):
    r = create_item(home["owner"], home["hid"], home["loc"])
    assert r.status_code == 201
    return r.get_json()["id"]


def _raw(raw_db, iid):
    return raw_db.execute("SELECT * FROM storage_items WHERE id = ?", (iid,)).fetchone()


# ── Outsiders (other household) ──────────────────────────────────────────────

def test_other_household_user_cannot_patch_planned(home, item, make_user, make_household, raw_db):
    stranger = make_user("stranger")
    make_household(stranger, "Elsewhere")      # a member of *some* household, just not this one
    r = stranger.patch(f"/api/storage/items/{item}", json={"planned": True})
    assert r.status_code == 403
    assert _raw(raw_db, item)["planned"] == 0


def test_other_household_user_cannot_read_items(home, item, make_user):
    stranger = make_user("stranger")
    assert stranger.get(f"/api/households/{home['hid']}/storage/items").status_code == 403


def test_other_household_user_cannot_create_planned_item(home, make_user):
    stranger = make_user("stranger")
    r = create_item(stranger, home["hid"], home["loc"], planned=True)
    assert r.status_code == 403


def test_other_household_user_cannot_delete(home, item, make_user, raw_db):
    stranger = make_user("stranger")
    assert stranger.delete(f"/api/storage/items/{item}").status_code == 403
    assert _raw(raw_db, item) is not None


def test_cannot_move_item_into_foreign_location(home, item, make_user, make_household, raw_db):
    stranger = make_user("stranger")
    other_hid = make_household(stranger, "Elsewhere")
    foreign_loc = stranger.post(
        f"/api/households/{other_hid}/storage/locations", json={"name": "Their fridge"}
    ).get_json()["id"]

    r = home["owner"].patch(f"/api/storage/items/{item}", json={"location_id": foreign_loc, "planned": True})
    assert r.status_code == 400
    row = _raw(raw_db, item)
    assert row["location_id"] == home["loc"]
    assert row["planned"] == 0   # whole update rejected, planned not half-applied


def test_cannot_create_item_in_foreign_location(home, make_user, make_household):
    stranger = make_user("stranger")
    other_hid = make_household(stranger, "Elsewhere")
    foreign_loc = stranger.post(
        f"/api/households/{other_hid}/storage/locations", json={"name": "Their fridge"}
    ).get_json()["id"]
    r = create_item(home["owner"], home["hid"], foreign_loc)
    assert r.status_code == 400


def test_no_token_401(client, home, item):
    assert client.patch(f"/api/storage/items/{item}", json={"planned": True}).status_code == 401


# ── Regular member ───────────────────────────────────────────────────────────

def test_member_can_toggle_planned(home, item, make_user, add_member):
    member = make_user("member")
    add_member(home["hid"], member, "member")
    r = member.patch(f"/api/storage/items/{item}", json={"planned": True})
    assert r.status_code == 200 and r.get_json()["planned"] is True


def test_member_can_create_planned_item(home, make_user, add_member):
    member = make_user("member")
    add_member(home["hid"], member, "member")
    r = create_item(member, home["hid"], home["loc"], planned=True)
    assert r.status_code == 201 and r.get_json()["planned"] is True


# ── Restricted member ("view only") ──────────────────────────────────────────
#
# Security fix #3: PATCH/DELETE now use core.utils.write_error(), the same rule
# as create, so a restricted member gets 403 error.read_only_role and nothing
# in the DB changes.

@pytest.fixture
def restricted(home, make_user, add_member):
    api = make_user("viewer")
    add_member(home["hid"], api, "restricted")
    return api


def _snapshot(raw_db, iid):
    row = _raw(raw_db, iid)
    return dict(row) if row else None


def test_restricted_can_read_items(home, item, restricted):
    r = restricted.get(f"/api/households/{home['hid']}/storage/items")
    assert r.status_code == 200
    assert r.get_json()[0]["planned"] is False


def test_restricted_cannot_create_item(home, restricted, raw_db):
    r = create_item(restricted, home["hid"], home["loc"], planned=True)
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert raw_db.execute("SELECT COUNT(*) FROM storage_items").fetchone()[0] == 0


def test_restricted_cannot_patch_planned(home, item, restricted, raw_db):
    before = _snapshot(raw_db, item)
    r = restricted.patch(f"/api/storage/items/{item}", json={"planned": True})
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert _snapshot(raw_db, item) == before


def test_restricted_cannot_patch_other_fields(home, item, restricted, raw_db):
    pantry = home["owner"].post(
        f"/api/households/{home['hid']}/storage/locations", json={"name": "Pantry"}
    ).get_json()["id"]
    before = _snapshot(raw_db, item)
    r = restricted.patch(
        f"/api/storage/items/{item}",
        json={"quantity": 42, "name": "Renamed", "location_id": pantry},
    )
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert _snapshot(raw_db, item) == before


def test_restricted_cannot_delete_item(home, item, restricted, raw_db):
    before = _snapshot(raw_db, item)
    r = restricted.delete(f"/api/storage/items/{item}")
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.read_only_role")
    assert _snapshot(raw_db, item) == before


def test_outsider_error_is_no_access_not_read_only(home, item, make_user):
    """An outsider must get the generic no_access message, not the role message."""
    r = make_user("stranger").patch(f"/api/storage/items/{item}", json={"planned": True})
    assert r.status_code == 403
    assert r.get_json()["error"] == t_en("error.no_access")


def test_restricted_cannot_manage_locations(home, restricted):
    hid, loc = home["hid"], home["loc"]
    assert restricted.post(f"/api/households/{hid}/storage/locations", json={"name": "X"}).status_code == 403
    assert restricted.patch(f"/api/storage/locations/{loc}", json={"name": "X"}).status_code == 403
    assert restricted.delete(f"/api/storage/locations/{loc}").status_code == 403
