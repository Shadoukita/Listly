"""
Recipes: image_url validation (fix #1/#8), safe image deletion (fix #1),
single vs bulk delete parity (fix #5), type validation (fix #10).
"""
import os

import pytest

HEX  = "0123456789abcdef" * 2
HEX2 = "fedcba9876543210" * 2

BAD_IMAGE_URLS = [
    "/assets/recipes/../../database.db",
    "/assets/recipes/*",
    "/assets/recipes/../users/*",
    "/assets/recipes/../canary.txt",
    "https://x/p.gif",
    "http://example.com/a.png",
    "/assets/users/1.png",
    "data:image/gif;base64,R0lGODlhAQABAAAAACw=",
]
GOOD_IMAGE_URLS = [f"/assets/recipes/{HEX}.jpg", "/assets/recipes/12.png", "", None]


@pytest.fixture
def hh(make_user, make_household):
    owner = make_user("owner")
    return {"owner": owner, "hid": make_household(owner)}


def new_recipe(api, hid, **fields):
    return api.post(f"/api/households/{hid}/recipes", json={"name": "Soup", **fields})


def recipe_id(api, hid, **fields):
    r = new_recipe(api, hid, **fields)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def _count(raw_db):
    return raw_db.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]


# ── image_url validation on write ────────────────────────────────────────────

@pytest.mark.parametrize("url", BAD_IMAGE_URLS)
def test_create_rejects_bad_image_url(hh, raw_db, url):
    r = new_recipe(hh["owner"], hh["hid"], image_url=url)
    assert r.status_code == 400
    assert _count(raw_db) == 0


@pytest.mark.parametrize("url", BAD_IMAGE_URLS)
def test_update_rejects_bad_image_url(hh, raw_db, url):
    rid = recipe_id(hh["owner"], hh["hid"], image_url="/assets/recipes/12.png")
    r = hh["owner"].patch(f"/api/recipes/{rid}", json={"image_url": url})
    assert r.status_code == 400
    stored = raw_db.execute("SELECT image_url FROM recipes WHERE id = ?", (rid,)).fetchone()[0]
    assert stored == "/assets/recipes/12.png"


@pytest.mark.parametrize("url", GOOD_IMAGE_URLS)
def test_create_and_update_accept_valid_image_url(hh, url):
    r = new_recipe(hh["owner"], hh["hid"], image_url=url)
    assert r.status_code == 201
    assert r.get_json()["image_url"] == url
    rid = r.get_json()["id"]
    r = hh["owner"].patch(f"/api/recipes/{rid}", json={"image_url": url})
    assert r.status_code == 200 and r.get_json()["image_url"] == url


def test_create_rejects_image_url_with_trailing_newline(hh):
    assert new_recipe(hh["owner"], hh["hid"], image_url="/assets/recipes/12.png\n").status_code == 400


# ── File deletion on recipe delete ───────────────────────────────────────────

def _put(assets_dir, name):
    p = assets_dir / "recipes" / name
    p.write_bytes(b"img")
    return p


def test_delete_removes_only_its_own_file(hh, assets_dir):
    mine  = _put(assets_dir, f"{HEX}.jpg")
    other = _put(assets_dir, f"{HEX2}.jpg")
    numbered = _put(assets_dir, "12.png")
    rid = recipe_id(hh["owner"], hh["hid"], image_url=f"/assets/recipes/{HEX}.jpg")

    assert hh["owner"].delete(f"/api/recipes/{rid}").status_code == 200
    assert not mine.exists()
    assert other.exists() and numbered.exists()
    assert (assets_dir / "canary.txt").exists()
    assert (assets_dir.parent / "database.db").exists()


def test_delete_keeps_file_still_referenced_by_another_recipe(hh, assets_dir):
    shared = _put(assets_dir, f"{HEX}.jpg")
    url = f"/assets/recipes/{HEX}.jpg"
    a = recipe_id(hh["owner"], hh["hid"], name="A", image_url=url)
    b = recipe_id(hh["owner"], hh["hid"], name="B", image_url=url)

    assert hh["owner"].delete(f"/api/recipes/{a}").status_code == 200
    assert shared.exists(), "file deleted while recipe B still uses it"
    assert hh["owner"].delete(f"/api/recipes/{b}").status_code == 200
    assert not shared.exists(), "last reference gone — file should be removed"


