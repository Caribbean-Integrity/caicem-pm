# Working on Caicem PM

Caicem PM is a project-management subscription website (Free, Pro $4.99, Premium $9.99) by
Caribbean Integrity Management Corp, built with Flask. `README.md` explains every feature and
setting, `docs/ROADMAP.md` shows what's done and what's next, and `docs/GO_LIVE.md` is the
checklist for the live site (Render, caicempm.com).

## The owner

- This is their first code project. Explain in plain words, avoid jargon, and say what they
  need to do on their own computer (usually `git pull`, sometimes
  `python -m pip install -r requirements.txt`, then restart the site).
- They like to see the result: take screenshots of new or changed pages (sample data, run the
  app and use Playwright) and send them.
- When there's a real choice (pricing, wording, a service to pay for), recommend one option and
  ask. Small technical choices: decide, then mention them.

## Rules that always apply

- **Never merge into `main` until the owner says "merge it".** Work on a new branch for each
  piece of work, push the branch, show the result, and ask whether to merge.
- **Secrets never go in the chat, in GitHub or in any file that's committed.** API keys,
  passwords, the Google client secret, Stripe keys and mail passwords live only in `.env`
  (gitignored) on their computer and in Render's Environment settings. Never ask them to paste
  one into the chat; never print one.
- Don't send the owner's personal details (such as their email addresses) to outside services.
- Don't put AI model names or IDs in commits, code comments or docs.

## Git routine

- Branch: `git checkout -b <short-topic>` from an up-to-date `main`.
- Push: `git -c push.negotiate=true push -u origin <branch>` (retry a few times on network errors).
- On "merge it":
  1. `git fetch origin main`, and check that `main` is already inside the branch
     (`git merge-base --is-ancestor origin/main <branch>`); if not, rebase the branch first.
  2. `git checkout main && git merge --ff-only <branch>`
  3. `python -m pytest -q` must pass.
  4. `git push origin main`, then `git branch -d <branch>`.
  5. Tell the owner to `git pull` and restart. They delete the remote branch on GitHub themselves.

## Every change

- **Tests:** add tests for new behaviour in `tests/test_app.py`; `python -m pytest -q` must pass
  before pushing. Database-related changes: also run the suite on PostgreSQL with
  `TEST_DATABASE_URL` (README, "Going live").
- **Database changes:** new tables are created by `db.create_all()` at start-up. New columns on
  existing tables go in `NEW_COLUMNS` in `app/__init__.py`. The live site is PostgreSQL: keep
  SQL portable, and never break existing customers' data.
- **Every account sees only its own data, and only its open project's data:** use `mine(Model)`
  (or `in_project`) to read and `**owner_fields()` to create rows; add a test that another
  account gets 404.
- **English and Spanish (Puerto Rico, informal "tú"):** every piece of text the visitor sees
  must be translatable.
  - Templates: `{{ _("Text") }}`, `{{ ngettext("%(num)d item", "%(num)d items", n) }}`.
    A literal % inside translated text is written `%%`.
  - Python inside a request: `_()` from flask_babel. Python that may run outside a request
    (finance, baselines, models, quotes): `tr()` from `app/i18n.py`.
  - Values saved in the database in English (statuses, quadrants, levels): mark with `N_()`,
    show with the `|term` filter.
  - Dates: the `|fdate("day"|"short"|"medium"|"long"|"month"|"month_year"|"month_day"|"datetime")`
    filter, never `strftime` in templates. Money stays in US format ($1,234).
  - Then run `python tools/translations.py`, fill in each empty `msgstr ""` it lists in
    `app/translations/es/LC_MESSAGES/messages.po` (keep every `%(name)s` exactly), and check the
    Spanish page too. `test_every_spanish_line_is_translated` fails until all are filled in.
  - The Privacy Policy and Terms are whole pages per language in `app/templates/legal/`
    (`*_en.html`, `*_es.html`). Change both, and update `LEGAL_UPDATED` in `app/routes.py`.
- **Docs:** update `README.md` for anything the owner needs to know or set up, and tick or add
  items in `docs/ROADMAP.md`.
- **Commits:** clear message saying what changed for the owner, committed as
  `git -c user.name="Caicem PM" -c user.email="noreply@anthropic.com" commit`.
