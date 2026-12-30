"""Print every assignment score from the PowerSchool parent portal.

Each course prints one summary line (name, grade, percentage) followed by its
assignment table.

Logs in fresh each run via powerschool_login.py (credentials from
POWERSCHOOL_USER / POWERSCHOOL_PASS environment variables). No cookies or
session state are saved.
"""
import asyncio
import re
import sys
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright

import powerschool_login as ps
from table import print_table


# Each S1/S2 grade link on the home page, with the course name from its row.
LINKS_JS = r"""
() => [...document.querySelectorAll("a[href*='scores.html']")].map(a => {
  const row = a.closest('tr');
  const cell = row && row.querySelector('td.table-element-text-align-start');
  const textNode = cell && [...cell.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
  const course = textNode ? textNode.textContent.replace(/\s+/g, ' ').trim() : '';
  // A grade link reads "A<br>97": letter and percentage are separate text nodes.
  const parts = [...a.childNodes].filter(n => n.nodeType === 3)
    .map(n => n.textContent.trim()).filter(Boolean);
  const graded = parts.length === 2;
  return {href: a.getAttribute('href'), course,
          letter: graded ? parts[0] : '', percent: graded ? parts[1] : ''};
})
"""

FLAGS = ["ismissing", "islate", "isexempt", "iscollected", "isincomplete", "isabsent"]


def fmt(x):
    if x is None:
        return ""
    return f"{x:g}" if isinstance(x, float) else str(x)


# PowerSchool answers the assignment lookup much faster for short date ranges,
# so a term is split into this many windows that are queried in parallel.
WINDOWS = 8


def parse_mdy(mdy):
    m, d, y = (int(x) for x in mdy.split("/"))
    return date(y, m, d)


def ps_date(d):
    """date -> '2026-8-31', the format PowerSchool's own page sends."""
    return f"{d.year}-{d.month}-{d.day}"


