"""Optional access key, sent as "Authorization: Bearer <key>"."""
from __future__ import annotations

import hmac

from . import config
from .errors import UserError


def check_key(request) -> None:
    """Call after the rate limiter, so guessing keys is limited too."""
    if not config.REQUIRE_KEY:
        return
    if len(config.ACCESS_KEY) < 12:
        raise UserError("key_missing", "This server has no access key yet.",
                        "Its owner needs to set ACCESS_KEY to at least 12 characters.", 503)
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip().encode(), config.ACCESS_KEY.encode()):
        raise UserError("key_needed", "The access key is missing or wrong.", "Enter the key from the server's owner.", 401)
