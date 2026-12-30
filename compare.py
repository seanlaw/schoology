"""Match Schoology assignments against PowerSchool assignments, per course,
and print the differences.

Logs into both sites fresh (credentials from environment variables, nothing
saved). Pass --all to also list the assignments that match.
"""
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from difflib import SequenceMatcher

from table import print_table

COLUMNS = [("status", "Status"), ("schoology_title", "Schoology"),
           ("powerschool_title", "PowerSchool"), ("due", "Due"),
           ("schoology_score", "Sch score"), ("powerschool_score", "PS score"),
           ("schoology_flag", "Sch flag"), ("powerschool_flags", "PS flags")]

FLAG_MAP = {"missing": "missing", "exempt": "exempt", "collected": "collected",
            "incomplete": "incomplete", "excused": "exempt"}


def norm_title(t):
    t = t.lower().replace("–", "-").replace("—", "-")
    t = re.sub(r"\(.*?\)", " ", t)          # drop "(paper given in class)" etc.
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def norm_course(c):
    return c.split(":")[0].strip().lower()


def sch_due(s):
    m = re.match(r"(\d+)/(\d+)/(\d+)", s or "")
    if not m:
        return ""
    return datetime.strptime(m.group(0), "%m/%d/%y").strftime("%Y-%m-%d")


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def score_str(g, m):
    return f"{g}/{m}" if g != "" else (f"–/{m}" if m else "")


def pair(sch, ps):
    """Greedy best-first matching on title similarity, boosted by equal due date."""
    cands = []
    for i, s in enumerate(sch):
        for j, p in enumerate(ps):
            r = SequenceMatcher(None, s["_t"], p["_t"]).ratio()
            same_day = s["_due"] and s["_due"] == p["due"]
            if r >= 0.6 or (same_day and r >= 0.35):
                cands.append((r + (0.25 if same_day else 0), r, i, j))
    cands.sort(reverse=True)
    used_s, used_p, pairs = set(), set(), []
    for _, r, i, j in cands:
        if i not in used_s and j not in used_p:
            used_s.add(i); used_p.add(j); pairs.append((i, j, r))
    return pairs, used_s, used_p


def classify(s, p):
    sflags = {FLAG_MAP[s["exception"].lower()]} if s["exception"].lower() in FLAG_MAP else set()
    pflags = set(p["flags"].split(";")) - {"", "late", "absent"}
    if sflags != pflags:
        return "flag differs"
    sg, pg_ = num(s["grade"]), num(p["grade"])
    sm, pm = num(s["max"]), num(p["max"])
    if sg is None and pg_ is None:
        return "match"
    if sg is None or pg_ is None:
        return "score differs"
    if abs(sg - pg_) < 0.01 and (sm is None or pm is None or abs(sm - pm) < 0.01):
        return "match"
    if sm and pm and abs(sg / sm - pg_ / pm) < 0.001:
        return "match (rescaled)"
    return "score differs"


def compare(sch_rows, ps_rows):
    sch_by, ps_by = defaultdict(list), defaultdict(list)
    for r in sch_rows:
        if r["type"] == "item":
            r["_t"], r["_due"] = norm_title(r["title"]), sch_due(r["due"])
            sch_by[norm_course(r["course"])].append(r)
    for r in ps_rows:
        r["_t"] = norm_title(r["title"])
        ps_by[norm_course(r["course"])].append(r)

    out = []
    for course in sorted(set(sch_by) | set(ps_by)):
        sch, ps = sch_by[course], ps_by[course]
        name = (ps or sch)[0]["course"].split(":")[0]
        pairs, used_s, used_p = pair(sch, ps)
        for i, j, r in pairs:
            s, p = sch[i], ps[j]
            out.append({"course": name, "status": classify(s, p),
                        "schoology_title": s["title"], "powerschool_title": p["title"],
                        "schoology_due": s["_due"], "powerschool_due": p["due"],
                        "schoology_score": score_str(s["grade"], s["max"]),
                        "powerschool_score": score_str(p["grade"], p["max"]),
                        "schoology_flag": s["exception"], "powerschool_flags": p["flags"],
                        "similarity": f"{r:.2f}"})
        for i, s in enumerate(sch):
            if i not in used_s:
                out.append({"course": name, "status": "only in Schoology",
                            "schoology_title": s["title"], "schoology_due": s["_due"],
                            "schoology_score": score_str(s["grade"], s["max"]),
                            "schoology_flag": s["exception"]})
        for j, p in enumerate(ps):
            if j not in used_p:
                out.append({"course": name, "status": "only in PowerSchool",
                            "powerschool_title": p["title"], "powerschool_due": p["due"],
                            "powerschool_score": score_str(p["grade"], p["max"]),
                            "powerschool_flags": p["flags"]})
    return out


def load():
    from playwright.sync_api import sync_playwright
    import grades
    import powerschool_grades
    import asyncio
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        sch = grades.scrape(browser.new_context())
        browser.close()
    ps = asyncio.run(powerschool_grades.fetch())
    return sch, ps


def main() -> int:
    show_all = "--all" in sys.argv
    rows = compare(*load())
    for r in rows:
        r["due"] = r.get("schoology_due") or r.get("powerschool_due") or ""
    by_course = defaultdict(list)
    for r in rows:
        by_course[r["course"]].append(r)
    for course, group in by_course.items():
        counts = Counter(r["status"] for r in group)
        summary = ", ".join(f"{n} {st}" for st, n in sorted(counts.items()))
        print(f"\n== {course}  |  {summary}")
        shown = group if show_all else [r for r in group if not r["status"].startswith("match")]
        if shown:
            print_table(shown, COLUMNS)
        else:
            print("  Everything matches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
