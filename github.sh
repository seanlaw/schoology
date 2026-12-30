#!/bin/bash
# Post the PowerSchool grade summary to Slack.
# Usage: github.sh <slack-webhook-url>
# Needs POWERSCHOOL_USER and POWERSCHOOL_PASS in the environment.
set -uo pipefail

SLACK_WEBHOOK="${1:?usage: github.sh <slack-webhook-url>}"
HOSTNAME="Github Actions"

ERRORS=$(mktemp)
trap 'rm -f "$ERRORS"' EXIT

if GRADES=$(pixi run -q grades 2>"$ERRORS"); then
    STATUS=0
    MESSAGE="Server: $HOSTNAME"$'\n```\n'"$GRADES"$'\n```'
else
    STATUS=1
    MESSAGE="Server: $HOSTNAME"$'\nCould not fetch grades:\n```\n'"$(tail -n 5 "$ERRORS")"$'\n```'
fi

# Build the JSON with Python so newlines, quotes and box-drawing characters in
# the table are escaped correctly.
PAYLOAD=$(MESSAGE="$MESSAGE" pixi run -q python -c 'import json, os; print(json.dumps({"text": os.environ["MESSAGE"]}))')

if ! curl -sS --fail -X POST -H 'Content-type: application/json' \
        --data "$PAYLOAD" "$SLACK_WEBHOOK" -o /dev/null; then
    echo "Posting to Slack failed" >&2
    exit 1
fi

exit "$STATUS"
