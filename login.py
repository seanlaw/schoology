"""Log into Schoology headlessly and open the parent grades page.

Credentials come only from environment variables:
  SCHOOLOGY_USER   email or username
  SCHOOLOGY_PASS   password
  SCHOOLOGY_SCHOOL optional school name/postal code (only if your account needs it)

Nothing is saved to disk: no cookies, no session state. Every run logs in fresh.
"""
import os
import sys

from playwright.sync_api import sync_playwright

GRADES_URL = "https://app.schoology.com/parent/grades_attendance/grades"


class LoginError(RuntimeError):
    pass


def login(context):
    """Log in within a fresh browser context; return a page on the grades URL."""
    user = os.environ.get("SCHOOLOGY_USER")
    password = os.environ.get("SCHOOLOGY_PASS")
    school = os.environ.get("SCHOOLOGY_SCHOOL")
    if not (user and password):
        raise LoginError("SCHOOLOGY_USER / SCHOOLOGY_PASS not set")

    page = context.new_page()
    page.goto(GRADES_URL, wait_until="domcontentloaded")
    if "/login" in page.url:
        page.fill("#edit-mail", user)
        page.fill("#edit-pass", password)
        if school:
            page.fill("#edit-school", school)
            page.wait_for_selector(".ac_results li", timeout=10_000)
            page.click(".ac_results li >> nth=0")
        page.click("#edit-submit")
        page.wait_for_load_state("domcontentloaded")
        if "/login" in page.url:
            err = page.locator(".messages.error, .message-text").first
            msg = err.inner_text().strip() if err.count() else "(no error message found)"
            raise LoginError(f"Schoology login failed: {msg}")
    page.goto(GRADES_URL, wait_until="networkidle")
    return page


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = login(browser.new_context())
        except LoginError as e:
            print(e)
            return 1
        print("URL:  ", page.url)
        print("Title:", page.title())
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
