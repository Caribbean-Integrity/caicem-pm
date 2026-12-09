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