def test_delete_keeps_file_referenced_by_another_household(hh, assets_dir, make_user, make_household):
    victim = make_user("victim")
    vhid = make_household(victim, "Victim home")
    f = _put(assets_dir, f"{HEX}.jpg")
    recipe_id(victim, vhid, image_url=f"/assets/recipes/{HEX}.jpg")
    # attacker points their own recipe at the victim's image and deletes it
    rid = recipe_id(hh["owner"], hh["hid"], image_url=f"/assets/recipes/{HEX}.jpg")
    assert hh["owner"].delete(f"/api/recipes/{rid}").status_code == 200
    assert f.exists()


@pytest.mark.parametrize("planted", [
    "/assets/recipes/../../database.db",
    "/assets/recipes/../canary.txt",
    "/assets/recipes/*",
    "/assets/recipes/..\\canary.txt",
])
@pytest.mark.parametrize("route", ["single", "bulk"])
def test_legacy_malicious_image_url_in_db_deletes_nothing(hh, assets_dir, raw_db, planted, route):
    """
    Rows written before the fix may already hold a malicious image_url. Deleting
    such a recipe must not touch anything (re-validation at delete time).
    """
    victim_img = _put(assets_dir, f"{HEX}.jpg")
    rid = recipe_id(hh["owner"], hh["hid"])
    raw_db.execute("UPDATE recipes SET image_url = ? WHERE id = ?", (planted, rid))
    raw_db.commit()

    if route == "single":
        r = hh["owner"].delete(f"/api/recipes/{rid}")
    else:
        r = hh["owner"].client.delete("/api/recipes/bulk", json={"ids": [rid]}, headers=hh["owner"]._h())
    assert r.status_code == 200
    assert _count(raw_db) == 0
    assert victim_img.exists()
    assert (assets_dir / "canary.txt").exists()
    assert (assets_dir.parent / "database.db").exists()


def test_bulk_delete_removes_own_files(hh, assets_dir):
    a = _put(assets_dir, "1.png")
    b = _put(assets_dir, f"{HEX}.jpg")
    keep = _put(assets_dir, f"{HEX2}.jpg")
    r1 = recipe_id(hh["owner"], hh["hid"], image_url="/assets/recipes/1.png")
    r2 = recipe_id(hh["owner"], hh["hid"], image_url=f"/assets/recipes/{HEX}.jpg")
    r = hh["owner"].client.delete("/api/recipes/bulk", json={"ids": [r1, r2]}, headers=hh["owner"]._h())
    assert r.status_code == 200 and sorted(r.get_json()["deleted"]) == sorted([r1, r2])
    assert not a.exists() and not b.exists() and keep.exists()


# ── Single vs bulk delete permission parity ──────────────────────────────────

# role -> expected "may delete"
PARITY = [
    ("owner", True),
    ("hh_admin", True),
    ("creator_member", True),
    ("creator_restricted", False),
    ("other_member", False),
    ("other_restricted", False),
    ("outsider", False),
    ("global_admin_outsider", True),
]


@pytest.fixture
def parity_setup(hh, make_user, add_member, raw_db):
    def _build(actor_kind):
        owner, hid = hh["owner"], hh["hid"]
        creator = make_user("creator")
        add_member(hid, creator, "member")
        rid = recipe_id(creator, hid)

        if actor_kind == "owner":
            actor = owner
        elif actor_kind == "hh_admin":
            actor = make_user("hhadmin"); add_member(hid, actor, "admin")
        elif actor_kind == "creator_member":
            actor = creator
        elif actor_kind == "creator_restricted":
            raw_db.execute("UPDATE household_members SET role='restricted' WHERE user_id=?", (creator.user_id,))
            raw_db.commit()
            actor = creator
        elif actor_kind == "other_member":
            actor = make_user("m2"); add_member(hid, actor, "member")
        elif actor_kind == "other_restricted":
            actor = make_user("r2"); add_member(hid, actor, "restricted")
        elif actor_kind == "outsider":
            actor = make_user("stranger")
        elif actor_kind == "global_admin_outsider":
            actor = make_user("root", role="admin")
        return actor, rid
    return _build


