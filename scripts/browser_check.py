"""Reproducible desktop/mobile browser checks against an isolated demo server."""
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app
from app.settings import Settings


def main():
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Settings(database=tmp + "/browser.sqlite3", rate_limit=1000))
        sock = socket.socket(); sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("Browser server startup timed out")
            time.sleep(.02)
        checks, errors, accessibility, responses = [], [], [], []
        try:
            with sync_playwright() as playwright:
                options = {"headless": True}
                if os.getenv("BROWSER_EXECUTABLE"):
                    options["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
                browser = playwright.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 1440, "height": 1100}, reduced_motion="reduce")
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("response", lambda r: responses.append({"path": r.url.split(url)[-1], "status": r.status}))
                page.goto(url)
                page.keyboard.press("Tab")
                expect(page.get_by_role("link", name="Skip to entry instruction")).to_be_focused()
                page.get_by_role("button", name="Open demo workspace").click()
                page.get_by_role("button", name="Customer", exact=True).click()
                page.get_by_role("button", name="Prepare entry").click()
                expect(page.get_by_label("Customer name *", exact=True)).to_have_value("Acme Supplies")
                page.screenshot(path="docs/evidence/ui-desktop-preview.png", full_page=True)
                checks.append("Demo connection, example selection, extraction and editable preview")
                page.get_by_label("Customer name *", exact=True).fill("Acme Reviewed")
                page.get_by_role("button", name="Save entry", exact=True).click()
                expect(page.locator("#entry-outcome")).to_contain_text("Saved successfully.")
                expect(page.get_by_role("button", name="Prepare entry")).to_be_enabled()
                expect(page.locator("#history")).to_contain_text("Acme Reviewed")
                expect(page.get_by_role("button", name="Save entry", exact=True)).to_be_hidden()
                page.screenshot(path="docs/evidence/ui-desktop-saved.png", full_page=True)
                checks.append("Edited fields reach saved record, history and receipt; no repeat-save control")
                page.get_by_label("What would you like to enter?").fill("Create a customer; name: Ada")
                page.get_by_role("button", name="Prepare entry").click()
                expect(page.get_by_label("Email *", exact=True)).to_have_attribute("aria-invalid", "true")
                expect(page.get_by_label("Email *", exact=True)).to_be_focused()
                page.get_by_label("Email *", exact=True).fill("ada@example.com")
                page.get_by_role("button", name="Save entry", exact=True).click()
                expect(page.locator("#entry-outcome")).to_contain_text("Saved successfully.")
                checks.append("Missing field announced, focus moved, correction saved")
                page.reload()
                expect(page.locator("#connect")).to_be_visible()
                assert page.evaluate("localStorage.length + sessionStorage.length") == 0
                page.get_by_role("button", name="Open demo workspace").click()
                expect(page.locator("#history")).to_contain_text("Acme Reviewed")
                checks.append("Token not stored in browser; records survive reload and reconnection")
                page.set_viewport_size({"width": 390, "height": 844})
                page.get_by_role("button", name="Expense", exact=True).click()
                page.get_by_role("button", name="Prepare entry").click()
                expect(page.get_by_label("Description *", exact=True)).to_have_value("Office supplies")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path="docs/evidence/ui-mobile-preview.png", full_page=True)
                page.get_by_role("button", name="Save entry", exact=True).click()
                expect(page.locator("#entry-outcome")).to_contain_text("Saved successfully.")
                expect(page.get_by_role("button", name="Prepare entry")).to_be_enabled()
                page.screenshot(path="docs/evidence/ui-mobile-saved.png", full_page=True)
                checks.append("390px viewport has no horizontal overflow; expense prepared and saved")
                if os.getenv("AXE_PATH"):
                    page.evaluate(Path(os.environ["AXE_PATH"]).read_text())
                    result = page.evaluate("async () => await axe.run(document, {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                    accessibility = [{"id": v["id"], "impact": v["impact"], "nodes": [n["target"] for n in v["nodes"]]} for v in result["violations"]]
                    assert not accessibility, accessibility
                    checks.append("axe-core WCAG 2.0/2.1 A/AA automated scan: zero violations in mobile saved state")
                page.get_by_label("What would you like to enter?").fill('Create a customer; name: <img src=x onerror="window.injected=true">; email: safe@example.com')
                page.get_by_role("button", name="Prepare entry").click()
                expect(page.get_by_label("Customer name *", exact=True)).to_have_value('<img src=x onerror="window.injected=true">')
                assert page.evaluate("window.injected") is None
                page.get_by_role("button", name="Discard draft").click()
                expect(page.locator("#entry-outcome")).to_contain_text("Draft discarded.")
                checks.append("Untrusted HTML rendered as text; draft cancelled without save")
                assert not errors, errors
                checks.append("No browser JavaScript errors")
                browser.close()
        finally:
            server.should_exit = True; thread.join(timeout=10)
            Path("docs/evidence/browser-check.json").write_text(json.dumps({"checks_passed": checks, "javascript_errors": errors, "accessibility_violations": accessibility, "axe_executed": bool(os.getenv("AXE_PATH")), "responses": responses}, indent=2))
        print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
