"""Write .env.demo with random secrets for the demo on this laptop (compose.demo.yml).

    uv run python deploy/demo_env.py

An existing file is never changed. Git ignores it. To let the AI review applications, put your own
key from https://console.groq.com/keys after GROQ_API_KEY=.
"""

import json
import secrets
import sys
from pathlib import Path

DEFAULT_PATH = Path(".env.demo")


def content() -> str:
    officers = {name: secrets.token_urlsafe(24) for name in ("officer-a", "officer-b")}
    return "\n".join(
        [
            "# Random secrets for the demo on this laptop. Never commit this file.",
            f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}",
            f"SESSION_SECRET={secrets.token_urlsafe(32)}",
            f"BUREAU_ACCESS_KEY={secrets.token_urlsafe(24)}",
            f"OFFICER_KEYS='{json.dumps(officers)}'",
            "# Your own key. Without it every application is referred to an officer.",
            "GROQ_API_KEY=",
            "",
        ]
    )


def main(path: Path = DEFAULT_PATH) -> int:
    try:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(content())
    except FileExistsError:
        print(f"{path} already exists and was not changed.")
        return 0
    print(f"{path} was written. Put your GROQ_API_KEY in it to use the AI.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
