"""Buying, using, sharing and ending a plan, against a pretend Stripe."""
import http.server
import json
import threading
import time
import urllib.parse

import pytest
from test_server import finish, jpeg, phone_screen

from app import billing, config, main

OWNER = "the-owners-own-key"
SELLER = {"BUSINESS_NAME": "Smith & Co", "SUPPORT_EMAIL": "help@example.com", "GOVERNING_LAW": "the State of Texas"}


class FakeStripe:
    def __init__(self):
        self.sessions, self.subs, self.requests, self.down = {}, {}, [], False

    def pay(self, plan="friends", session="cs_test_abcdefghij", sub="sub_1", age=0):
        self.subs[sub] = {"id": sub, "customer": "cus_1", "status": "active", "metadata": {"plan": plan},
                          "current_period_end": time.time() + 86400, "cancel_at_period_end": False}
        self.sessions[session] = {"id": session, "status": "complete", "payment_status": "paid", "subscription": sub,
                                  "created": time.time() - age, "customer_details": {"email": "a@example.com"}}
        return session


@pytest.fixture
def stripe(monkeypatch, tmp_path):
    fake = FakeStripe()

    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, body, code=200):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            kind, _, name = self.path.split("?")[0].removeprefix("/v1/").rpartition("/")
            if fake.down:
                return self.reply({"error": {"type": "api_error"}}, 500)
            assert self.headers["Authorization"] == "Bearer sk_test_x"
            found = dict((fake.subs if kind == "subscriptions" else fake.sessions).get(name) or {})
            if not found:
                return self.reply({"error": {"code": "resource_missing"}}, 404)
            if "subscription" in found:
                found["subscription"] = fake.subs[found["subscription"]]
            self.reply(found)

        def do_POST(self):
            form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
            fake.requests.append((self.path, form))
            self.reply({"id": "bpc_1", "url": "https://checkout.stripe.example/x"})

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(config, "STRIPE_API", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "ACCESS_KEY", OWNER)
    for name, value in SELLER.items():
        monkeypatch.setattr(config, name, value)
    monkeypatch.setattr(billing, "_accounts", None)
    monkeypatch.setattr(main.limiter, "limit", 10_000)
    yield fake
    server.shutdown()


