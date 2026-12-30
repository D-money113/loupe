"""Paid plans: Stripe takes the money, this file hands out and checks keys.

* Card details never reach this server. People pay on Stripe's own page.
* An account is one Stripe subscription. It gets one main key and, on larger
  plans, extra keys to give away. All keys of an account share its monthly checks.
* Keys are derived from a secret that is created once and stays on the server.
  The database holds only their fingerprints, so a leaked database is no use alone.
* No webhooks to set up: a subscription is looked up again at Stripe every few hours
  and whenever a paid period ends.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import config
from .errors import UserError

log = logging.getLogger("loupe.billing")

STRIPE_VERSION = "2024-06-20"
RECHECK = 6 * 3600        # how long to trust the last answer about a subscription
GRACE = 3 * 86400         # keep keys working this long after a failed renewal
CLAIM_WINDOW = 86400      # the page after paying can show the keys for this long


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    monthly: int          # US cents
    keys: int             # including the main key
    checks: int           # per calendar month, shared by all keys
    blurb: str

    @property
    def yearly(self) -> int:
        return self.monthly * 10  # two months free


PLANS = {p.id: p for p in (
    Plan("personal", "Personal", 499, 1, 300, "For checking what you come across"),
    Plan("friends", "Friends", 999, 5, 1000, "Your key, plus 4 to give to friends or family"),
    Plan("team", "Team", 2499, 15, 4000, "Your key, plus 14 for a newsroom, class or team"),
)}


def enabled() -> bool:
    return bool(config.STRIPE_SECRET_KEY and config.DATA_DIR)


# --------------------------------------------------------------------------
# Stripe
# --------------------------------------------------------------------------
def _flat(data: dict, prefix: str = "") -> list[tuple[str, str]]:
    """Stripe wants nested values as a[b][0]=c."""
    out: list[tuple[str, str]] = []
    for key, value in data.items():
        name = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, dict):
            out += _flat(value, name)
        elif isinstance(value, list):
            out += _flat(dict(enumerate(value)), name)
        elif value is not None:
            out.append((name, str(value).lower() if isinstance(value, bool) else str(value)))
    return out


def stripe(method: str, path: str, data: dict | None = None) -> dict:
    body = urllib.parse.urlencode(_flat(data or {}))
    url = f"{config.STRIPE_API}/v1/{path}" + (f"?{body}" if method == "GET" and body else "")
    req = urllib.request.Request(url, method=method, data=body.encode() if method == "POST" else None, headers={
        "Authorization": f"Bearer {config.STRIPE_SECRET_KEY}", "Stripe-Version": STRIPE_VERSION,
        "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return json.load(res)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("error", {})
        except Exception:
            detail = {}
        log.warning("Stripe %s %s: %s %s", method, path.split("/")[0], exc.code, detail.get("code") or detail.get("type"))
        raise UserError("payment_error", "The payment service did not accept that.", "Try again in a minute.",
                        404 if exc.code == 404 else 502) from None
    except OSError:
        raise UserError("payment_offline", "The payment service could not be reached.", "Try again in a minute.", 503) from None


# --------------------------------------------------------------------------
# Accounts and keys
# --------------------------------------------------------------------------
@dataclass
class Holder:
    """Who is making a request. account is None for the server's owner or an open server."""
    account: str | None = None
    slot: int = 0
    owner: bool = False
    free: str = ""            # IP address of a visitor using a free check


