# Going live on Render at caicempm.com

The code is ready: `render.yaml` tells Render how to run the site (production web server, a
PostgreSQL database, https, health check). These are the steps only you can do, in order.
Tick them off as you go. Plan about two hours, spread over a day because of the waits.

**Monthly cost:** about $7 (website) + about $6 (database) on Render, about $12 a year for the
domain, plus your Claude usage (see the owner-only **Claude costs** page).

**Golden rule:** keys and passwords go only into Render's dashboard (or your local `.env`).
Never into GitHub, the chat or an email.

---

## 1. Buy caicempm.com

Buy it at any registrar, for example Cloudflare Registrar (sells at cost) or Namecheap. Turn on
auto-renew and the free privacy protection. You'll come back to its **DNS** page in step 5.

## 2. Make a separate Anthropic key for the live site

At <https://console.anthropic.com> → **API keys**, create a key named "Caicem PM live". Keeping
it separate from the one on your computer means you can see live usage on its own, and turn it
off without breaking your computer copy. Under **Limits**, set a monthly spend limit you're
comfortable with.

## 3. Create the site on Render (test mode first)

1. Sign up at <https://render.com> with **GitHub**, and allow Render to see the `caicem-pm`
   repository.
2. **New → Blueprint**, choose `caicem-pm`. Render reads `render.yaml` and shows the website
   `caicem-pm` and the database `caicem-pm-db`.
3. Render asks for the secret values. Fill them in now (you can change any of them later under
   the website's **Environment** tab):

   | Name | What to put |
   | --- | --- |
   | `ANTHROPIC_API_KEY` | the live key from step 2 |
   | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | the same as in your `.env` (step 6 adds the new address) |
   | `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_PREMIUM` | your **test** values (`sk_test_...`) for now |
   | `STRIPE_WEBHOOK_SECRET` | leave empty until step 7 |
   | `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` | the same as in your `.env` |
   | `FREE_PREMIUM_EMAILS`, `ADMIN_EMAILS` | your own email, as in your `.env` |

   `DATABASE_URL`, `FLASK_SECRET_KEY`, `SITE_URL`, `CAICEM_HTTPS` and `TRUST_PROXY` fill in
   by themselves.
4. Click **Apply**. The first build takes a few minutes. When the website shows **Live**, open
   its `https://caicem-pm-....onrender.com` address: the Home page should appear.
   Adding `/healthz` to that address should show `{"ok": true}`.

If Render reports a problem with `render.yaml`, copy the message to me and I'll fix the file.

## 4. Try it on the onrender.com address

Sign up with your own email, make a project, add plan rows, a risk and a stakeholder, switch to
Español. Everything you do now is saved in the live database.

(Google sign-in won't work on this temporary address. That's expected, and step 6 fixes it for
caicempm.com.)

## 5. Connect caicempm.com

1. Render → website `caicem-pm` → **Settings → Custom Domains → Add**: add `caicempm.com`,
   then `www.caicempm.com`.
2. Render shows the DNS records to create (an `A` record for `caicempm.com` and a `CNAME` for
   `www`). Add exactly those at your registrar's DNS page from step 1.
3. Wait until Render shows both as **Verified** with a certificate (minutes to a few hours).
   Then `https://www.caicempm.com` is your site, with the padlock. Render forwards
   `caicempm.com` to `www.caicempm.com`, so www is the site's main address (`SITE_URL`).
   On GoDaddy: a CNAME can't go on the root (`@`), so edit the existing "Parked" `A` record to
   Render's address instead, and edit the existing `www` CNAME rather than adding a second one.
   Don't make the site forward www itself: with Render forwarding the other way, visitors
   would bounce between the two addresses for ever.

## 6. Google sign-in on the new address

Google Cloud Console → **APIs & Services**:
1. **Credentials** → your OAuth client → **Authorized redirect URIs** → add
   `https://www.caicempm.com/login/google/callback` (keep the `127.0.0.1` one for your computer).
2. **OAuth consent screen** → add `caicempm.com` under **Authorized domains**, put
   `https://www.caicempm.com/privacy` as the privacy policy link and `https://www.caicempm.com/terms`
   as the terms link, and **Publish app** so anyone can sign in (while it's in "Testing", only
   the test users you listed can).

## 7. Stripe webhook (still in test mode)

Stripe dashboard (Test mode on) → **Developers → Webhooks → Add endpoint**:
* URL: `https://www.caicempm.com/billing/webhook` (with www: Stripe doesn't follow forwarding)
* Events: `checkout.session.completed`, `customer.subscription.created`,
  `customer.subscription.updated`, `customer.subscription.deleted`

Copy its **Signing secret** (`whsec_...`) into Render → **Environment** →
`STRIPE_WEBHOOK_SECRET` (add the variable if it isn't listed), and save (Render restarts the
site by itself).

If **Continue to secure payment** says it couldn't open the page, Render → **Logs** →
search `Stripe checkout failed`: the last line gives Stripe's reason. Seen so far: a product ID
(`prod_...`) where the price ID (`price_...`) belongs, and a missing product tax code (README,
"Payments with Stripe").

Test with a second account that isn't in `FREE_PREMIUM_EMAILS`: **Get Pro**, pay with the test
card `4242 4242 4242 4242`, and check the account shows PRO.

## 8. Before taking real money

* **Privacy policy and terms:** the pages are at `/privacy` and `/terms`. They are a careful
  draft, not legal advice: have a lawyer in Puerto Rico review them (the text is in
  `app/templates/legal/`), and change `LEGAL_UPDATED` in `app/routes.py` whenever it changes.
  In Stripe → **Settings → Public details**, add both links.
* In Stripe, finish the account activation (business details, bank account).
* Switch Stripe out of test mode and create the two products again (live mode has its own
  products, with the same SaaS tax code). In Render → **Environment**, replace `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO`,
  `STRIPE_PRICE_PREMIUM` with the live values, and create the webhook from step 7 again in live
  mode for its live `whsec_...`.
* Make one real $4.99 payment with your own card, check it works, and refund it from Stripe.

## 9. Tell Google about the site

<https://search.google.com/search-console> → **Add property** → **Domain** → `caicempm.com`.
Google gives you a `TXT` record to add at your registrar. Once verified, open **Sitemaps** and
submit the full address
`https://www.caicempm.com/sitemap.xml` (a Domain property refuses `sitemap.xml` on its own).
Listing in search results takes days to weeks.

## 10. Day-to-day

* **Updates:** every time we merge to `main`, Render rebuilds and the new version goes live by
  itself in a few minutes. If a build fails, the old version keeps running.
* **Backups:** check the database's **Recovery** tab in Render to see which backups your plan
  keeps, and how to restore one.
* **Logs:** Render → website → **Logs** shows errors as they happen; copy anything strange to me.
* **Your computer copy** keeps using its own `caicem.db` file and test keys. It never touches the
  live database.
