# Roadmap

Work one item at a time. Tick it off when it's done and tested.

## Phase 1: Working MVP skeleton (done)
- [x] Project folder, Flask app, SQLite database
- [x] All 6 pages with their blocks
- [x] EVM calculations + tests
- [x] Claude coach on Resources, Issues, Risks pages
- [x] Project Plans: Excel-style editable sheet, status drop list, time-based progress bars
- [x] Confetti celebration when a row changes to Completed
- [x] Generate Plan: Claude drafts milestones, tasks and subtasks from a project description
- [x] Home: gold script intro over a starfield, log in box, Free / Pro / Premium plan cards, upgrade page (payments pending)
- [x] Finance: ROI inputs/results, owner daily rates tied to plan tasks, expense log, budget burndown, earned value

## Phase 2: Your content (needs you, not code)
- [x] Home: blog block removed; methodology shows a monthly sentence from the Life Projects book (`app/quotes.py`)
- [ ] Home block 3: write the Caicem PM methodology (phases, principles)
- [ ] Review the Spanish book quotes (draft translations in `app/translations/es/LC_MESSAGES/messages.po`)
- [ ] Review the 3 coach prompts in `app/claude_client.py` so Claude speaks your methodology
- [x] Pick brand colours / logo (Ivory design: Caribbean Integrity charcoal + gold)

## Phase 3: Make it a product
- [x] User accounts: sign up, log in, log out, Continue with Google; each customer sees only their own data
- [x] Password reset by email (link printed in the terminal until email is set up)
- [x] Wrong-password limit: 5 wrong passwords for an email (or 20 from one internet address) pause logging in for 15 minutes; a password reset unlocks it
- [x] Multiple projects per account: project menu in the header, Projects page (create, rename, delete); Free 1, Pro 5, Premium 20
- [x] Edit items on Issues/Risks/Stakeholders: click a cell, it saves by itself; score and grid update live; stakeholders can be deleted
- [x] Subscriptions with Stripe: Pro $4.99 and Premium $9.99 (checkout, billing portal, pages locked by plan)
- [x] Enforce monthly Claude limits per account (Free 0; Pro 10 plans / 200 questions; Premium 30 plans / 300 questions)
- [x] Log real Claude cost per account: every answer is saved with its tokens and cost; owner-only "Claude costs" page by month (ADMIN_EMAILS)
- [x] PDF reports (Premium): project status report and finance report, saved from the print window
- [x] Timeline baselines (Premium): Save baseline, compare drop-down, finish variance per row, slipped/new/removed rows, baseline history
- [x] Finance baseline (Premium): budget, ROI, NPV and payback variance; burndown, PV, EV, CPI/SPI measured against the baseline
- [x] Spanish (Puerto Rico): EN | ES switch, every page, emails, dates, chart, PDF reports; Claude answers and Stripe checkout in Spanish

## Phase 4: Go live
- [x] Google Search Console: add the site, submit /sitemap.xml (SEO basics are done on the Home page)
- [x] Move from SQLite to PostgreSQL (DATABASE_URL; all tests pass on PostgreSQL)
- [x] ProxyFix behind Render (TRUST_PROXY=1), so the wrong-password limit sees each visitor's real internet address
- [x] Render setup in render.yaml (gunicorn, PostgreSQL, https, /healthz); checklist in docs/GO_LIVE.md
- [x] Follow docs/GO_LIVE.md: buy caicempm.com, create the Blueprint on Render, connect the domain
  (live at https://www.caicempm.com; Google sign-in and Stripe test payments work)
- [ ] Before real money (GO_LIVE step 8): mail for password resets, lawyer review of /privacy and
  /terms, Stripe live mode, live Anthropic key
- [x] Privacy policy and terms of service (/privacy, /terms, English and Spanish) — draft: have a lawyer review before taking real payments

## Phase 5: Android and iPhone
- [x] Step 1: every page works on a phone (bottom tab bar, Menu button, sideways-scrolling
  spreadsheets with a fixed name column, 44px tap targets, no zoom-in when typing)
- [x] Step 2: installable web app (PWA): logo icon, splash screen, opens without browser bars,
  offline page, "Install the app" button (Android) and steps (iPhone), English and Spanish
- [ ] Try the installed app on a real Android phone and iPhone: Google sign-in, Stripe payment,
  Print PDF
- [ ] Step 3: store apps (Google Play, App Store) with Capacitor

## Later ideas
- Gantt chart view of the task list
- Import/export Excel
- EVM trend chart over time
- Claude remembers the project (feeds tasks, risks, issues as context)
