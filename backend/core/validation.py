"""
Request-body field validation.

Every helper raises BadInput on a value of the wrong type or shape. create_app()
registers a handler that turns BadInput into HTTP 400 with a translated error,
so routes can call these inline without try/except and a bad payload can never
surface as an unhandled 500.
"""
import re

from core.images import ALLOWED_EXTS


class BadInput(ValueError):
    """A request field that fails validation. Rendered as HTTP 400."""

    def __init__(self, key: str = "error.invalid_input"):
        super().__init__(key)
        self.key = key


# Filenames the upload route produces: "<resource id><ext>" or "<32 hex><ext>".
# Anything else — "..", wildcards, separators, external URLs — is refused, so a
# stored image path can never point outside its assets folder.
_EXT_ALT = "|".join(sorted(e.lstrip(".") for e in ALLOWED_EXTS))
_ASSET_NAME_RE = re.compile(rf"^(?:[0-9]{{1,18}}|[0-9a-f]{{32}})\.(?:{_EXT_ALT})$")


def asset_filename(url, subfolder: str) -> str | None:
    """
    Return the bare filename if url is exactly /assets/<subfolder>/<upload name>,
    otherwise None. Never raises — used on values already in the database.
    """
    prefix = f"/assets/{subfolder}/"
    if not isinstance(url, str) or not url.startswith(prefix):
        return None
    name = url[len(prefix):]
    # fullmatch, not match: `$` would also accept a trailing newline
    return name if _ASSET_NAME_RE.fullmatch(name) else None


def asset_url(value, subfolder: str):
    """
    Validate an image reference supplied by a client.

    None and "" pass through (no image / clear image). Otherwise the value must
    be a path the upload route could have produced. External URLs are refused:
    the frontend re-hosts external images through /api/upload, and storing a
    raw third-party URL would let it act as a tracking pixel for every viewer.
    """
    if value is None or value == "":
        return value
    if asset_filename(value, subfolder) is None:
        raise BadInput("error.invalid_image")
    return value


def int_field(value, *, default=0, minimum=None, maximum=None, nullable=False,
              round_floats=False):
    """
    Coerce a JSON number or numeric string to int, rejecting everything else.
    round_floats=True rounds a fractional JSON number instead of rejecting it.
    """
    if value is None or value == "":
        if nullable:
            return None
        return default
    if isinstance(value, bool):
        raise BadInput()
    if isinstance(value, int):
        result = value
    elif isinstance(value, float) and value == value and abs(value) < 1e18 and (
        value.is_integer() or round_floats
    ):
        result = int(round(value))
    elif isinstance(value, str) and re.fullmatch(r"\s*-?[0-9]{1,18}\s*", value):
        result = int(value)
    else:
        raise BadInput()
    if minimum is not None and result < minimum:
        raise BadInput()
    if maximum is not None and result > maximum:
        raise BadInput()
    return result


def str_field(value, *, default="", max_len=None, strip=True):
    """Return value as a string (optionally stripped), rejecting non-strings."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise BadInput()
    if strip:
        value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise BadInput()
    return value
