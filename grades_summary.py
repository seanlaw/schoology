"""Print each course's PowerSchool grade (letter and percentage) in one table.

Only reads the summary grades on the PowerSchool home page; no assignment
details are fetched. Logs in fresh each run (credentials from POWERSCHOOL_USER /
POWERSCHOOL_PASS environment variables); nothing is saved.
"""
import asyncio
import sys

import powerschool_login as ps
from powerschool_grades import fetch_summary


def main() -> int:
    if sys.stderr.isatty():
        sys.stderr.write("Logging into PowerSchool…")
        sys.stderr.flush()
    try:
        classes = asyncio.run(fetch_summary())
    except ps.LoginError as e:
        print(f"\r\033[K{e}" if sys.stderr.isatty() else e, file=sys.stderr)
        return 1
    if sys.stderr.isatty():
        sys.stderr.write("\r\033[K")

    graded = [c for c in classes if c["letter"]]
    if not graded:
        print("No course grades posted yet.")
        return 0

    headers = ("Course", "Term", "Grade", "Percentage")
    rows = [(c["course"], c["term"], c["letter"], f"{c['percent']}%") for c in graded]
    w = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    align = ("<", "<", "^", ">")

    def line(cells):
        return "│ " + " │ ".join(f"{v:{a}{n}}" for v, a, n in zip(cells, align, w)) + " │"

    def rule(left, mid, right):
        return left + mid.join("─" * (n + 2) for n in w) + right

    print(rule("┌", "┬", "┐"))
    print(line(headers))
    print(rule("├", "┼", "┤"))
    for r in rows:
        print(line(r))
    print(rule("└", "┴", "┘"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
