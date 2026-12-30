"""Log into the PowerSchool parent portal headlessly.

Credentials come only from environment variables POWERSCHOOL_USER and
POWERSCHOOL_PASS. Nothing is saved to disk: no cookies, no session state.
Every run logs in fresh.
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

BASE = "https://aapsd.powerschool.com"
LOGIN_URL = f"{BASE}/public/home.html"

# Resource types the scraper never needs; skipping them makes pages load faster.
SKIP_TYPES = {"image", "font", "stylesheet", "media"}


class LoginError(RuntimeError):
    pass


async def _skip_heavy(route):
    if route.request.resource_type in SKIP_TYPES:
        await route.abort()
    else:
        await route.continue_()


async def new_context(browser):
    context = await browser.new_context()
    await context.route("**/*", _skip_heavy)
    return context


async def login(context):
    """Log in within a fresh browser context; return a page on the guardian home."""
    user = os.environ.get("POWERSCHOOL_USER")
    password = os.environ.get("POWERSCHOOL_PASS")
    if not (user and password):
        raise LoginError("POWERSCHOOL_USER / POWERSCHOOL_PASS not set")

    page = await context.new_page()
    await page.goto(LOGIN_URL, wait_until="domcontentloaded")
    await page.fill("#fieldAccount", user)
    await page.fill("#fieldPassword", password)
    async with page.expect_navigation(wait_until="commit"):
        await page.click("#btn-enter-sign-in")
    # Done as soon as either the class grade links or a login error appear.
    found = await page.wait_for_selector(
        "a[href*='scores.html'], .feedback-alert", timeout=30_000)
    if "scores.html" not in (await found.get_attribute("href") or ""):
        msg = (await found.inner_text()).strip() or "(no error message found)"
        raise LoginError(f"PowerSchool login failed: {msg}")
    return page


async def amain() -> int:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await login(await new_context(browser))
            print("URL:  ", page.url)
            print("Title:", await page.title())
        except LoginError as e:
            print(e)
            return 1
        finally:
            await browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