class Accounts:
    def __init__(self, folder) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(folder / "loupe.db", check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, customer TEXT, email TEXT, plan TEXT NOT NULL,
                status TEXT NOT NULL, period_end REAL NOT NULL, ending INTEGER NOT NULL DEFAULT 0, checked REAL NOT NULL,
                created REAL NOT NULL, versions TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS keys (hash TEXT PRIMARY KEY, account TEXT NOT NULL, slot INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS usage (account TEXT, month TEXT, n INTEGER NOT NULL, PRIMARY KEY (account, month));
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
        """)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('secret', ?)", (secrets.token_hex(32),))
        self.secret = bytes.fromhex(self.meta("secret"))

    def meta(self, k: str, v: str | None = None) -> str | None:
        with self.lock:
            if v is not None:
                self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (k, v))
            row = self.db.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
            return row["v"] if row else None

    # --- keys ---
    def key(self, account: str, slot: int, version: int) -> str:
        digest = hmac.new(self.secret, f"{account}|{slot}|{version}".encode(), hashlib.sha256).digest()
        text = base64.b32encode(digest[:15]).decode().lower()  # 120 bits
        return "lp-" + "-".join(text[i:i + 6] for i in range(0, 24, 6))

    @staticmethod
    def fingerprint(key: str) -> str:
        return hashlib.sha256(key.strip().lower().encode()).hexdigest()

    def _write_keys(self, account: str) -> None:
        row = self.get(account)
        versions = json.loads(row["versions"])
        self.db.execute("DELETE FROM keys WHERE account = ?", (account,))
        self.db.executemany("INSERT INTO keys VALUES (?, ?, ?)", [
            (self.fingerprint(self.key(account, slot, v)), account, slot)
            for slot, v in enumerate(versions[:PLANS[row["plan"]].keys])])

    # --- accounts ---
    def get(self, account: str) -> sqlite3.Row | None:
        with self.lock:
            return self.db.execute("SELECT * FROM accounts WHERE id = ?", (account,)).fetchone()

    def save(self, account: str, customer: str, email: str, plan: str, status: str, period_end: float, ending: bool) -> None:
        with self.lock, self.db:
            now = time.time()
            old = self.get(account)
            versions = json.loads(old["versions"]) if old else []
            versions += [1] * (PLANS[plan].keys - len(versions))
            self.db.execute("BEGIN")
            self.db.execute("INSERT OR REPLACE INTO accounts VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (account, customer, email or (old["email"] if old else ""), plan, status, period_end, int(ending),
                             now, old["created"] if old else now, json.dumps(versions)))
            if not old or old["plan"] != plan:
                self._write_keys(account)

    def reset(self, account: str, slot: int) -> None:
        """Make a new key for one slot. The old one stops working at once."""
        with self.lock, self.db:
            row = self.get(account)
            versions = json.loads(row["versions"])
            if not 0 <= slot < PLANS[row["plan"]].keys:
                raise UserError("no_key", "That key does not exist.", "", 404)
            versions[slot] += 1
            self.db.execute("BEGIN")
            self.db.execute("UPDATE accounts SET versions = ? WHERE id = ?", (json.dumps(versions), account))
            self._write_keys(account)

    def sync(self, sub: dict, email: str = "") -> None:
        """Store what Stripe says about a subscription."""
        plan = (sub.get("metadata") or {}).get("plan")
        if plan not in PLANS:
            raise UserError("payment_error", "That payment is not for a Loupe plan.", "", 400)
        self.save(sub["id"], str(sub.get("customer") or ""), email, plan, sub["status"],
                  float(sub.get("current_period_end") or 0), bool(sub.get("cancel_at_period_end")))

    def current(self, account: str) -> sqlite3.Row:
        """The account, asked for again at Stripe when the stored answer is old."""
        row = self.get(account)
        now = time.time()
        if account.startswith("sub_") and (now - row["checked"] > RECHECK or (now > row["period_end"] and now - row["checked"] > 300)):
            try:
                self.sync(stripe("GET", f"subscriptions/{account}"))
            except UserError as exc:
                if exc.status == 404:  # deleted at Stripe
                    self.save(account, row["customer"], "", row["plan"], "canceled", row["period_end"], False)
                # Otherwise Stripe is down: go on with what we know, within the grace period.
            row = self.get(account)
        return row

    @staticmethod
    def active(row: sqlite3.Row) -> bool:
        if row["status"] in {"active", "trialing"}:
            return time.time() < row["period_end"] + GRACE
        return row["status"] == "past_due" and time.time() < row["period_end"] + GRACE

    def find(self, key: str) -> Holder | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM keys WHERE hash = ?", (self.fingerprint(key),)).fetchone()
        return Holder(row["account"], row["slot"]) if row else None

    # --- monthly checks ---
    @staticmethod
    def month() -> str:
        return time.strftime("%Y-%m", time.gmtime())

    def used(self, account: str) -> int:
        with self.lock:
            row = self.db.execute("SELECT n FROM usage WHERE account = ? AND month = ?", (account, self.month())).fetchone()
            return row["n"] if row else 0

    def spend(self, account: str) -> str:
        """Count one check, or refuse. Returns the month, needed to give it back."""
        with self.lock:
            limit = PLANS[self.get(account)["plan"]].checks
            if self.used(account) >= limit:
                raise UserError("quota", f"This plan's {limit:,} checks for the month are used up.",
                                "They start again on the 1st. A larger plan has more.", 402)
            month = self.month()
            self.db.execute("INSERT INTO usage VALUES (?, ?, 1) ON CONFLICT DO UPDATE SET n = n + 1", (account, month))
            return month

    def refund(self, account: str, month: str) -> None:
        with self.lock:
            self.db.execute("UPDATE usage SET n = MAX(0, n - 1) WHERE account = ? AND month = ?", (account, month))

    # --- what people and the owner see ---
    def describe(self, holder: Holder) -> dict:
        row = self.current(holder.account)
        plan = PLANS[row["plan"]]
        info = {"plan": plan.name, "active": self.active(row), "used": self.used(holder.account), "checks": plan.checks,
                "main": holder.slot == 0, "gift": holder.account.startswith("gift_")}
        if holder.slot == 0:  # friends see their share of the plan, never the other keys
            versions = json.loads(row["versions"])
            info |= {"keys": [self.key(holder.account, i, versions[i]) for i in range(plan.keys)],
                     "ending": bool(row["ending"]), "period_end": row["period_end"], "email": row["email"]}
        return info

    def customers(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM accounts ORDER BY created DESC LIMIT 500").fetchall()
        return [{"id": r["id"], "email": r["email"], "plan": PLANS[r["plan"]].name, "active": self.active(r),
                 "status": r["status"], "used": self.used(r["id"]), "created": r["created"],
                 "main_key": self.key(r["id"], 0, json.loads(r["versions"])[0])} for r in rows]

    def gift(self, plan: str, note: str) -> None:
        if plan not in PLANS:
            raise UserError("no_plan", "Choose one of the plans.")
        self.save(f"gift_{secrets.token_hex(8)}", "", note[:100], plan, "active", time.time() + 100 * 365 * 86400, False)

    def delete(self, account: str) -> None:
        """Remove everything about an ended account."""
        with self.lock, self.db:
            row = self.get(account)
            if not row:
                raise UserError("no_account", "That account does not exist.", "", 404)
            if self.active(row):
                raise UserError("still_active", "This plan is still active.", "Cancel it in Stripe first, or end the gift.", 400)
            self.db.execute("BEGIN")
            for table, column in (("keys", "account"), ("usage", "account"), ("accounts", "id")):
                self.db.execute(f"DELETE FROM {table} WHERE {column} = ?", (account,))

    def tidy(self) -> None:
        """Delete accounts that ended long ago, as the privacy policy promises."""
        limit = time.time() - config.KEEP_ENDED_DAYS * 86400
        with self.lock:
            old = [r["id"] for r in self.db.execute("SELECT id FROM accounts WHERE period_end < ?", (limit,))]
        for account in old:
            row = self.current(account)  # it may have been renewed without anyone using it
            if row["period_end"] < limit and not self.active(row):
                self.delete(account)

    def revoke_gift(self, account: str) -> None:
        row = self.get(account)
        if not row or not account.startswith("gift_"):
            raise UserError("no_account", "Only gifted accounts can be ended here. Cancel paid ones in Stripe.", "", 400)
        self.save(account, "", "", row["plan"], "canceled", time.time(), False)


_accounts: Accounts | None = None
_opening = threading.Lock()


def accounts() -> Accounts:
    global _accounts
    if not enabled():
        raise UserError("no_plans", "This server does not sell plans.", "", 404)
    with _opening:
        if _accounts is None:
            _accounts = Accounts(config.DATA_DIR)
        return _accounts


# --------------------------------------------------------------------------
# Buying and managing
# --------------------------------------------------------------------------
def public_plans() -> list[dict]:
    if not enabled() or config.missing_seller_details():
        return []  # no sales without terms, a refund policy and a privacy policy
    return [{"id": p.id, "name": p.name, "monthly": p.monthly, "yearly": p.yearly, "keys": p.keys, "checks": p.checks,
             "blurb": p.blurb} for p in PLANS.values()]


def checkout(plan_id: str, yearly: bool, agreed: bool, origin: str) -> str:
    from . import policies  # it lists the plans, so it cannot be imported at the top
    accounts()  # never take money if keys could not be stored
    if config.missing_seller_details():
        raise UserError("no_plans", "This server does not sell plans.", "", 404)
    plan = PLANS.get(plan_id)
    if not plan or not origin:
        raise UserError("no_plan", "Choose one of the plans.")
    if not agreed:
        raise UserError("not_agreed", "Please agree to the terms first.", "Tick the box above the plans.")
    price, period = (plan.yearly, "year") if yearly else (plan.monthly, "month")
    session = stripe("POST", "checkout/sessions", {
        "mode": "subscription",
        "line_items": [{"quantity": 1, "price_data": {
            "currency": "usd", "unit_amount": price,
            "recurring": {"interval": period},
            "product_data": {"name": f"Loupe {plan.name}",
                             "description": f"{plan.checks:,} checks a month, {plan.keys} key{'s' if plan.keys > 1 else ''}"}}}],
        "subscription_data": {"metadata": {"plan": plan.id, "terms": policies.UPDATED,
                                           "agreed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}},
        "custom_text": {"submit": {"message":
            f"Renews at ${price / 100:.2f} every {period} until you cancel. Cancel online at any time under My plan. "
            f"Full refund within {config.REFUND_DAYS} days. [Terms]({origin}/terms), [refunds]({origin}/refunds), "
            f"[privacy]({origin}/privacy)."}},
        "allow_promotion_codes": True,
        "success_url": f"{origin}/?bought={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{origin}/?plans=1",
    })
    return session["url"]


def claim(session_id: str) -> dict:
    """After paying: turn the checkout into an account and show its keys."""
    store = accounts()
    if not re.fullmatch(r"cs_[A-Za-z0-9_]{10,200}", session_id):
        raise UserError("bad_session", "That payment could not be found.", "", 404)
    session = stripe("GET", f"checkout/sessions/{session_id}", {"expand": ["subscription"]})
    sub = session.get("subscription")
    if session.get("status") != "complete" or session.get("payment_status") not in {"paid", "no_payment_required"} or not isinstance(sub, dict):
        raise UserError("not_paid", "The payment has not gone through yet.", "Wait a moment, then try again.", 402)
    if time.time() - float(session.get("created") or 0) > CLAIM_WINDOW:
        raise UserError("claim_expired", "This page has expired to keep your keys safe.",
                        "Enter your main key to see your plan, or contact support if you lost it.", 410)
    store.sync(sub, (session.get("customer_details") or {}).get("email") or "")
    return store.describe(Holder(sub["id"], 0))


def portal(account: str, origin: str) -> str:
    """Stripe's own page for cancelling, changing the card and receipts."""
    store = accounts()
    row = store.get(account)
    if not row or not row["customer"]:
        raise UserError("no_billing", "This plan has no payments to manage.", "", 400)
    setup = store.meta("portal")
    if not setup:
        setup = store.meta("portal", stripe("POST", "billing_portal/configurations", {
            "business_profile": {"headline": "Manage your Loupe plan"},
            "features": {"payment_method_update": {"enabled": True}, "invoice_history": {"enabled": True},
                         "subscription_cancel": {"enabled": True, "mode": "at_period_end"}}})["id"])
    url = stripe("POST", "billing_portal/sessions", {"customer": row["customer"], "configuration": setup,
                                                     "return_url": f"{origin}/?account=1"})["url"]
    with store.lock:  # look again soon, because they may be about to cancel
        store.db.execute("UPDATE accounts SET checked = 0 WHERE id = ?", (account,))
    return url
