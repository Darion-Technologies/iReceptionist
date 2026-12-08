"""Run against a disposable, same-origin test API serving a Vite production build."""

import argparse
import re
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def smoke(page, base_url, screenshots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    for width in (390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(base_url)
        heading = page.get_by_role("heading", name="Answer calls. Give your team a next step.")
        expect(heading).to_be_visible()
        page.wait_for_load_state("networkidle")
        assert page.locator("body").evaluate("(body) => body.scrollWidth") <= width
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
        if screenshots:
            page.locator("body").click(position={"x": 3, "y": 3})
            page.screenshot(path=screenshots / f"landing-{width}.png", full_page=True)
        print(f"PASS landing at {width}px, keyboard skip link and no horizontal overflow")

    page.get_by_role("link", name="Try the voice demo").click()
    expect(page.get_by_role("heading", name="Voice demo")).to_be_visible()
    button = page.get_by_role("button", name="Start voice call")
    expect(button).to_be_enabled()
    # The test API requires a workspace session and has no provider credentials.
    with page.expect_response("**/api/v1/demo/token") as attempt:
        button.click()
    assert attempt.value.status == 401
    expect(page.get_by_role("status")).to_have_text(re.compile("could not start"))
    expect(page.get_by_role("log", name="Call transcript")).to_be_empty()
    print("PASS anonymous voice token denied, with no transcript or simulated call reported")

    page.goto(f"{base_url}/book/blackbox_missing_business")
    expect(page.get_by_role("alert")).to_contain_text("booking page is unavailable")
    expect(page.get_by_role("button", name=re.compile("reserve", re.I))).to_have_count(0)
    print("PASS unknown workspace has no public booking controls")

    page.goto(f"{base_url}/book/darion_demo_realty")
    expect(page.get_by_role("heading", name=re.compile("Schedule with"))).to_be_visible()
    next_monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 + 7)
    page.get_by_label("Preferred Date").fill(next_monday.isoformat())
    slot = page.get_by_role("button", name=re.compile(r"^\d{2}:\d{2}$")).filter(visible=True)
    first_available = page.locator("button:not([disabled])").filter(has_text=re.compile(r"^\d{2}:\d{2}$")).first
    expect(slot.first).to_be_visible()
    expect(first_available).to_be_enabled()
    first_available.click()
    page.get_by_label("Your Full Name").fill("Blackbox Fixture")
    page.get_by_label("Mobile Number (WhatsApp / SMS)").fill("+919000001001")
    with page.expect_response("**/api/v1/bookings") as booked:
        page.get_by_role("button", name=re.compile(r"^Reserve \d{2}:\d{2}$")).click()
    assert booked.value.ok, f"booking returned {booked.value.status}"
    expect(page.get_by_role("heading", name="Visit confirmed", exact=True)).to_be_visible()
    expect(page.get_by_text("Calendar invite and notifications dispatched", exact=False)).to_have_count(0)

    page.get_by_role("link", name="Manage visit").click()
    expect(page.get_by_text("Blackbox Fixture", exact=True)).to_be_visible()
    page.route("**/api/v1/clients/*/slots?*", lambda route: route.fulfill(status=503, json={"detail": "Test outage"}))
    page.get_by_role("button", name="Reschedule Time").click()
    expect(page.get_by_role("status")).to_contain_text("Availability could not be loaded")
    expect(page.get_by_role("button", name="Confirm reschedule")).to_be_disabled()
    expect(page.get_by_role("button", name=re.compile(r"^\d{2}:\d{2}$"))).to_have_count(0)
    print("PASS synthetic local booking, secure manage link and injected reschedule outage")

    for path in ("/account", "/client", "/admin", "/onboarding", "/verify-mobile"):
        page.goto(f"{base_url}{path}")
        page.wait_for_url("**/login**")
        expect(page.get_by_role("heading", name=re.compile("sign in", re.I))).to_be_visible()
        print(f"PASS anonymous access redirects from {path}")
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path="/usr/bin/chromium")
        context = browser.new_context()
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(args.base_url + "/") else route.abort())
        smoke(context.new_page(), args.base_url, args.screenshots)
        browser.close()