def call(url, data=None, key=None, method=None):
    import urllib.error
    import urllib.request
    body = json.dumps(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, method=method, headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def buy(base, stripe, **k):
    return call(f"{base}/api/plans/claim", {"session": stripe.pay(**k)})[1]


def test_checkout_sends_the_right_price(base, stripe):
    code, r = call(f"{base}/api/plans/checkout", {"plan": "friends", "yearly": True, "agreed": True})
    assert code == 200 and r["url"].startswith("https://checkout")
    path, form = stripe.requests[-1]
    assert path == "/v1/checkout/sessions" and form["mode"] == "subscription"
    assert form["line_items[0][price_data][unit_amount]"] == "9990"
    assert form["line_items[0][price_data][recurring][interval]"] == "year"
    assert form["subscription_data[metadata][plan]"] == "friends"
    assert form["success_url"] == f"{base}/?bought={{CHECKOUT_SESSION_ID}}"
    assert call(f"{base}/api/plans/checkout", {"plan": "free", "agreed": True})[0] == 400


def test_paying_gives_keys_that_work(base, stripe, fake_models):
    fake_models(1, 1)
    assert call(f"{base}/api/screen", jpeg(phone_screen()))[0] == 401  # nothing without a key
    account = buy(base, stripe)
    assert account["plan"] == "Friends" and len(set(account["keys"])) == 5
    for key in account["keys"][:2] + [account["keys"][4].upper()]:
        assert call(f"{base}/api/screen", jpeg(phone_screen()), key)[0] == 200
    assert call(f"{base}/api/account", key=account["keys"][0])[1]["used"] == 3  # shared by all keys
    assert buy(base, stripe)["keys"] == account["keys"]                        # reloading the page is harmless


def test_friends_cannot_manage_the_plan(base, stripe):
    main_, friend = buy(base, stripe)["keys"][:2]
    seen = call(f"{base}/api/account", key=friend)[1]
    assert "keys" not in seen and "email" not in seen and seen["main"] is False
    for path in ("reset", "portal"):
        assert call(f"{base}/api/account/{path}", {"slot": 0}, friend)[0] == 403
    for path in ("gift", "end-gift"):
        assert call(f"{base}/api/owner/{path}", {"plan": "team"}, main_)[0] == 403


def test_replacing_a_key(base, stripe):
    keys = buy(base, stripe)["keys"]
    after = call(f"{base}/api/account/reset", {"slot": 2}, keys[0])[1]["keys"]
    assert after[2] != keys[2] and after[:2] + after[3:] == keys[:2] + keys[3:]
    assert call(f"{base}/api/account", key=keys[2])[0] == 401 and call(f"{base}/api/account", key=after[2])[0] == 200
    for slot in (5, -1, "0", True):
        assert call(f"{base}/api/account/reset", {"slot": slot}, keys[0])[0] == 404


def test_unpaid_old_or_made_up_payments_give_nothing(base, stripe):
    session = stripe.pay(session="cs_test_unpaid0001")
    stripe.sessions[session]["payment_status"] = "unpaid"
    assert call(f"{base}/api/plans/claim", {"session": session})[0] == 402
    assert call(f"{base}/api/plans/claim", {"session": stripe.pay(session="cs_test_old0000001", age=2 * 86400)})[0] == 410
    for bad in ("cs_test_doesnotexist", "../subscriptions/sub_1", "", None):
        assert call(f"{base}/api/plans/claim", {"session": bad})[0] == 404


def test_ended_plan_stops_working(base, stripe):
    key = buy(base, stripe)["keys"][1]
    store = billing.accounts()
    assert call(f"{base}/api/analyze/file", b"x", key)[0] == 202
    stripe.subs["sub_1"]["status"] = "canceled"
    assert call(f"{base}/api/analyze/file", b"x", key)[0] == 202  # trusted for a few hours
    store.db.execute("UPDATE accounts SET checked = 0")
    code, r = call(f"{base}/api/analyze/file", b"x", key)
    assert code == 402 and r["error"]["code"] == "plan_ended"


def test_stripe_outage_does_not_lock_people_out(base, stripe):
    key = buy(base, stripe)["keys"][0]
    stripe.down = True
    billing.accounts().db.execute("UPDATE accounts SET checked = 0")
    assert call(f"{base}/api/analyze/file", b"x", key)[0] == 202
    billing.accounts().db.execute("UPDATE accounts SET period_end = ?", (time.time() - 4 * 86400,))
    assert call(f"{base}/api/analyze/file", b"x", key)[0] == 402  # but not for ever


def test_monthly_checks_run_out_and_failures_are_free(base, stripe, fake_models):
    fake_models(1, 1)
    key = buy(base, stripe, plan="personal")["keys"][0]
    code, job = call(f"{base}/api/analyze/file", b"not a picture", key)
    finish(base, job)
    time.sleep(0.1)
    store = billing.accounts()
    assert store.used("sub_1") == 0
    store.db.execute("INSERT OR REPLACE INTO usage VALUES ('sub_1', ?, 299)", (store.month(),))
    assert call(f"{base}/api/screen", jpeg(phone_screen()), key)[0] == 200
    code, r = call(f"{base}/api/screen", jpeg(phone_screen()), key)
    assert code == 402 and r["error"]["code"] == "quota"


def test_owner_sees_customers_and_gives_free_plans(base, stripe):
    buy(base, stripe)
    assert call(f"{base}/api/owner/gift", {"plan": "personal", "note": "Sam"}, OWNER)[0] == 200
    r = call(f"{base}/api/account", key=OWNER)[1]
    gift = next(c for c in r["customers"] if c["email"] == "Sam")
    assert r["owner"] and len(r["customers"]) == 2
    assert call(f"{base}/api/analyze/file", b"x", gift["main_key"])[0] == 202
    assert call(f"{base}/api/owner/end-gift", {"id": "sub_1"}, OWNER)[0] == 400
    call(f"{base}/api/owner/end-gift", {"id": gift["id"]}, OWNER)
    assert call(f"{base}/api/analyze/file", b"x", gift["main_key"])[0] == 402
    assert call(f"{base}/api/analyze/file", b"x", OWNER)[0] == 202  # the owner is never limited


def test_keys_survive_a_restart_and_are_not_stored_readably(base, stripe, monkeypatch):
    keys = buy(base, stripe)["keys"]
    monkeypatch.setattr(billing, "_accounts", None)
    assert call(f"{base}/api/account", key=keys[0])[1]["keys"] == keys
    stored = b"".join(p.read_bytes() for p in config.DATA_DIR.iterdir())
    assert not any(k.encode() in stored for k in keys)


def test_portal_and_config(base, stripe):
    key = buy(base, stripe)["keys"][0]
    assert call(f"{base}/api/account/portal", {}, key)[1]["url"].startswith("https://")
    assert stripe.requests[-1][1]["customer"] == "cus_1"
    c = call(f"{base}/api/config")[1]
    assert c["needs_key"] and [p["monthly"] for p in c["plans"]] == [499, 999, 2499]
    assert "sk_test" not in json.dumps(c)


def test_everything_is_off_without_stripe(base, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "")
    assert call(f"{base}/api/config")[1]["plans"] == []
    assert call(f"{base}/api/plans/checkout", {"plan": "team"})[0] == 404


def test_free_checks_without_a_key(base, stripe, photo, tmp_path, monkeypatch):
    photo.save(tmp_path / "a.jpg")
    data = (tmp_path / "a.jpg").read_bytes()
    _, bad = call(f"{base}/api/analyze/file", b"not a picture")
    finish(base, bad)
    time.sleep(0.1)
    assert [call(f"{base}/api/analyze/file", data)[0] for _ in range(4)] == [202, 202, 202, 402]  # the failure was free
    assert call(f"{base}/api/screen", jpeg(phone_screen()))[0] == 401   # the phone app needs a key
    assert call(f"{base}/api/analyze/file", data, "lp-wrong")[0] == 401  # a wrong key is not a free visitor
    time.sleep(1)
    assert list(config.TEMP_DIR.iterdir()) == []                        # refused uploads are deleted too
    monkeypatch.setattr(config, "FREE_CHECKS", 0)
    assert call(f"{base}/api/analyze/file", data)[0] == 401


def test_site_links_are_off_when_selling(base, stripe, monkeypatch):
    monkeypatch.setattr(config, "ENABLE_SITES", False)
    key = buy(base, stripe)["keys"][0]
    _, job = call(f"{base}/api/analyze/link", {"url": "https://youtu.be/x"}, key)
    assert finish(base, job)["error"]["code"] == "sites_off"


def page(url):
    import urllib.request
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=20) as r:
        return r.read().decode()


