"""All Claude calls go through this one file.

Each page has its own "coach" system prompt. Edit the prompts here to shape
how Claude answers inside Caicem PM.
"""
import json
import os

from datetime import datetime

import anthropic
from flask_babel import gettext as _

# Generate Plan uses the strongest model; the coaches use Sonnet, which costs about half
# as much per answer and keeps Pro and Premium profitable even at their monthly limits.
PLAN_MODEL = "claude-opus-5-5"
COACH_MODEL = "claude-sonnet-5-5"

COACHES = {
    "people": (
        "You are a project management coach inside the Caicem PM app. The user is a "
        "project manager asking how to handle a difficult person on a specific project. "
        "Give practical, respectful, step-by-step advice: what to say, when, and how to "
        "follow up. Ask one clarifying question if the situation is unclear."
    ),
    "issue": (
        "You are a project issue-resolution coach inside the Caicem PM app. Guide the "
        "user through: 1) defining the issue and its impact, 2) root cause, 3) options, "
        "4) recommended action with owner and date, 5) who to communicate it to. "
        "Be concise and practical."
    ),
    "risk": (
        "You are a project risk-management coach inside the Caicem PM app. Guide the "
        "user through: identify, assess probability and impact (1-5), choose a response "
        "strategy (avoid, transfer, mitigate, accept, or for opportunities exploit, "
        "share, enhance), define triggers, owner and contingency. Be concise."
    ),
}


# Dollars per million tokens (input, output), to print what each call costs in the terminal.
# US dollars per million tokens (input, output), from Anthropic's price list. The two models the
# site uses come first; the others are what Claude may hand an answer to if those decline.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5": (5.00, 25.00), "claude-opus-4-8": (5.00, 25.00), "claude-sonnet-5": (2.00, 10.00),
}
CACHE_WRITE = 1.25   # cache writes cost 1.25x the input price
CACHE_READ = 0.05    # cache reads cost 1/20 of the input price ($0.20 on Opus 5.5, $0.10 on Sonnet 5.5)


# Added to the instructions so Claude answers in the language the customer uses the site in.
LANGUAGE_NOTE = {
    "es": "Write your whole answer in Spanish as spoken in Puerto Rico, using standard project "
          "management terms in Spanish (e.g. 'logro mayor' for a milestone, tarea, línea base, valor ganado).",
}
PLAN_LANGUAGE_NOTE = {
    "es": "Write every name and every owner role in Spanish as used in Puerto Rico "
          "(e.g. Gerente de Proyecto, Desarrollador, Patrocinador).",
}


def _language():
    """The site language of the current visitor ("en" outside a web request)."""
    try:
        from .i18n import current_language
        return current_language()
    except RuntimeError:  # not inside a web request (e.g. a script)
        return "en"


def _with_language(system, notes):
    note = notes.get(_language())
    return f"{system}\n\n{note}" if note else system


class ClaudeError(Exception):
    """A problem talking to Claude, with a message that's safe to show the user."""


def _client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ClaudeError(_("Claude is not set up yet: add ANTHROPIC_API_KEY to your .env file."))
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment


def _send(model, kind="questions", **request):
    """Send one request to Claude, turning API failures into friendly ClaudeErrors."""
    try:
        response = _client().beta.messages.create(
            model=model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **request,
        )
    except anthropic.AuthenticationError:
        raise ClaudeError(_("Claude rejected the API key. Check ANTHROPIC_API_KEY in your .env file."))
    except anthropic.RateLimitError:
        raise ClaudeError(_("Claude is busy right now. Please try again in a minute."))
    except anthropic.APIStatusError as e:
        # The full reason (e.g. "credit balance is too low") goes to your terminal, not to customers.
        print(f"[Claude] error {e.status_code} from {model}: {e.message}", flush=True)
        raise ClaudeError(_("Claude returned an error (%(code)s). Please try again.", code=e.status_code))
    except anthropic.APIConnectionError:
        raise ClaudeError(_("Could not reach Claude. Check your internet connection."))

    _log_cost(model, response, kind)
    if response.stop_reason == "refusal":
        raise ClaudeError(_("Claude couldn't help with that request. Try rephrasing it."))
    if response.stop_reason == "max_tokens":
        raise ClaudeError(_("Claude's answer was too long and got cut off. Try a shorter description."))
    return "".join(b.text for b in response.content if b.type == "text")


