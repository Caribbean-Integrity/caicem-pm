# Caicem PM

Project management subscription website (Free, Pro $4.99/month, Premium $9.99/month), built in Python (Flask).

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env        # then put your Anthropic API key in .env
python run.py               # open http://127.0.0.1:5000
python -m pytest            # run the tests
```

## Working with Claude

`CLAUDE.md` holds the working rules Claude reads at the start of every new chat (never merge
without "merge it", keys never in the chat, every text in English and Spanish...). To pick up
where you left off, open a new chat with this repository and say what you'd like to do next,
for example "let's continue going live".

## Folder map

```
caicem-pm/
├── run.py                  start the website on your computer
├── CLAUDE.md               working rules Claude reads in every new chat
├── render.yaml             how Render runs the live site (web server + PostgreSQL)
├── app/
│   ├── __init__.py         app setup (database, settings, live-site security)
│   ├── models.py           database tables (accounts, projects, plans, finance, registers...)
│   ├── routes.py           one function per page, plus SEO, legal pages and /healthz
│   ├── auth.py             sign up, log in, Google sign-in, forgot password, wrong-password limit
│   ├── billing.py          plans, monthly Claude limits, Stripe payments
│   ├── projects.py         more than one project per account
│   ├── admin.py            owner-only Claude costs page
│   ├── finance.py          ROI, valuation, cost per owner, burndown and earned value maths
│   ├── baselines.py        saved copies of the plan and their variances
│   ├── claude_client.py    every Claude call + the coach prompts for each page
│   ├── i18n.py             languages: the EN | ES switch and date formats
│   ├── pwa.py              installable app: app details (manifest), offline page, service worker
│   ├── translations/es/    the Spanish text (messages.po)
│   ├── templates/          the HTML for each page; legal/ holds the Privacy Policy and Terms
│   └── static/             style.css, sheet.js (save-as-you-type tables), charts, favicon,
│                           caicem-meditations-privacy.html (the phone app's privacy policy, linked in the footer)
├── tools/translations.py   refresh the Spanish file after changing text
├── tools/make_app_images.py  make the app icons and iPhone splash screens from the logo
├── babel.cfg               tells the translation tool where to find text
├── tests/test_app.py       automatic checks
└── docs/                   ROADMAP.md (what's built, what's next), GO_LIVE.md (live-site checklist)
```

## Pages (MVP blocks)

| Page | Block 1 | Block 2 | Block 3 |
|---|---|---|---|
| Home `/` | Blog / positive messages | Sell the features | Caicem PM methodology |
| Project Plans `/plans` | Excel-style sheet: Name, Start, Finish, Owner, Completion % (time-based colour bar), Status. "Generate Plan" has Claude draft the plan from a description | | |
| Finance `/finance` (Premium) | 1 ROI inputs (initial costs + breakdown, expected benefits, owner daily rates) · 2 ROI results (ROI, payback, NPV, cost per day by owner) | 3 Expense log · 4 Progress (burndown chart, CPI/SPI, forecast) | |
| Resources `/resources` | Claude people coach | Power/interest grid | |
| Issues `/issues` | Issue register, editable like a spreadsheet (score colours: red high, amber medium, green low) | Issue Management: Claude helps analyze (Analyze button) | |
| Risks `/risks` | Risk register, editable like a spreadsheet; score = probability × impact | Risk Management: Claude helps analyze (Analyze button) | |

## Phones and tablets

Every page works on a phone (checked on iPhone and Android screen sizes, in English and Spanish):

* **Tab bar:** on screens narrower than 760px the page links (Plans, Finance, Resources, Issues,
  Risks) move to a bar at the bottom of the screen, like a phone app.
* **Menu button:** the project menu, your plan, Claude costs and Log out open from **Menu** at the
  top right. Logged-out visitors see **Log in** there instead.
* **Spreadsheets** (plan, issues, risks, stakeholders) scroll sideways inside their box, and the
  name column stays in place so you always know which row you're editing.
* **Easy to tap:** on touch screens every button, box and link is at least 44px tall (Apple's and
  Google's guideline), and text boxes use 16px text so iPhones don't zoom in when you tap one.
* The phone rules are at the end of `app/static/style.css` ("Phones and tablets"); the PDF reports'
  phone rules are at the end of `app/static/report.css`.


Every page except Home and the plan pages needs an account, and each account only sees its
own plans, finance, stakeholders, issues, risks and baselines.

* **Your data from before accounts:** the first account you create takes it over automatically.
* **`FLASK_SECRET_KEY`** in `.env` signs the login cookie. Before going live, set it to a long
  random value (for example the output of `python -c "import secrets; print(secrets.token_hex(32))"`)
  and keep it secret. Changing it logs everyone out.
* **On https** (when the site is live) add `CAICEM_HTTPS=1` to `.env` so login cookies are only
  sent over secure connections.

### Wrong-password limit

After 5 wrong passwords for one email within 15 minutes, logging in to that email pauses until
15 minutes have passed (the right password is refused too, so guessing can't continue). One
internet address gets 20 wrong tries across all emails. Choosing a new password through
"Forgot password?" unlocks it straight away. The numbers are at the top of `app/auth.py`.

### Google sign-in

1. Go to <https://console.cloud.google.com/>, create a project (for example "Caicem PM").
2. **APIs & Services → OAuth consent screen**: choose *External*, fill in the app name, your support
   email and your domain, and add the scopes `openid`, `email` and `profile`.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**, type *Web application*.
4. Under **Authorized redirect URIs** add exactly the address you use, plus `/login/google/callback`:
   * on your computer: `http://127.0.0.1:5000/login/google/callback`
   * when live: `https://<your domain>/login/google/callback`
5. Copy the **Client ID** and **Client secret** into `.env` as `GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET`, then restart `python run.py`.

Open the site at the same address you registered (`127.0.0.1`, not `localhost`), or Google will
refuse the sign-in.

### Forgot password and sending email

"Forgot password?" emails a link that works once, for 1 hour. Using it logs the account out on
every other device. The page gives the same reply whether or not an email has an account, and
sends at most one email per minute per account.

**Until email is set up**, the email is printed in the terminal where `python run.py` is running,
so you can copy the link from there while testing on your computer.

To send real emails with your Google Workspace (caicem.com) mailbox:

1. Turn on **2-Step Verification** for that Google account (myaccount.google.com → Security).
2. Create an **App password** (myaccount.google.com → Security → App passwords). Google shows a
   16-letter password once. If App passwords is missing, 2-Step Verification is still off, or
   your Workspace admin has to allow 2-Step Verification for your organisation.
3. Add these lines to `.env` (never to GitHub or the chat), then restart `python run.py`:

   ```
   MAIL_SERVER=smtp.gmail.com
   MAIL_PORT=587
   MAIL_USERNAME=<your caicem.com address>
   MAIL_PASSWORD=<the 16-letter app password>
   MAIL_FROM=Caicem PM <your caicem.com address>
   ```

Any other email provider works the same way with its own SMTP server details (for port 465
add `MAIL_USE_SSL=1`). When the site is live, also set `SITE_URL=https://<your domain>` so the
links in emails point to the live site.

## Plans and payments

| Plan | Price | Unlocks |
|---|---|---|
| Free | $0 | Project Plans, Issues, Risks, Stakeholders. No Claude, so a free account never costs you anything. |
| Pro | $4.99/month | Generate Plan (10 a month) and the Claude coaches (200 questions a month) |
| Premium | $9.99/month | Pro with 30 plans and 300 questions a month, plus Finance and Baselines |

Prices, limits and the lists on the plan cards all live in `PLANS` in `app/billing.py`.
Claude limits reset on the 1st of each month. A Claude call that fails isn't counted.
Each customer sees their plan and this month's usage by clicking their name at the top right.

**You and your team** don't need to pay: put your emails in `FREE_PREMIUM_EMAILS` in `.env`,
separated by commas, and those accounts get Premium.

### Search engines (SEO)

The Home page has a search title and description, a link preview for social media, Google
structured data (what Caicem PM is, its prices, who makes it), and an English and a Spanish
address (`/` and `/?lang=es`). `/robots.txt` and `/sitemap.xml` tell search engines what to list;
every logged-in page says "noindex" so customers' pages never show up in Google. Links use
`SITE_URL` from `.env`, so set it to the real address before going live, then add the site to
Google Search Console and submit `/sitemap.xml`.

### Projects

Each account can have several projects. Each project has its own plan, baselines, finance,
stakeholders, issues and risks. The menu next to EN | ES in the header switches projects, and
**Manage projects…** opens `/projects` to create, rename or delete one. Free accounts get 1
project, Pro 5 and Premium 20 (`"projects"` in `PLANS`, `app/billing.py`). Claude's monthly limits
are per account, not per project. Data saved before projects existed moves into the first project
("My project") automatically.

### Claude costs (owner only)

Every Claude answer is saved with the account that asked, the model, the tokens and the cost
(from Anthropic's list prices in `PRICES` in `app/claude_client.py`). To see them, put your
email in `.env`, restart, and a gold **Claude costs** link appears in the header:

```
ADMIN_EMAILS=you@yourcompany.com
```

The page (`/admin/claude-costs`) shows each month: cost per account, what they pay, and the cost
as a share of that. Everyone else gets "page not found".

### PDF reports (Premium)

**Print PDF** on Project Plans and **Print report** on Finance open a report in a new tab and
show the print window. Choose **Save as PDF** as the printer (on Windows it may be called
*Microsoft Print to PDF*). The reports use the baseline picked in the "Compare with" box.

* **Project status report:** progress, plan with a timeline bar for every row, baseline
  variance, open issues and top risks.
* **Finance report:** ROI, budget, baseline vs now, earned value, burndown chart, cost by owner
  and expenses.

### Payments with Stripe

Stripe hosts the payment page, so card numbers never touch Caicem PM. Start in **test mode**:
everything works the same, with fake cards and no real money.

1. Create an account at <https://dashboard.stripe.com> and keep **Test mode** switched on (top right).
2. **Product catalog → Add product**, twice:
   * "Caicem PM Pro", recurring, **$4.99 per month**
   * "Caicem PM Premium", recurring, **$9.99 per month**

   Give both the product tax code **Software as a service (SaaS) - business use**
   (`txcd_10103001`): Stripe's Managed Payments (Stripe collects and pays the sales tax, on by
   default for new accounts) refuses to open the payment page without it.

   Open each product, click its price, and copy the **Price ID** (starts with `price_`, not the
   product's `prod_`).
3. **Developers → API keys**: copy the **Secret key** (starts with `sk_test_`).
4. **Settings → Billing → Customer portal**: click **Save** (or **Activate**) once. Under
   *Subscriptions*, allow customers to **cancel** and to **switch plans** between Pro and Premium.
5. Add them to `.env` (never to GitHub or the chat) and restart `python run.py`:

   ```
   STRIPE_SECRET_KEY=sk_test_...
   STRIPE_PRICE_PRO=price_...
   STRIPE_PRICE_PREMIUM=price_...
   ```

6. Try it: log in with an account that isn't in `FREE_PREMIUM_EMAILS`, choose **Get Pro**, and
   pay with the test card `4242 4242 4242 4242`, any future date and any CVC.

**Webhook (needed when the site is live):** Stripe uses it to tell the site about renewals,
failed payments and cancellations. On your computer it's optional: the plan page asks Stripe
for the latest state each time you open it.
* Live site: **Developers → Webhooks → Add endpoint**, URL `https://<your domain>/billing/webhook`,
  events `checkout.session.completed`, `customer.subscription.created`,
  `customer.subscription.updated` and `customer.subscription.deleted`. Copy its **Signing secret**
  (`whsec_...`) into `STRIPE_WEBHOOK_SECRET`.
* On your computer (optional): install the Stripe CLI and run
  `stripe listen --forward-to 127.0.0.1:5000/billing/webhook`. It prints a `whsec_...` secret
  for `.env`.

**Going live:** switch the dashboard out of test mode, create the two products again and put the
live keys (`sk_live_...`) and live price IDs in the live site's `.env`.

## Going live (Render, caicempm.com)

The live site runs on [Render](https://render.com) from `render.yaml`: gunicorn as the web server,
PostgreSQL as the database (`DATABASE_URL`), https only, and a health check at `/healthz`.
Follow the checklist in [docs/GO_LIVE.md](docs/GO_LIVE.md).

To run the tests against PostgreSQL instead of SQLite (the tests empty that database first, so
never point this at the live one):

```
TEST_DATABASE_URL=postgresql+psycopg://user@localhost/caicem_test python -m pytest
```

## Languages (English and Spanish)

The site speaks English and Puerto Rico Spanish. Visitors switch with **EN | ES** in the
header; the choice is saved on their account. First-time visitors get their browser's language.
In Spanish, Claude answers in Spanish, Stripe's payment page opens in Spanish, and dates read
"15 de marzo de 2027".

**Fix or improve a Spanish sentence:** open `app/translations/es/LC_MESSAGES/messages.po`, find the
English line (`msgid`), change the Spanish under it (`msgstr`), keep every `%(name)s` exactly as is,
save and restart the site. The book quotes in that file are marked "Book quote: draft translation":
please review those.

**After adding or changing English text in a page**, wrap it like `{{ _("New text") }}` (in Python:
`_("New text")`), then refresh the Spanish file:

```bash
python tools/translations.py
```

It keeps every existing translation, removes lines no longer used, and lists the new lines: they
appear in `messages.po` with an empty `msgstr ""` for you to fill in. The test
`test_every_spanish_line_is_translated` fails until every line has its Spanish version.
