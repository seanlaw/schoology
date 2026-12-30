#!/bin/bash
# Run a pixi task and post its output to Slack.
#
# Usage: github.sh <slack-webhook-url> [pixi-task]
#   pixi-task  grades (default)  the PowerSchool grade summary; always posts
#              check-updates     scores posted in the last 24 hours; posts only
#                                when there is something new
#
# If the task prints nothing (check-updates with no new scores), nothing is
# posted. If the task fails, the error is posted so a broken login gets noticed.
# Needs POWERSCHOOL_USER and POWERSCHOOL_PASS in the environment.
set -uo pipefail

SLACK_WEBHOOK="${1:?usage: github.sh <slack-webhook-url> [pixi-task]}"
TASK="${2:-grades}"
HOSTNAME="Github Actions"

case "$TASK" in
    grades)        TITLE="PowerSchool grades" ;;
    check-updates) TITLE="New scores posted in the last 24 hours" ;;
    *)             echo "Unknown task: $TASK (expected grades or check-updates)" >&2; exit 2 ;;
esac

ERRORS=$(mktemp)
trap 'rm -f "$ERRORS"' EXIT

if OUTPUT=$(pixi run -q "$TASK" 2>"$ERRORS"); then
    STATUS=0
    if [ -z "${OUTPUT//[[:space:]]/}" ]; then
        echo "Nothing new from '$TASK'; not posting to Slack."
        cat "$ERRORS" >&2
        exit 0
    fi
    MESSAGE="Server: $HOSTNAME"$'\n'"*$TITLE*"$'\n```\n'"$OUTPUT"$'\n```'
else
    STATUS=1
    MESSAGE="Server: $HOSTNAME"$'\n'"*$TITLE*: could not fetch grades:"$'\n```\n'"$(tail -n 5 "$ERRORS")"$'\n```'
fi

# Build the JSON with Python so newlines, quotes and box-drawing characters in
# the output are escaped correctly.
PAYLOAD=$(MESSAGE="$MESSAGE" pixi run -q python -c 'import json, os; print(json.dumps({"text": os.environ["MESSAGE"]}))')

if ! curl -sS --fail -X POST -H 'Content-type: application/json' \
        --data "$PAYLOAD" "$SLACK_WEBHOOK" -o /dev/null; then
    echo "Posting to Slack failed" >&2
    exit 1
fi

exit "$STATUS"