@pytest.mark.parametrize("kind,allowed", PARITY)
def test_single_delete_permissions(parity_setup, raw_db, kind, allowed):
    actor, rid = parity_setup(kind)
    r = actor.delete(f"/api/recipes/{rid}")
    assert r.status_code == (200 if allowed else 403)
    assert (_count(raw_db) == 0) is allowed


@pytest.mark.parametrize("kind,allowed", PARITY)
def test_bulk_delete_permissions(parity_setup, raw_db, kind, allowed):
    actor, rid = parity_setup(kind)
    r = actor.client.delete("/api/recipes/bulk", json={"ids": [rid]}, headers=actor._h())
    assert r.status_code == 200
    body = r.get_json()
    assert body["deleted"] == ([rid] if allowed else [])
    assert body["denied"]  == ([] if allowed else [rid])
    assert (_count(raw_db) == 0) is allowed


@pytest.mark.parametrize("ids", [[True], ["1"], [None], [{"id": 1}], [1.0]])
def test_bulk_delete_ignores_non_int_ids(hh, raw_db, ids):
    recipe_id(hh["owner"], hh["hid"])          # id 1
    r = hh["owner"].client.delete("/api/recipes/bulk", json={"ids": ids}, headers=hh["owner"]._h())
    assert r.status_code == 200
    assert r.get_json()["deleted"] == []
    assert _count(raw_db) == 1


@pytest.mark.parametrize("body", [[1, 2], "x", {"ids": "1"}, {"ids": []}, {}])
def test_bulk_delete_bad_body_400(hh, body):
    r = hh["owner"].client.delete("/api/recipes/bulk", json=body, headers=hh["owner"]._h())
    assert r.status_code == 400


# ── Type validation ──────────────────────────────────────────────────────────

def test_create_calories_abc_400(hh, raw_db):
    assert new_recipe(hh["owner"], hh["hid"], calories="abc").status_code == 400
    assert _count(raw_db) == 0


def test_update_calories_abc_400(hh):
    rid = recipe_id(hh["owner"], hh["hid"], calories=100)
    assert hh["owner"].patch(f"/api/recipes/{rid}", json={"calories": "abc"}).status_code == 400
    assert hh["owner"].get(f"/api/recipes/{rid}").get_json()["calories"] == 100


@pytest.mark.parametrize("value,expected", [
    (250.6, 251), (250.4, 250), (250, 250), ("250", 250), (None, None), ("", None), (0, 0),
])
def test_calories_round_floats_on_create_and_update(hh, value, expected):
    r = new_recipe(hh["owner"], hh["hid"], calories=value)
    assert r.status_code == 201 and r.get_json()["calories"] == expected
    rid = r.get_json()["id"]
    r = hh["owner"].patch(f"/api/recipes/{rid}", json={"calories": value})
    assert r.status_code == 200 and r.get_json()["calories"] == expected


@pytest.mark.parametrize("value", [-1, -0.6, "250.6", "abc", True, [250], {"v": 1}])
def test_calories_rejected_values(hh, value):
    assert new_recipe(hh["owner"], hh["hid"], calories=value).status_code == 400
    rid = recipe_id(hh["owner"], hh["hid"], name="ok")
    assert hh["owner"].patch(f"/api/recipes/{rid}", json={"calories": value}).status_code == 400


@pytest.mark.parametrize("field", ["description", "tags_json", "ingredients_json", "steps_json", "servings", "name"])
@pytest.mark.parametrize("value", [["a"], {"a": 1}])
def test_list_or_dict_field_400(hh, raw_db, field, value):
    assert new_recipe(hh["owner"], hh["hid"], **{field: value}).status_code == 400
    assert _count(raw_db) == 0
    rid = recipe_id(hh["owner"], hh["hid"])
    assert hh["owner"].patch(f"/api/recipes/{rid}", json={field: value}).status_code == 400


def test_name_must_be_string(hh):
    assert new_recipe(hh["owner"], hh["hid"], name=5).status_code == 400
    rid = recipe_id(hh["owner"], hh["hid"])
    assert hh["owner"].patch(f"/api/recipes/{rid}", json={"name": 5}).status_code == 400
    assert hh["owner"].patch(f"/api/recipes/{rid}", json={"name": "  "}).status_code == 400
