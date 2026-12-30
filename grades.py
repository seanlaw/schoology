"""Print every grade from the Schoology parent grades page.

Logs in fresh each run via login.py (credentials from SCHOOLOGY_USER /
SCHOOLOGY_PASS environment variables). No cookies or session state are saved.
"""
import sys
from itertools import groupby

from playwright.sync_api import sync_playwright

import login
from table import print_table

EXTRACT_JS = r"""
() => {
  const txt = el => el ? el.textContent.replace(/\s+/g, ' ').trim() : '';
  const visible = el => {
    if (!el) return '';
    const c = el.cloneNode(true);
    c.querySelectorAll('.visually-hidden').forEach(e => e.remove());
    return txt(c);
  };
  const out = [];
  for (const course of document.querySelectorAll('.gradebook-course')) {
    const courseName = visible(course.querySelector('.gradebook-course-title'));
    const courseGrade = txt(course.querySelector('.course-grade-value'));
    let period = '', category = '';
    for (const row of course.querySelectorAll('tr.report-row')) {
      const cls = row.className;
      const type = cls.includes('course-row') ? 'course'
                 : cls.includes('period-row') ? 'period'
                 : cls.includes('category-row') ? 'category' : 'item';
      const titleEl = row.querySelector('.title-column .title');
      const title = visible(titleEl);
      if (type === 'period') { period = title; category = ''; }
      if (type === 'category') category = title;
      const g = row.querySelector('.grade-column');
      const awardedEl = g.querySelector('.awarded-grade');
      const numEl = awardedEl && awardedEl.querySelector('.rounded-grade');
      const awarded = numEl ? txt(numEl) : txt(awardedEl);
      const letter = numEl && awardedEl.querySelector('.numeric-grade-value')
        ? txt(awardedEl).replace(txt(numEl), '').trim() : '';
      const exception = txt(g.querySelector('.exception-text'));
      const max = txt(g.querySelector('.max-grade')).replace(/^\/\s*/, '');
      const noGrade = g.querySelector('.no-grade');
      const status = [...g.querySelectorAll('.visually-hidden')].map(txt).join('; ');
      const comment = visible(row.querySelector('.comment-column'));
      out.push({
        course: courseName, type, period, category, title,
        weight: txt(row.querySelector('.percentage-contrib')).replace(/[()]/g, ''),
        due: txt(row.querySelector('.due-date')).replace(/^Due\s*/, ''),
        grade: type === 'course' ? courseGrade : (awarded || (noGrade ? '' : txt(g))),
        letter, max, exception, status, comment,
      });
    }
  }
  return out;
}
"""


def scrape(context):
    """Log in fresh in this context and return every grade row."""
    page = login.login(context)
    return page.evaluate(EXTRACT_JS)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            rows = scrape(browser.new_context())
        except login.LoginError as e:
            print(e)
            return 1
        browser.close()
    show(rows)
    return 0


def show(rows):
    for course, group in groupby(rows, key=lambda r: r["course"]):
        group = list(group)
        grade = next((r["grade"] for r in group if r["type"] == "course"), "")
        print(f"\n== {course}  |  Course grade: {grade or 'hidden'}")
        items = [dict(r, score=f"{r['letter']} {r['grade']}/{r['max']}".strip()
                      if r["grade"] else "") for r in group if r["type"] == "item"]
        print_table(items, [("category", "Category"), ("title", "Assignment"),
                            ("due", "Due"), ("score", "Score"),
                            ("exception", "Flag"), ("comment", "Comment")])


if __name__ == "__main__":
    sys.exit(main())