def test_buying_needs_agreement_and_shows_the_renewal(base, stripe):
    assert call(f"{base}/api/plans/checkout", {"plan": "team"})[1]["error"]["code"] == "not_agreed"
    assert not stripe.requests
    call(f"{base}/api/plans/checkout", {"plan": "team", "agreed": True})
    form = stripe.requests[-1][1]
    assert "Renews at $24.99 every month until you cancel" in form["custom_text[submit][message]"]
    assert len(form["custom_text[submit][message]"]) < 1200 and form["subscription_data[metadata][agreed_at]"]


def test_policies_name_the_seller(base, stripe):
    for name in ("terms", "refunds", "privacy"):
        text = page(f"{base}/{name}")
        assert "Smith &amp; Co" in text and "help@example.com" in text and "{" not in text
    assert "the State of Texas" in page(f"{base}/terms") and "$24.99 a month" in page(f"{base}/terms")
    assert "14 days" in page(f"{base}/refunds")


@pytest.mark.parametrize("gone", list(SELLER))
def test_nothing_is_sold_without_policies(base, stripe, monkeypatch, gone):
    key = buy(base, stripe)["keys"][0]
    monkeypatch.setattr(config, gone, "")
    assert call(f"{base}/api/config")[1]["plans"] == [] and call(f"{base}/api/config")[1]["policies"] == ["privacy"]
    assert call(f"{base}/api/plans/checkout", {"plan": "team", "agreed": True})[0] == 404
    assert call(f"{base}/api/account", key=OWNER)[1]["missing"] == [gone]
    assert call(f"{base}/terms")[0] == 404 and "Loupe checks your files" in page(f"{base}/privacy")
    assert call(f"{base}/api/account", key=key)[0] == 200  # existing customers keep their keys


def test_ended_accounts_are_deleted(base, stripe):
    key = buy(base, stripe)["keys"][0]
    store = billing.accounts()
    assert call(f"{base}/api/owner/delete", {"id": "sub_1"}, OWNER)[0] == 400  # not while it is active
    assert call(f"{base}/api/owner/delete", {"id": "sub_1"}, key)[0] == 403
    old = time.time() - 91 * 86400
    store.db.execute("UPDATE accounts SET period_end = ?, checked = 0", (old,))
    store.tidy()
    assert store.get("sub_1")  # Stripe says it was renewed
    stripe.subs["sub_1"] |= {"status": "canceled", "current_period_end": old}
    store.db.execute("UPDATE accounts SET period_end = ?, checked = 0", (old,))
    store.tidy()
    assert not store.get("sub_1") and call(f"{base}/api/account", key=key)[0] == 401
    assert store.db.execute("SELECT count(*) FROM keys").fetchone()[0] == 0
