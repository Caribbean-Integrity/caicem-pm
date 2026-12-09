# Caicem PM

Project management subscription website (Free, Pro $4.99/month, Premium $9.99/month), built in Python (Flask).

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env        # then put your Anthropic API key in .env
python run.py               # open http://127.0.0.1:5000
python -m pytest            # run the tests
```

## Folder map

```
caicem-pm/
├── run.py                  start the website
├── app/
│   ├── __init__.py         app setup (database, config)
│   ├── models.py           database tables (tasks, finance, stakeholders, issues, risks)
│   ├── routes.py           one function per page
│   ├── finance.py          ROI, valuation, cost per owner, burndown and earned value maths
│   ├── claude_client.py    every Claude call + the coach prompts for each page
│   ├── templates/          the HTML for each page (one file per page, blocks marked)
│   └── static/style.css    colours and layout
├── tests/test_app.py       automatic checks
└── docs/ROADMAP.md         what's built, what's next
```

## Pages (MVP blocks)

| Page | Block 1 | Block 2 | Block 3 |
|---|---|---|---|
| Home `/` | Blog / positive messages | Sell the features | Caicem PM methodology |
| Project Plans `/plans` | Excel-style sheet: Name, Start, Finish, Owner, Completion % (time-based colour bar), Status. "Generate Plan" has Claude draft the plan from a description | | |
| Finance `/finance` (Premium) | 1 ROI inputs (initial costs + breakdown, expected benefits, owner daily rates) · 2 ROI results (ROI, payback, NPV, cost per day by owner) | 3 Expense log · 4 Progress (burndown chart, CPI/SPI, forecast) | |
| Resources `/resources` | Claude people coach | Power/interest grid | |
| Issues `/issues` | Issue register | Claude guided resolution | |
| Risks `/risks` | Risk register | Claude guided risk management | |

## Accounts

Every page except Home and the plan pages needs an account, and each account only sees its
own plans, finance, stakeholders, issues, risks and baselines.

* **Your data from before accounts:** the first account you create takes it over automatically.
* **`FLASK_SECRET_KEY`** in `.env` signs the login cookie. Before going live, set it to a long
  random value (for example the output of `python -c "import secrets; print(secrets.token_hex(32))"`)
  and keep it secret. Changing it logs everyone out.
* **On https** (when the site is live) add `CAICEM_HTTPS=1` to `.env` so login cookies are only
  sent over secure connections.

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
