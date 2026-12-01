"""All Claude calls go through this one file.

Each page has its own "coach" system prompt. Edit the prompts here to shape
how Claude answers inside Caicem PM.
"""
import os

import anthropic

MODEL = "claude-opus-5-5"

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


def ask_claude(coach: str, question: str, context: str = "") -> str:
    """Send one question to Claude and return the text answer."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return "Claude is not set up yet: add ANTHROPIC_API_KEY to your .env file."
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment

    content = f"Project context:\n{context}\n\nQuestion:\n{question}" if context else question
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=COACHES[coach],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError:
        return "Claude rejected the API key. Check ANTHROPIC_API_KEY in your .env file."
    except anthropic.RateLimitError:
        return "Claude is busy right now. Please try again in a minute."
    except anthropic.APIStatusError as e:
        return f"Claude returned an error ({e.status_code}). Please try again."
    except anthropic.APIConnectionError:
        return "Could not reach Claude. Check your internet connection."

    if response.stop_reason == "refusal":
        return "Claude couldn't help with that request. Try rephrasing it."
    return "".join(b.text for b in response.content if b.type == "text")
