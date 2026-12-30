"""Terms, refund policy and privacy policy, filled in with the seller's details.

They describe what this code really does, so change them together with the code:
what is stored (billing.py), how long (config.py), and what is logged (main.py).
Set BUSINESS_NAME, SUPPORT_EMAIL and GOVERNING_LAW. Have a lawyer read them before
relying on them; they are a careful starting point, not legal advice.
"""
from __future__ import annotations

from html import escape

from . import billing, config

UPDATED = "December 29, 2026"  # change with every edit: it is stored with each purchase


def selling_details() -> bool:
    return not config.missing_seller_details()


def names() -> list[str]:
    """The pages this server has. Terms and refunds need a named seller."""
    return ["privacy", "terms", "refunds"] if selling_details() else ["privacy"]


def _list(*items: str) -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def _contact() -> str:
    if not config.SUPPORT_EMAIL:
        return "the person who gave you this address"
    mail = escape(config.SUPPORT_EMAIL, quote=True)
    return f'<a href="mailto:{mail}">{mail}</a>'


def _dollars(cents: int) -> str:
    return f"${cents / 100:.2f}"


def _terms() -> tuple[str, str]:
    seller, days = escape(config.BUSINESS_NAME), config.REFUND_DAYS
    prices = _list(*(f"{p.name}: {_dollars(p.monthly)} a month or {_dollars(p.yearly)} a year, {p.checks:,} checks a month, "
                     f"{p.keys} {'key' if p.keys == 1 else 'keys'}" for p in billing.PLANS.values()))
    return "Terms of service", f"""
<p class="lead">These terms are an agreement between you and {seller} (“we”). They cover this website and the Loupe apps when they use this server. By using it or buying a plan, you agree to them.</p>
<h2>What Loupe does, and does not do</h2>
<p>Loupe estimates how likely it is that a photo or video was made by AI. <strong>A result is an estimate, not proof.</strong> Loupe misses many AI pictures and sometimes flags real ones. Our measured error rates are on the page where you choose a plan.</p>
<p>Do not use a result as the only reason to accuse, punish, hire, fire, refuse or pay someone, or for any decision with a legal, medical, financial or safety effect. Check other evidence too.</p>
<h2>Who can use it</h2>
<p>You must be at least 13 to use Loupe, and at least 18 to buy a plan.</p>
<h2>Your files</h2>
<p>Your files stay yours. You let us process them only to give you a result. Send only files and links that you are allowed to share with us. The <a href="/privacy">privacy policy</a> says how they are handled.</p>
<h2>Fair use</h2>
<p>Please do not:</p>
{_list("send anything illegal, including any sexual material that involves a minor", "use Loupe to harass, stalk or defame someone",
       "overload the service, get around its limits, or try to break into it", "sell, rent or publish your keys",
       "present a result as proof, or as a certificate from us")}
<p>We may stop access for breaking these rules. If we end your plan for any other reason, we refund the unused part.</p>
<h2>Plans, renewal and cancelling</h2>
{prices}
<p><strong>Plans renew automatically</strong> at the price you signed up for, every month or every year, until you cancel. Tax may be added where the law requires it.</p>
<p>Cancel online at any time: open <strong>My plan</strong>, then <strong>Cancel or change card</strong>. Or write to {_contact()}. Your keys work until the end of the period you paid for. You can get a full refund within {days} days as described in the <a href="/refunds">refund policy</a>.</p>
<p>We will email you at least 30 days before raising your price or making your plan smaller, so that you can cancel first.</p>
<h2>Keys</h2>
<p>All keys on a plan share its monthly checks. Checks reset on the 1st of the month, UTC, and do not carry over. You may give each extra key to one person you know, and they must follow these terms. Keep your main key private, because it can manage the plan. Replace a key that has leaked.</p>
<h2>The service</h2>
<p>We work to keep Loupe running, but it can be slow, wrong or unavailable. It is provided “as is” and “as available”, without warranties of any kind, including implied warranties of merchantability, fitness for a particular purpose and non-infringement, as far as the law allows.</p>
<p>We may change or close the service. If we close it, we refund the unused part of paid plans.</p>
<h2>Limits on liability</h2>
<p>As far as the law allows, we are not liable for indirect, incidental, special or consequential damages, or for lost profits, data or reputation. Our total liability is limited to what you paid us in the 12 months before the claim, or $50 if that is more. Nothing here limits rights or liability that the law does not allow to be limited.</p>
<h2>The software</h2>
<p>Loupe’s code is open source, and its <a href="{escape(config.SOURCE_URL, quote=True)}">own license</a> covers the code. These terms cover the service on this server.</p>
<h2>Law and changes</h2>
<p>The laws of {escape(config.GOVERNING_LAW)} apply, apart from its rules on choosing another law. You keep the consumer rights that your home state or country gives you.</p>
<p>If we change these terms in a way that matters to a paid plan, we will email you at least 30 days before. The date at the bottom shows the latest version.</p>
<h2>Contact</h2>
<p>{seller}, {_contact()}</p>"""


