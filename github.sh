#!/bin/bash
# Post newly posted PowerSchool scores to Slack, followed by the grade summary.
#
# Usage: github.sh <slack-webhook-url>
#
# Runs `pixi run check-updates` (scores posted in the last 24 hours). If it
# prints nothing, there is nothing new and nothing is posted. Otherwise it also
# runs `pixi run grades` and posts both in one message: the new scores first,
# then the grade summary. If check-updates fails (e.g. a broken login), the
# error is posted so it gets noticed.
# Needs POWERSCHOOL_USER and POWERSCHOOL_PASS in the environment.
set -uo pipefail

SLACK_WEBHOOK="${1:?usage: github.sh <slack-webhook-url>}"
HOSTNAME="Github Actions"

ERRORS=$(mktemp)
trap 'rm -f "$ERRORS"' EXIT

code_block() { printf '```\n%s\n```' "$1"; }

if UPDATES=$(pixi run -q check-updates 2>"$ERRORS"); then
    if [ -z "${UPDATES//[[:space:]]/}" ]; then
        echo "No new scores; not posting to Slack."
        cat "$ERRORS" >&2
        exit 0
    fi
    STATUS=0
    MESSAGE="Server: $HOSTNAME"$'\n'"*New scores posted in the last 24 hours*"$'\n'"$(code_block "$UPDATES")"
    if GRADES=$(pixi run -q grades 2>"$ERRORS"); then
        MESSAGE+=$'\n'"*PowerSchool grades*"$'\n'"$(code_block "$GRADES")"
    else
        STATUS=1
        MESSAGE+=$'\n'"*PowerSchool grades*: could not fetch:"$'\n'"$(code_block "$(tail -n 5 "$ERRORS")")"
    fi
else
    STATUS=1
    MESSAGE="Server: $HOSTNAME"$'\n'"Could not check for new scores:"$'\n'"$(code_block "$(tail -n 5 "$ERRORS")")"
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
