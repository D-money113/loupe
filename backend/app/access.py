"""Who may run checks. Keys are sent as "Authorization: Bearer <key>".

There are two kinds: the owner's ACCESS_KEY, and keys that come with a paid plan
(see billing.py). Without either, the server is open, which suits private use.
"""
from __future__ import annotations

import asyncio
import hmac
import threading
import time

from . import billing, config
from .billing import Holder
from .errors import UserError
from .ratelimit import client_ip


free_used: dict[tuple[str, str], int] = {}  # (day, IP address) -> free checks, kept in memory only
free_lock = threading.Lock()


def forget_old_visitors() -> None:
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with free_lock:
        for old in [k for k in free_used if k[0] != today]:
            del free_used[old]


def given_key(request) -> str:
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    return given.strip() if scheme.lower() == "bearer" else ""


def is_owner(key: str) -> bool:
    return len(config.ACCESS_KEY) >= 12 and hmac.compare_digest(key.encode(), config.ACCESS_KEY.encode())


def _identify(key: str) -> Holder:
    if is_owner(key):
        return Holder(owner=True)
    holder = billing.accounts().find(key) if key and billing.enabled() else None
    if holder is None:
        raise UserError("key_needed", "The access key is missing or wrong.",
                        "Check it for typos, or get a key on the start page." if billing.enabled()
                        else "Enter the key from the server's owner.", 401)
    return holder


async def identify(request) -> Holder:
    """The person behind the key, even if their plan has ended. Call after the rate limiter."""
    return await asyncio.to_thread(_identify, given_key(request))


def _authorize(key: str) -> Holder:
    if not (config.REQUIRE_KEY or billing.enabled()):
        return Holder()
    if len(config.ACCESS_KEY) < 12 and not billing.enabled():
        raise UserError("key_missing", "This server has no access key yet.",
                        "Its owner needs to set ACCESS_KEY to at least 12 characters.", 503)
    holder = _identify(key)
    if holder.account and not billing.accounts().active(billing.accounts().current(holder.account)):
        raise UserError("plan_ended", "The plan for this key has ended.", "Get a new plan to continue.", 402)
    return holder


async def check_key(request, free: bool = False) -> Holder:
    """Raises unless the key may run checks. Runs in a thread, because it may ask Stripe.

    With free=True, someone without a key may use one of the day's free checks.
    """
    if free and billing.enabled() and config.FREE_CHECKS > 0 and not given_key(request):
        return Holder(free=client_ip(request))
    return await asyncio.to_thread(_authorize, given_key(request))


async def require_owner(request) -> None:
    if not is_owner(given_key(request)):
        raise UserError("owner_only", "Only the server's owner can do that.", "", 403)


def metered(holder: Holder, work):
    """Count one check for a paid plan or a free visitor, and give it back if it fails."""
    if holder.free:
        spot = (time.strftime("%Y-%m-%d", time.gmtime()), holder.free)
        with free_lock:
            for old in [k for k in free_used if k[0] != spot[0]]:
                del free_used[old]
            if free_used.get(spot, 0) >= config.FREE_CHECKS:
                raise UserError("free_used", "You have used today's free checks.",
                                "Come back tomorrow, or get a key for more checks and the phone app.", 402)
            free_used[spot] = free_used.get(spot, 0) + 1

        def give_back():
            with free_lock:
                free_used[spot] = max(0, free_used.get(spot, 0) - 1)
    elif holder.account:
        store = billing.accounts()
        month = store.spend(holder.account)
        give_back = lambda: store.refund(holder.account, month)
    else:
        return work

    def run(job):
        try:
            return work(job)
        except BaseException:
            give_back()
            raise
    return run