def _refunds() -> tuple[str, str]:
    days = config.REFUND_DAYS
    return "Refund policy", f"""
<p class="lead">Not happy with your plan? Tell us within {days} days of paying and you get all of that payment back. You do not need a reason.</p>
<h2>What you can get back</h2>
{_list(f"<strong>Your first payment</strong>, monthly or yearly: a full refund within {days} days.",
       f"<strong>A yearly renewal</strong>: a full refund within {days} days of the renewal.",
       "<strong>A monthly renewal</strong>: not refunded, but you can cancel at any time to stop the next one.",
       "<strong>A mistake</strong>, such as being charged twice or after you cancelled: a full refund, whenever you notice.",
       "<strong>If we close the service</strong> or end your plan without you breaking the terms: the unused part.")}
<p>If the law where you live gives you more than this, you get that instead.</p>
<h2>How to ask</h2>
<p>Write to {_contact()} from the email address you paid with. Please do not send your card number or your keys.</p>
<p>We aim to answer within 3 business days. The money goes back to the card you paid with. Banks usually take 5 to 10 business days to show it.</p>
<p>When a payment is refunded, that plan ends and all its keys stop working.</p>
<h2>Cancelling</h2>
<p>To stop future payments, open <strong>My plan</strong>, then <strong>Cancel or change card</strong>. Cancelling does not refund you by itself, so write to us too if you want your money back.</p>
<h2>Contact</h2>
<p>{escape(config.BUSINESS_NAME)}, {_contact()}</p>"""


def _privacy() -> tuple[str, str]:
    who = escape(config.BUSINESS_NAME) or "the person who runs this server"
    minutes = max(1, config.RESULT_TTL // 60)
    selling = selling_details()
    buyer = f"""
<h2>If you buy a plan</h2>
<p>Stripe takes the payment on its own page. <strong>We never see your full card number.</strong> We store:</p>
{_list("your email address, and Stripe’s numbers for you and your plan", "your plan, its dates and whether it is active",
       "how many checks the plan used each month, but never what was checked",
       "what our server needs to recognise your keys, and to find them again if you lose one",
       "with Stripe, the date you agreed to the terms")}
<p>We use this to run your plan, answer you and keep the records that tax law asks for. We delete your account from our server about {config.KEEP_ENDED_DAYS} days after your plan ends. Stripe keeps payment records for as long as the law requires, under <a href="https://stripe.com/privacy">its own privacy policy</a>.</p>""" if selling else ""
    helpers = ["the company that hosts this server, which can see connection details such as your IP address"]
    if selling:
        helpers.append("Stripe, for payments, if you buy a plan")
    if config.ENABLE_LINKS:
        helpers.append("the website behind a link you paste. Our server contacts it, so it sees our address and not yours")
    return "Privacy policy", f"""
<p class="lead">Loupe checks your files and then deletes them. This server is run by {who} (“we”).</p>
<h2>Your photos, videos and links</h2>
{_list("Files are used only to work out your result, and are deleted as soon as the check ends, even if it fails.",
       "Screenshots from the phone app stay in memory and are never written to disk.",
       f"Your result, with small previews, stays in the server’s memory for up to {minutes} minutes so that your browser can fetch it. Then it is gone.",
       "We do not look at your files, train AI on them, share them or sell them.",
       "The checking happens on this server. Your files are not sent to another AI company.")}
<p>Photos can hold hidden details such as the place they were taken. We read some of these details to look for signs of a camera or AI tool, and delete them with the file.</p>
<h2>Your IP address</h2>
<p>We keep IP addresses in memory only, for up to about a day, to limit how many checks one person can run. We do not write them to our database or our logs. The company that hosts the server may keep its own connection logs.</p>
{buyer}
<h2>On your device</h2>
<p>There are no ads, trackers or cookies from us. If you enter a key, your browser or the app remembers it on your device until you remove it. The Android app recognises your voice on the phone, and sends your screen only when you ask for a check. On an iPhone, Apple handles what you say to Siri.</p>
<h2>Who else is involved</h2>
{_list(*helpers)}
<p>We do not sell personal information or share it for advertising. We may disclose what we have if the law requires it, or to stop serious harm. The server may be in another country than you, such as the United States.</p>
<h2>Your choices</h2>
<p>You can ask to see, correct or delete what we hold about you. Write to {_contact()}. We may need to check that it is you, and we aim to answer within 30 days. We will not treat you differently for asking. If you are not happy with our answer, reply and ask us to look again, or contact your state’s attorney general or your data protection authority.</p>
<h2>Children</h2>
<p>Loupe is not meant for children under 13, and we do not knowingly keep information about them.</p>
<h2>Safety and changes</h2>
<p>Connections are encrypted when the address starts with https. No system is perfectly safe, so please do not send anything you could not risk. If we change this policy in a way that matters to you, we will say so here, and email people with a paid plan.</p>
<h2>Contact</h2>
<p>{who[0].upper() + who[1:]}, {_contact()}</p>"""


def page(name: str) -> str:
    title, body = {"terms": _terms, "refunds": _refunds, "privacy": _privacy}[name]()
    others = {"terms": "Terms of service", "refunds": "Refund policy", "privacy": "Privacy policy"}
    links = ", ".join(f'<a href="/{n}">{others[n]}</a>' for n in names() if n != name)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}: Loupe</title>
  <meta name="color-scheme" content="light dark">
  <meta name="theme-color" content="#dce4df" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#061a11" media="(prefers-color-scheme: dark)">
  <link rel="icon" href="/icon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/app.css">
</head>
<body>
  <div class="page">
    <header class="top"><a class="brand" href="/"><img src="/icon.svg" alt="" width="28" height="28">Loupe</a></header>
    <main class="policy">
      <h1>{title}</h1>
      {body}
    </main>
    <footer>
      <p>Last updated {UPDATED}</p>
      <p>{links + ", " if links else ""}<a href="/">back to Loupe</a></p>
    </footer>
  </div>
</body>
</html>
"""
