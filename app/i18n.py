"""Languages: English and Spanish (Puerto Rico).

How it works:
* Text in templates is wrapped like {{ _("Log in") }}, and in Python like _("Log in").
* The Spanish for each sentence lives in app/translations/es/LC_MESSAGES/messages.po:
  msgid is the English, msgstr is the Spanish. Edit msgstr to change a translation, then
  restart the site (the .po file is compiled automatically on start-up).
* Which language a visitor sees: the EN | ES switch in the header (saved on their account),
  or else their browser's language.

To add a language later: add it to LANGUAGES, copy the es folder to the new code and translate.
"""
import os
from datetime import date, datetime

from babel.dates import format_date, format_datetime
from flask import Blueprint, redirect, request, session, url_for
from flask_babel import Babel, get_locale, gettext as babel_gettext
from flask_login import current_user

# code -> (name shown in the switch, Babel locale used for translations and dates)
LANGUAGES = {"en": ("English", "en_US"), "es": ("Español", "es_PR")}
DEFAULT = "en"

bp = Blueprint("i18n", __name__)
babel = Babel()

# Date patterns per language (Babel / CLDR pattern letters).
DATE_FORMATS = {
    "en": {"day": "MMM d", "short": "MMM d, yy", "medium": "MMM d, y", "long": "MMMM d, y",
           "month": "MMMM", "month_year": "MMMM y", "month_day": "MMMM d", "datetime": "MMM d, y HH:mm"},
    "es": {"day": "d MMM", "short": "d MMM yy", "medium": "d MMM y", "long": "d 'de' MMMM 'de' y",
           "month": "MMMM", "month_year": "MMMM 'de' y", "month_day": "d 'de' MMMM", "datetime": "d MMM y HH:mm"},
}


def current_language():
    """"en" or "es" for this request (English outside a web request, e.g. in tests)."""
    from flask import has_request_context
    if not has_request_context():
        return DEFAULT
    # ?lang=es shows one page in that language without changing the visitor's choice, so search
    # engines can find the Spanish Home page at its own address.
    chosen = request.args.get("lang") if request.args.get("lang") in LANGUAGES else session.get("lang")
    if not chosen and getattr(current_user, "is_authenticated", False):
        chosen = current_user.locale
    if chosen not in LANGUAGES:
        chosen = request.accept_languages.best_match(list(LANGUAGES))
    return chosen if chosen in LANGUAGES else DEFAULT


def _select_locale():
    return LANGUAGES[current_language()][1]


def fdate(value, style="medium"):
    """{{ some_date|fdate("long") }}: a date written the way the visitor's language writes it."""
    if not value:
        return ""
    lang = current_language()
    pattern = DATE_FORMATS[lang][style]
    locale = LANGUAGES[lang][1]
    if isinstance(value, datetime) and style == "datetime":
        return format_datetime(value, pattern, locale=locale)
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return format_date(value, pattern, locale=locale)


def compile_translations(app):
    """Turn each messages.po into the messages.mo file the site reads. Runs on every start-up,
    so editing a .po file and restarting is all it takes."""
    from babel.messages.mofile import write_mo
    from babel.messages.pofile import read_po

    root = os.path.join(app.root_path, "translations")
    for lang in os.listdir(root) if os.path.isdir(root) else []:
        po = os.path.join(root, lang, "LC_MESSAGES", "messages.po")
        mo = po[:-2] + "mo"
        if os.path.exists(po) and (not os.path.exists(mo) or os.path.getmtime(mo) < os.path.getmtime(po)):
            with open(po, "rb") as f:
                catalog = read_po(f, locale=lang)
            with open(mo, "wb") as f:
                write_mo(f, catalog)


def init_i18n(app):
    compile_translations(app)
    babel.init_app(app, locale_selector=_select_locale)
    app.jinja_env.filters["fdate"] = fdate
    app.jinja_env.filters["term"] = term
    app.register_blueprint(bp)

    @app.context_processor
    def language_helpers():
        return {"lang": current_language(), "languages": LANGUAGES, "get_locale": get_locale}


@bp.get("/language/<code>")
def switch(code):
    """The EN | ES switch in the header."""
    if code in LANGUAGES:
        session["lang"] = code
        if getattr(current_user, "is_authenticated", False):
            from .models import db
            current_user.locale = code
            db.session.commit()
    target = request.args.get("next", "")
    if not (target.startswith("/") and not target.startswith("//") and "\\" not in target):
        target = url_for("main.home")
    return redirect(target)


def tr(text, **values):
    """gettext that also works outside a web request (tests, scripts).

    Outside a request there is no visitor language, so the English text is used."""
    from flask import has_request_context
    if has_request_context():
        return babel_gettext(text, **values)
    return text % values if values else text


def N_(text):
    """Marks a stored English value so it lands in the translation file;
    the |term filter translates it when a page shows it."""
    return text


# Values saved in the database in English. Pages show them through |term.
TERMS = [
    N_("Not started"), N_("In Progress"), N_("Completed"),
    N_("Open"), N_("In progress"), N_("Closed"),
    N_("milestone"), N_("task"), N_("subtask"),
    N_("Manage closely"), N_("Keep satisfied"), N_("Keep informed"), N_("Monitor"),
]


def term(value):
    return babel_gettext(value) if value else value
