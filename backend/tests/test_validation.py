"""Unit tests for core/validation.py (no Flask app needed)."""
import pytest

from core.validation import BadInput, asset_filename, asset_url, int_field, str_field

HEX = "0123456789abcdef" * 2   # 32 hex chars


# ── int_field ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value,expected", [
    (5, 5), (0, 0), (-3, -3),
    (2.0, 2),                 # integral float from JSON
    ("7", 7), (" 7 ", 7), ("-4", -4), ("\t12\n", 12),
    ("0042", 42),
])
def test_int_field_accepts(value, expected):
    assert int_field(value) == expected


@pytest.mark.parametrize("value", [
    True, False,              # bool is an int subclass — must still be refused
    1.5, float("nan"), float("inf"),
    "1.5", "abc", "1e3", "0x10", "+5", "- 5", "1 2", "١٢",   # last: Arabic-Indic digits
    "9" * 19,                 # longer than the 18-digit cap
    [], [1], {}, {"a": 1}, object(),
])
def test_int_field_rejects(value):
    with pytest.raises(BadInput):
        int_field(value)


def test_int_field_none_and_empty_use_default():
    assert int_field(None) == 0
    assert int_field("") == 0
    assert int_field(None, default=9) == 9
    assert int_field("", default=None) is None


def test_int_field_nullable():
    assert int_field(None, nullable=True) is None
    assert int_field("", nullable=True) is None
    assert int_field(3, nullable=True) == 3


def test_int_field_minimum_maximum():
    assert int_field(0, minimum=0) == 0
    assert int_field("5", minimum=0, maximum=5) == 5
    with pytest.raises(BadInput):
        int_field(-1, minimum=0)
    with pytest.raises(BadInput):
        int_field(" -1 ", minimum=0)
    with pytest.raises(BadInput):
        int_field(6, maximum=5)


def test_int_field_default_bypasses_minimum():
    """Documented: the default is returned as-is, without the min/max check."""
    assert int_field(None, default=-1, minimum=0) == -1


@pytest.mark.parametrize("value", [1.5, 250.6, -0.1, 0.5])
def test_int_field_rejects_fractions_by_default(value):
    with pytest.raises(BadInput):
        int_field(value)


@pytest.mark.parametrize("value,expected", [
    (250.6, 251), (250.4, 250), (2.0, 2), (0.4, 0),
    # Python round() is banker's rounding: .5 goes to the even neighbour
    (250.5, 250), (251.5, 252),
])
def test_int_field_round_floats(value, expected):
    assert int_field(value, round_floats=True) == expected


@pytest.mark.parametrize("value", [
    "250.6",                  # strings are never rounded — only JSON numbers
    float("nan"), float("inf"), float("-inf"), 1e19,
    True,
])
def test_int_field_round_floats_still_rejects(value):
    with pytest.raises(BadInput):
        int_field(value, round_floats=True)


def test_int_field_round_floats_minimum_applies_after_rounding():
    with pytest.raises(BadInput):
        int_field(-0.6, round_floats=True, minimum=0)     # -> -1
    # Documented: -0.4 rounds to 0 and therefore passes minimum=0
    assert int_field(-0.4, round_floats=True, minimum=0) == 0


def test_bad_input_carries_key():
    with pytest.raises(BadInput) as e:
        int_field("x")
    assert e.value.key == "error.invalid_input"
    assert isinstance(e.value, ValueError)


# ── str_field ────────────────────────────────────────────────────────────────

def test_str_field_basic():
    assert str_field("  hi  ") == "hi"
    assert str_field("  hi  ", strip=False) == "  hi  "
    assert str_field(None) == ""
    assert str_field(None, default="x") == "x"
    assert str_field("") == ""


@pytest.mark.parametrize("value", [5, 1.5, True, False, [], ["a"], {}, {"a": "b"}, b"bytes"])
def test_str_field_rejects_non_strings(value):
    with pytest.raises(BadInput):
        str_field(value)


def test_str_field_max_len_counts_after_strip():
    assert str_field("  abc  ", max_len=3) == "abc"
    assert str_field("x" * 10, max_len=10) == "x" * 10
    with pytest.raises(BadInput):
        str_field("x" * 11, max_len=10)
    with pytest.raises(BadInput):
        str_field(" abcd ", max_len=5, strip=False)


# ── asset_filename ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("url,name", [
    (f"/assets/recipes/{HEX}.jpg", f"{HEX}.jpg"),
    (f"/assets/recipes/{HEX}.jpeg", f"{HEX}.jpeg"),
    (f"/assets/recipes/{HEX}.webp", f"{HEX}.webp"),
    ("/assets/recipes/12.png", "12.png"),
    ("/assets/recipes/1.gif", "1.gif"),
])
def test_asset_filename_accepts_upload_names(url, name):
    assert asset_filename(url, "recipes") == name


@pytest.mark.parametrize("url", [
    None, "", 5, [], {},
    "/assets/recipes/",
    "/assets/recipes/../../database.db",
    "/assets/recipes/../users/1.png",
    "/assets/recipes/*",
    "/assets/recipes/*.jpg",
    "/assets/recipes/?.png",
    "/assets/recipes/[0-9].png",
    "/assets/recipes/sub/12.png",
    "/assets/recipes/12.png/",
    "/assets/recipes/12.svg",
    "/assets/recipes/12.PNG",                  # upload route writes lowercase
    "/assets/recipes/12",
    "/assets/recipes/abc.png",                 # not digits, not 32 hex
    f"/assets/recipes/{HEX.upper()}.jpg",
    f"/assets/recipes/{HEX}0.jpg",             # 33 hex
    "/assets/recipes/" + "1" * 19 + ".png",    # id too long
    "/assets/recipes/12.png?x=1",
    "/assets/users/12.png",                    # wrong subfolder
    "https://example.com/assets/recipes/12.png",
    "//evil/assets/recipes/12.png",
    "assets/recipes/12.png",
    "/ASSETS/recipes/12.png",
    "/assets/recipes/..\\..\\database.db",
])
def test_asset_filename_rejects(url):
    assert asset_filename(url, "recipes") is None


@pytest.mark.parametrize("url", ["/assets/recipes/12.png\n", f"/assets/recipes/{HEX}.jpg\n"])
def test_asset_filename_rejects_trailing_newline(url):
    assert asset_filename(url, "recipes") is None


def test_asset_filename_users_subfolder():
    assert asset_filename("/assets/users/7.png", "users") == "7.png"
    assert asset_filename("/assets/users/7.png", "recipes") is None


# ── asset_url ────────────────────────────────────────────────────────────────

def test_asset_url_passthrough():
    assert asset_url(None, "recipes") is None
    assert asset_url("", "recipes") == ""
    assert asset_url("/assets/recipes/12.png", "recipes") == "/assets/recipes/12.png"


@pytest.mark.parametrize("value", [
    "https://x/p.gif", "http://example.com/a.png", "data:image/png;base64,AAAA",
    "javascript:alert(1)", "/assets/recipes/*", "/assets/recipes/../../database.db",
    "   ", 0, False, [], {},
])
def test_asset_url_rejects(value):
    with pytest.raises(BadInput) as e:
        asset_url(value, "recipes")
    assert e.value.key == "error.invalid_image"
