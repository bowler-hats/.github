#!/usr/bin/env python3
"""Session guard before each subagent start (Agent or Task tool): refuses a call that names a Fable model, the most
expensive one, which the owner keeps for the main session. Silent otherwise, and when the event cannot be read; a
failure never blocks a call. Standard library only.

Test: echo '{"tool_input":{"model":"fable"}}' | python3 -I subagent_model.py
"""

import json
import sys


def refused(event):
    given = event.get("tool_input") if isinstance(event, dict) else None
    return isinstance(given, dict) and "fable" in str(given.get("model") or "").lower()


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if refused(event):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": "garde: no subagent runs on Fable. Name another model: opus to judge or "
                                        "review, sonnet for collecting or a mechanical task."}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
