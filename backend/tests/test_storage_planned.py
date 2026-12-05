"""
The storage-item `planned` flag (migration 007): create, read, update, and
the SQLite boolean rule from CLAUDE.md — the API must emit JSON true/false,
never 1/0.
"""
import pytest

from conftest import create_item


def _get_items(api, hid):
    r = api.get(f"/api/households/{hid}/storage/items")
    assert r.status_code == 200
    return {i["id"]: i for i in r.get_json()}


def _raw_planned(raw_db, iid):
    return raw_db.execute("SELECT planned FROM storage_items WHERE id = ?", (iid,)).fetchone()["planned"]


# ── Create ───────────────────────────────────────────────────────────────────

def test_create_without_planned_defaults_false(home, raw_db):
    r = create_item(home["owner"], home["hid"], home["loc"])
    assert r.status_code == 201
    body = r.get_json()
    assert body["planned"] is False
    assert _raw_planned(raw_db, body["id"]) == 0


def test_create_with_planned_true(home, raw_db):
    r = create_item(home["owner"], home["hid"], home["loc"], planned=True)
    assert r.status_code == 201
    body = r.get_json()
    assert body["planned"] is True
    assert _raw_planned(raw_db, body["id"]) == 1


def test_create_with_planned_false(home):
    r = create_item(home["owner"], home["hid"], home["loc"], planned=False)
    assert r.get_json()["planned"] is False


def test_create_with_planned_integer_one(home):
    r = create_item(home["owner"], home["hid"], home["loc"], planned=1)
    assert r.get_json()["planned"] is True


@pytest.mark.parametrize("value", ["true", "false", "1", "yes", None, 0, [], {}])
def test_create_with_non_true_values_is_not_planned(home, raw_db, value):
    r = create_item(home["owner"], home["hid"], home["loc"], planned=value)
    assert r.status_code == 201
    assert r.get_json()["planned"] is False
    assert _raw_planned(raw_db, r.get_json()["id"]) == 0


def test_get_returns_json_booleans_not_ints(home):
    owner, hid, loc = home["owner"], home["hid"], home["loc"]
    a = create_item(owner, hid, loc, name="Rice", planned=True).get_json()["id"]
    b = create_item(owner, hid, loc, name="Eggs").get_json()["id"]

    r = owner.get(f"/api/households/{hid}/storage/items")
    # Check the raw JSON text too: `1 == True` in Python would hide a 1/0 leak.
    text = r.get_data(as_text=True)
    assert '"planned":true' in text.replace(" ", "")
    assert '"planned":false' in text.replace(" ", "")
    assert '"planned":1' not in text.replace(" ", "")
    assert '"planned":0' not in text.replace(" ", "")

    items = {i["id"]: i for i in r.get_json()}
    assert items[a]["planned"] is True
    assert items[b]["planned"] is False


def test_null_planned_in_db_reads_as_false(home, raw_db):
    """A NULL (e.g. hand-edited or pre-default row) must map to false, not crash or true."""
    iid = create_item(home["owner"], home["hid"], home["loc"]).get_json()["id"]
    raw_db.execute("UPDATE storage_items SET planned = NULL WHERE id = ?", (iid,))
    raw_db.commit()
    assert _get_items(home["owner"], home["hid"])[iid]["planned"] is False


# ── Update ───────────────────────────────────────────────────────────────────

def test_patch_planned_true_then_false(home, raw_db):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"]).get_json()["id"]

    r = owner.patch(f"/api/storage/items/{iid}", json={"planned": True})
    assert r.status_code == 200
    assert r.get_json()["planned"] is True
    assert _raw_planned(raw_db, iid) == 1
    assert _get_items(owner, home["hid"])[iid]["planned"] is True

    r = owner.patch(f"/api/storage/items/{iid}", json={"planned": False})
    assert r.status_code == 200
    assert r.get_json()["planned"] is False
    assert _raw_planned(raw_db, iid) == 0
    assert _get_items(owner, home["hid"])[iid]["planned"] is False


@pytest.mark.parametrize("value", ["true", "false", "True", "1", "on", 2, None])
def test_patch_strings_and_junk_never_set_planned(home, raw_db, value):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"]).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={"planned": value})
    assert r.status_code == 200
    assert r.get_json()["planned"] is False
    assert _raw_planned(raw_db, iid) == 0


def test_patch_string_on_planned_item_clears_it(home, raw_db):
    """
    Documents current behaviour: any non-true value is coerced to 0, so a
    string — even "true" — sent for an already-planned item *clears* the flag
    rather than being rejected or ignored.
    """
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"], planned=True).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={"planned": "true"})
    assert r.status_code == 200
    assert r.get_json()["planned"] is False
    assert _raw_planned(raw_db, iid) == 0


def test_patch_other_fields_leaves_planned_untouched(home, raw_db):
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"], planned=True).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={"quantity": 3, "name": "Oat milk"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["planned"] is True
    assert body["quantity"] == 3 and body["name"] == "Oat milk"
    assert _raw_planned(raw_db, iid) == 1


def test_patch_empty_body_returns_json_boolean(home):
    """The no-op path returns storage_item_dict(row) straight from SELECT * — still a bool."""
    owner = home["owner"]
    iid = create_item(owner, home["hid"], home["loc"], planned=True).get_json()["id"]
    r = owner.patch(f"/api/storage/items/{iid}", json={})
    assert r.status_code == 200
    assert r.get_json()["planned"] is True
    assert '"planned":true' in r.get_data(as_text=True).replace(" ", "")


def test_patch_unknown_item_404(home):
    assert home["owner"].patch("/api/storage/items/99999", json={"planned": True}).status_code == 404