def call_cost(model, usage, asked_for=None):
    """What one answer cost in US dollars, from the token counts Claude reports."""
    price_in, price_out = PRICES.get(model, PRICES.get(asked_for, (0, 0)))
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    return (usage.input_tokens * price_in + usage.output_tokens * price_out
            + cache_write * price_in * CACHE_WRITE + cache_read * price_in * CACHE_READ) / 1_000_000


def _save_call(kind, model, usage, cost):
    """Remember the call against the logged-in account (skipped outside a web request)."""
    from flask import has_request_context
    from flask_login import current_user
    from .models import ClaudeCall, db
    if not has_request_context():
        return
    try:
        user_id = current_user.id if current_user.is_authenticated else None
        db.session.add(ClaudeCall(user_id=user_id, at=datetime.now(), kind=kind, model=model,
                                  input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                                  cost_usd=cost))
        db.session.commit()
    except Exception as e:  # a bookkeeping problem must never lose the customer's answer
        db.session.rollback()
        print(f"[Claude] couldn't save the cost: {e}", flush=True)


def _log_cost(asked_for, response, kind="questions"):
    """One line per call in the terminal, and one row in the database for the costs page."""
    usage = response.usage
    cost = call_cost(response.model, usage, asked_for)
    _save_call(kind, response.model, usage, cost)
    print(f"[Claude] {response.model}: {usage.input_tokens:,} tokens in, {usage.output_tokens:,} out, "
          f"about ${cost:.3f} ({response.stop_reason})", flush=True)


def ask_claude(coach: str, question: str, context: str = "") -> str:
    """Send one coaching question to Claude and return the text answer (raises ClaudeError)."""
    content = f"Project context:\n{context}\n\nQuestion:\n{question}" if context else question
    return _send(
        COACH_MODEL,
        system=_with_language(COACHES[coach], LANGUAGE_NOTE),
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": content}],
    )


# ---- Generate Plan ----------------------------------------------------------

PLANNER_PROMPT = (
    "You are an experienced project manager inside the Caicem PM app. From the user's "
    "project description, build a realistic, general project plan as milestones, each "
    "with tasks, and subtasks where they add clarity.\n"
    "- Use 3 to 7 milestones that follow the project's natural phases in order.\n"
    "- Give each milestone 2 to 6 tasks; add 0 to 4 subtasks only to tasks that need breaking down.\n"
    "- Names are short and action-oriented, like a line in MS Project.\n"
    "- owner is a role (e.g. Project Manager, Developer, Sponsor), never a made-up person's name.\n"
    "- start_offset_days counts calendar days from the project start (day 0). "
    "duration_days is the length in calendar days (at least 1).\n"
    "- Tasks fit inside their milestone's dates, and subtasks inside their task's dates. "
    "Sequence work realistically; tasks may overlap when they can run in parallel.\n"
    "- If the description gives a deadline or overall duration, fit the plan to it."
)


def _item_schema(child_key=None, child_schema=None):
    props = {
        "name": {"type": "string"},
        "owner": {"type": "string"},
        "start_offset_days": {"type": "integer"},
        "duration_days": {"type": "integer"},
    }
    if child_key:
        props[child_key] = {"type": "array", "items": child_schema}
    return {"type": "object", "properties": props,
            "required": list(props), "additionalProperties": False}


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "milestones": {
            "type": "array",
            "items": _item_schema("tasks", _item_schema("subtasks", _item_schema())),
        }
    },
    "required": ["milestones"],
    "additionalProperties": False,
}


def generate_plan(description: str) -> list[dict]:
    """Ask Claude for a project plan. Returns the list of milestones (with tasks and subtasks)."""
    text = _send(
        PLAN_MODEL, kind="plans",
        system=_with_language(PLANNER_PROMPT, PLAN_LANGUAGE_NOTE),
        output_config={"effort": "medium",
                       "format": {"type": "json_schema", "schema": PLAN_SCHEMA}},
        messages=[{"role": "user", "content": f"Project description:\n{description}"}],
    )
    try:
        milestones = json.loads(text)["milestones"]
    except (ValueError, KeyError):
        raise ClaudeError(_("Claude's plan came back in an unexpected format. Please try again."))
    if not milestones:
        raise ClaudeError(_("Claude didn't return any milestones. Try adding more detail."))
    return milestones
