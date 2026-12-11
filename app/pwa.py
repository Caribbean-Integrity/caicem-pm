"""Installable app (PWA): Caicem PM on a phone's home screen, like an app from a store.

What makes it installable:
* /manifest.webmanifest tells the phone the app's name, icon, colours and first page, in the
  visitor's language.
* /sw.js (the "service worker") runs in the background on the phone. When there is no internet
  it shows the "You're offline" page instead of the browser's error page. It never stores
  customers' pages or data on the phone: everything else always comes fresh from the site.
* /offline is that page, in English and Spanish (it shows the language last used on the phone).
* The icons and the iPhone splash screens are in app/static/app/, made by
  tools/make_app_images.py from the logo.
"""
import hashlib
import json

from flask import Blueprint, Response, render_template, url_for
from flask_babel import force_locale, gettext as _

from .i18n import LANGUAGES, current_language

bp = Blueprint("pwa", __name__)

BRAND = "#26202f"  # charcoal: the phone's status bar and the splash screen

# iPhone splash screens: (screen width, height in points, pixel ratio). iPhones show the one that
# matches their screen while the app opens. tools/make_app_images.py makes one picture per line.
SPLASH_SIZES = [
    (440, 956, 3),   # 16 Pro Max
    (402, 874, 3),   # 16 Pro
    (430, 932, 3),   # 14 Pro Max, 15 Plus, 15 Pro Max, 16 Plus
    (393, 852, 3),   # 14 Pro, 15, 15 Pro, 16
    (428, 926, 3),   # 12 Pro Max, 13 Pro Max, 14 Plus
    (390, 844, 3),   # 12, 12 Pro, 13, 13 Pro, 14
    (375, 812, 3),   # X, XS, 11 Pro, 12 mini, 13 mini
    (414, 896, 3),   # XS Max, 11 Pro Max
    (414, 896, 2),   # XR, 11
    (414, 736, 3),   # 6s Plus, 7 Plus, 8 Plus
    (375, 667, 2),   # SE (2nd and 3rd generation), 6s, 7, 8
]


def splash_file(w, h, r):
    return f"app/splash-{w * r}x{h * r}.png"


@bp.app_context_processor
def pwa_helpers():
    return {"splash_sizes": SPLASH_SIZES, "splash_file": splash_file, "brand_colour": BRAND}


@bp.get("/manifest.webmanifest")
def manifest():
    lang = current_language()
    icon = lambda name, size, purpose: {"src": url_for("static", filename=f"app/{name}"),  # noqa: E731
                                        "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}
    shortcut = lambda name, endpoint: {"name": name, "url": url_for(endpoint),  # noqa: E731
                                       "icons": [icon("icon-192.png", 192, "any")]}
    data = {
        "id": "/",
        "name": "Caicem PM",
        "short_name": "Caicem PM",
        "description": _("Project management, done with integrity: plans, finance, people, issues and risks."),
        "lang": LANGUAGES[lang][1].replace("_", "-"),
        "dir": "ltr",
        "start_url": url_for("main.plans"),
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": BRAND,
        "theme_color": BRAND,
        "categories": ["business", "productivity"],
        "icons": [icon("icon-192.png", 192, "any"), icon("icon-512.png", 512, "any"),
                  icon("icon-maskable-512.png", 512, "maskable")],
        "shortcuts": [shortcut(_("Project Plans"), "main.plans"), shortcut(_("Issues"), "main.issues"),
                      shortcut(_("Risks"), "main.risks")],
    }
    return Response(json.dumps(data, ensure_ascii=False, indent=1), mimetype="application/manifest+json",
                    headers={"Cache-Control": "no-cache"})


def _offline_texts():
    """The offline page's text in every language: the phone picks one when it shows the page."""
    texts = {}
    for code, (_name, locale) in LANGUAGES.items():
        with force_locale(locale):
            texts[code] = {
                "title": _("You're offline"),
                "body": _("Caicem PM needs an internet connection to open your projects. Check your "
                          "Wi-Fi or mobile data, then try again."),
                "saved": _("Everything you saved before the connection dropped is safe."),
                "retry": _("Try again"),
            }
    return texts


@bp.get("/offline")
def offline():
    return render_template("offline.html", texts=_offline_texts(), default=current_language())


@bp.get("/sw.js")
def service_worker():
    # The version changes whenever the offline page changes, so phones pick up the new one.
    version = hashlib.sha256(render_template("offline.html", texts=_offline_texts(), default="en")
                             .encode()).hexdigest()[:12]
    js = render_template("sw.js", version=version, offline=url_for("pwa.offline"))
    return Response(js, mimetype="application/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
