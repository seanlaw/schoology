"""Print PowerSchool assignments whose score was entered or changed in the last
24 hours, in the same layout as `pixi run assignments`.

The cutoff is relative to when this runs. PowerSchool's scoreentrydate is in
the district's local time (America/Detroit), so it is converted before
comparing; the result is the same on a machine in any time zone.

Only updates that carry a score or a flag (missing, late, exempt…) are listed.
Sync re-saves (an automated sync re-saving an old score, see update_source.py)
are hidden by default; each listed score shows its likely source.

When there is nothing to list, a note goes to stderr and stdout stays empty,
so a caller (github.sh) can tell there is nothing to report.

Usage: check_updates.py [--hours N] [--all]
  --hours N  look-back window in hours (default 24)
  --all      also list scores judged to be sync re-saves

Logs in fresh each run (credentials from POWERSCHOOL_USER / POWERSCHOOL_PASS
environment variables); nothing is saved.
"""
import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import powerschool_login as ps
from powerschool_grades import COLUMNS, fetch, summary, table_rows
from table import print_table
from update_source import RESAVE, classify

POWERSCHOOL_TZ = ZoneInfo("America/Detroit")


def entered_at(row):
    """The row's score entry time as an aware datetime, or None."""
    try:
        naive = datetime.strptime(row["entered"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, ValueError):
        return None
    return naive.replace(tzinfo=POWERSCHOOL_TZ)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hours", type=float, default=24,
                        help="look-back window in hours (default 24)")
    parser.add_argument("--all", action="store_true",
                        help="also list scores judged to be sync re-saves")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.hours)

    tty = sys.stderr.isatty()
    if tty:
        sys.stderr.write("Checking PowerSchool for updated scores…")
        sys.stderr.flush()
    try:
        rows = asyncio.run(fetch())
    except ps.LoginError as e:
        print(f"\r\033[K{e}" if tty else e, file=sys.stderr)
        return 1
    if tty:
        sys.stderr.write("\r\033[K")

    sources = classify(rows)  # judged against the whole semester's save times
    recent = [r for r in rows if (t := entered_at(r)) and cutoff <= t <= now + timedelta(minutes=5)
              and (r["grade"] or r["flags"])]  # saved with no score or flag: nothing posted
    for r in recent:
        r["source"] = sources.get(r["assignment_id"], ("", ""))[0]
    hidden = [] if args.all else [r for r in recent if r["source"] == RESAVE]
    recent = [r for r in recent if r not in hidden]

    window = f"{args.hours:g} hour{'s' if args.hours != 1 else ''}"
    note = (f" ({len(hidden)} sync re-save{'s' if len(hidden) != 1 else ''} hidden; "
            f"use --all to show)") if hidden else ""
    if not recent:
        print(f"No teacher updates in the last {window}.{note}", file=sys.stderr)
        return 0

    recent.sort(key=lambda r: r["entered"], reverse=True)
    columns = COLUMNS + [("entered", "Updated"), ("source", "Source")]
    # Group by course, in the order the courses appear in PowerSchool.
    order = list(dict.fromkeys((r["course"], r["term"]) for r in rows))
    for key in order:
        group = [r for r in recent if (r["course"], r["term"]) == key]
        if not group:
            continue
        g = group[0]
        print(summary({"course": g["course"], "term": g["term"],
                       "letter": g["term_letter"], "percent": g["term_percent"]}))
        print_table(list(table_rows(group)), columns)
        print()
    if note:
        print(note.strip(" ()").capitalize() + ".", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