def windows(beg, end, n):
    """Split [beg, end] into up to n consecutive, non-overlapping day ranges."""
    days = (end - beg).days + 1
    n = max(1, min(n, days))
    cuts = [beg + timedelta(days=days * i // n) for i in range(n + 1)]
    return [(cuts[i], cuts[i + 1] - timedelta(days=1)) for i in range(n - 1)] + [(cuts[n - 1], end)]


def to_row(link, term, sec):
    score = (sec.get("_assignmentscores") or [{}])[0]
    cats = sec.get("_assignmentcategoryassociations") or [{}]
    return {
        "course": link["course"],
        "term": term,
        "term_letter": link["letter"],
        "term_percent": link["percent"],
        "category": cats[0].get("_teachercategory", {}).get("name", ""),
        "title": sec.get("name", ""),
        "due": sec.get("duedate", ""),
        "grade": fmt(score.get("scorepoints")),
        "max": fmt(sec.get("totalpointvalue")),
        "percent": fmt(score.get("scorepercent")),
        "letter": score.get("scorelettergrade") or "",
        "flags": ";".join(f[2:] for f in FLAGS if score.get(f)),
        "counted": "yes" if sec.get("iscountedinfinalgrade") else "no",
        "description": (sec.get("description") or "").strip(),
        # When the score was entered/last changed, in PowerSchool's local time
        # (America/Detroit), e.g. "2026-12-18 13:30:06". Empty if never scored.
        "entered": score.get("scoreentrydate") or "",
        "assignment_id": sec.get("_id"),
    }


async def fetch_class(context, link, term):
    """Rows for one class: read its section id from the raw scores page (no
    rendering), then ask the same JSON endpoint the page itself uses."""
    referer = f"{ps.BASE}/guardian/{link['href']}"
    html = await (await context.request.get(referer)).text()
    section = re.search(r'data-sectionid="(\d+)"', html)
    student = re.search(r"studentFRN = '001(\d+)'", html)
    beg = re.search(r"beginningDate = '([\d/]+)'", html)
    end = re.search(r"endingDate = '([\d/]+)'", html)
    if not (section and student and beg and end):
        return []
    beg, end = parse_mdy(beg.group(1)), parse_mdy(end.group(1))
    # A term that hasn't started has nothing to split up.
    n = WINDOWS if beg <= date.today() else 1

    async def lookup(a, z):
        resp = await context.request.post(
            f"{ps.BASE}/ws/xte/assignment/lookup",
            headers={"Accept": "application/json, text/plain, */*", "Referer": referer},
            data={"section_ids": [int(section.group(1))],
                  "student_ids": [int(student.group(1))],
                  "start_date": ps_date(a), "end_date": ps_date(z)})
        return await resp.json()

    parts = await asyncio.gather(*(lookup(a, z) for a, z in windows(beg, end, n)))
    seen, rows = set(), []
    for part in parts:
        for a in part:
            for sec in a.get("_assignmentsections", []):
                if sec.get("_id") not in seen:
                    seen.add(sec.get("_id"))
                    rows.append(to_row(link, term, sec))
    rows.sort(key=lambda r: r["due"])
    return rows


def term_of(link):
    return parse_qs(urlparse(link["href"]).query).get("fg", [""])[0]


async def fetch(terms=("S1", "S2"), on_classes=None, on_rows=None):
    """Launch a headless browser, log in fresh, and return every assignment row.

    on_classes(classes) is called as soon as login finishes, with each class's
    name, term and grade from the home page; on_rows(index, rows) is called as
    each class's assignments arrive. All classes are fetched in parallel."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await ps.new_context(browser)
            page = await ps.login(context)
            classes = [dict(link, term=term_of(link))
                       for link in await page.evaluate(LINKS_JS) if term_of(link) in terms]
            if on_classes:
                on_classes(classes)

            async def one(i, c):
                rows = await fetch_class(context, c, c["term"])
                if on_rows:
                    on_rows(i, rows)
                return rows

            results = await asyncio.gather(*(one(i, c) for i, c in enumerate(classes)))
        finally:
            await browser.close()
    return [row for rows in results for row in rows]


async def fetch_summary(terms=("S1", "S2")):
    """Log in fresh and return each class's name, term, letter grade and
    percentage straight from the home page, without fetching assignments."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await ps.login(await ps.new_context(browser))
            return [dict(link, term=term_of(link))
                    for link in await page.evaluate(LINKS_JS) if term_of(link) in terms]
        finally:
            await browser.close()


def summary(c):
    """c: a class from fetch()'s on_classes (course, term, letter, percent)."""
    if c["letter"]:
        grade = f"Grade: {c['letter']}  |  Percentage: {c['percent']}"
    else:
        grade = "Grade: none yet"
    return f"{c['course']} ({c['term']})  |  {grade}"


COLUMNS = [("category", "Category"), ("title", "Assignment"), ("due", "Due"),
           ("score", "Score"), ("percent", "%"), ("letter", "Letter"),
           ("flags", "Flags"), ("counted", "Counted")]


def pct(x):
    try:
        return f"{float(x):.1f}".rstrip("0").rstrip(".")
    except ValueError:
        return x


def table_rows(group):
    for r in group:
        p = pct(r["percent"])
        yield dict(r, score=f"{r['grade'] or '–'}/{r['max']}", percent=f"{p}%" if p else "",
                   flags=r["flags"].replace(";", ", "))


class Printer:
    """Prints classes in home-page order as their rows arrive."""

    def __init__(self):
        self.classes, self.ready, self.next = [], {}, 0
        self.status("Logging into PowerSchool…")

    def status(self, msg):
        if sys.stderr.isatty():
            sys.stderr.write(f"\r\033[K{msg}")
            sys.stderr.flush()

    def on_classes(self, classes):
        self.classes = classes
        self.status("Loading assignments…")

    def on_rows(self, i, rows):
        self.ready[i] = rows
        while self.next in self.ready:
            self.emit(self.next, self.ready.pop(self.next))
            self.next += 1

    def emit(self, i, rows):
        c = self.classes[i]
        if not rows and not c["letter"]:
            return  # a term that hasn't started: nothing to show
        self.status("")
        print(summary(c))
        if rows:
            print_table(list(table_rows(rows)), COLUMNS)
        else:
            print("  No assignments yet.")
        print()
        sys.stdout.flush()

    def done(self):
        self.status("")


def main() -> int:
    printer = Printer()
    try:
        asyncio.run(fetch(on_classes=printer.on_classes, on_rows=printer.on_rows))
    except ps.LoginError as e:
        printer.done()
        print(e, file=sys.stderr)
        return 1
    printer.done()
    return 0


if __name__ == "__main__":
    sys.exit(main())
