# Sell access to your server

Loupe can sell keys on its own. People pick a plan, pay on Stripe's page, and get their keys right away. It is off until you turn it on.

| Plan | Monthly | Yearly | Keys | Checks a month, shared |
|---|---|---|---|---|
| Personal | $4.99 | $49.90 | 1 | 300 |
| Friends | $9.99 | $99.90 | 5 | 1,000 |
| Team | $24.99 | $249.90 | 15 | 4,000 |

Without a key, visitors get 3 free checks a day on the website, and none in the phone apps. Change this with `FREE_CHECKS`. Change
plans and prices in `PLANS` in [`billing.py`](../backend/app/billing.py). Existing customers keep the price they signed up for, but a
change to the number of keys or checks applies to everyone.

## Turn it on

1. Create an account at [stripe.com](https://stripe.com) and finish its business details.
2. Give the server storage that survives restarts, and set `DATA_DIR` to its folder. On Railway, add a **volume** at `/data`, then set
   `DATA_DIR` to `/data` and `RAILWAY_RUN_UID` to `0`.
3. Set `SUPPORT_EMAIL` to an address your customers can write to.
4. In Stripe, turn on **test mode** and copy the **secret key**, which starts with `sk_test_`. Set it as `STRIPE_SECRET_KEY` on the server.
   Treat it like a password: never put it in the code or a message.
5. Buy a plan on your site with Stripe's test card, `4242 4242 4242 4242`, any future date and any code. You should see your keys.
6. When you are ready, replace the test key with the live one, which starts with `sk_live_`. Test customers stop working then.

There are no products or webhooks to set up in Stripe.

## Day to day

- **Your own page:** save your `ACCESS_KEY` on the website and open **My plan** to see customers, give someone a free plan, or find a lost key.
  Before giving out a lost key, make sure the request comes from the email address on the account.
- **Refunds:** do these in Stripe. Cancel the subscription there too, or its keys keep working.
- **After a change in Stripe**, keys follow within six hours. If a renewal fails, they keep working for three more days.
- **Backups:** if the storage is lost, all customer keys stop working. Turn on backups for the volume if your plan has them.

## Before you charge real money

- **Write terms, a refund rule and a privacy policy**, and check what your location requires for subscriptions and sales tax. Stripe
  asks for some of this. This guide is not legal advice.
- **Be honest about accuracy.** The pricing page shows the measured numbers. Update them if you change the models.
- **Tune on your own pictures.** The scoring was tuned on OpenFake, which is licensed for non-commercial use. Before selling, get advice
  on whether that affects you, or re-tune with pictures you have the rights to, using `scripts/evaluate.py`.
- **Check the model licenses** in [THIRD_PARTY.md](../THIRD_PARTY.md).
- **Anyone can run this code for free** under its license. What you sell is the convenience of a server that just works.
