"""Keep the Spanish translations in step with the code.

Run from the project folder after adding or changing text in templates or Python files:

    python tools/translations.py

It finds every piece of text marked for translation (_(), ngettext(), tr(), N_(), _l()),
writes them to app/translations/messages.pot, and updates
app/translations/es/LC_MESSAGES/messages.po:

* translations already in messages.po are kept;
* new text is added with an empty msgstr "" for you (or Claude) to fill in;
* text that no longer exists in the code is removed.

At the end it lists the new text still waiting for a Spanish translation. The test
test_every_spanish_line_is_translated fails until each one is filled in.
"""
import os
import subprocess
import sys

from babel.messages.pofile import read_po, write_po

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POT = os.path.join(ROOT, "app", "translations", "messages.pot")
PO = os.path.join(ROOT, "app", "translations", "es", "LC_MESSAGES", "messages.po")

HEADER = ("# Spanish (Puerto Rico) translations for Caicem PM.\n"
          "# How to edit: change the text inside msgstr \"...\" (never msgid), keep every %(name)s as is,\n"
          "# save, and restart the site. Lines marked \"Book quote\" are draft translations to review.\n")


def extract():
    subprocess.run([sys.executable, "-m", "babel.messages.frontend", "extract", "-F", "babel.cfg",
                    "-k", "_l", "-k", "N_", "-k", "tr", "-k", "ngettext:1,2", "--no-location",
                    "--sort-output", "-o", POT, "."], cwd=ROOT, check=True, capture_output=True)


def update():
    with open(PO, "rb") as f:
        old = read_po(f, locale="es_PR")
    with open(POT, "rb") as f:
        new = read_po(f, locale="es_PR")
    new.project, new.language_team = "Caicem PM", "Español (Puerto Rico)"

    missing = []
    for message in new:
        if not message.id:
            continue
        before = old.get(message.id)
        if before is not None and before.string:
            message.string = before.string
            message.auto_comments = before.auto_comments
        strings = message.string if isinstance(message.string, tuple) else (message.string,)
        if not all(strings):
            missing.append(message.id)
    removed = [m.id for m in old if m.id and m.id not in new]

    with open(PO, "wb") as f:
        write_po(f, new, width=100, no_location=True, sort_output=True)
    _tidy_header()
    return missing, removed


def _tidy_header():
    """Spanish needs only "one" and "other" for our counts, and the header stays short."""
    with open(PO, encoding="utf-8") as f:
        text = f.read()
    start = text.index('msgid ""')
    text = HEADER + text[start:]
    text = text.replace('"Plural-Forms: nplurals=3; plural=(n == 1 ? 0 : n != 0 && n % 1000000 == 0 ? 1 : 2);\\n"',
                        '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"')
    text = text.replace('msgstr[2] ""\n', "")
    text = text.replace('"Project-Id-Version: Caicem PM VERSION\\n"', '"Project-Id-Version: Caicem PM\\n"')
    for line in ('"Report-Msgid-Bugs-To: EMAIL@ADDRESS\\n"\n', '"PO-Revision-Date: YEAR-MO-DA HO:MI+ZONE\\n"\n',
                 '"Last-Translator: FULL NAME <EMAIL@ADDRESS>\\n"\n'):
        text = text.replace(line, "")
    text = text.replace("#, fuzzy\n" + 'msgid ""', 'msgid ""')
    with open(PO, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    extract()
    missing, removed = update()
    if removed:
        print(f"Removed {len(removed)} line(s) no longer in the code.")
    if missing:
        print(f"{len(missing)} line(s) need a Spanish translation in {os.path.relpath(PO, ROOT)}:")
        for msgid in missing:
            print("  -", msgid if isinstance(msgid, str) else " / ".join(msgid))
    else:
        print("Every line has a Spanish translation.")
