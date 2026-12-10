"""Capture the two running demos with Edge. Use a 5% fault rate on the demo gateway."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def capture(url):
    folder = Path(__file__).parent / "screenshots"
    folder.mkdir(exist_ok=True)
    with sync_playwright() as runner:
        browser = runner.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1250, "height": 920})
        page.goto(url)
        app = page.frame_locator("iframe")
        for suffix in ("007", "005", "021"):
            case_id = f"L3A_MOCK_{suffix}"
            page.locator("#cases").select_option(case_id)
            expect(app.locator("#cid")).to_have_text(case_id)
        app.locator("#flag").click()
        expect(app.locator("#status")).to_contain_text("Đã đánh dấu")
        page.screenshot(path=folder / "case-review.png", full_page=True)
        page.goto(url + "/live")
        for _ in range(50):
            page.get_by_role("button", name="Điều tra").click()
            expect(page.locator("#start button")).to_be_enabled(timeout=90000)
            if page.locator("#status").inner_text() == "Hoàn tất" and any(
                " · 0 retry" not in line for line in page.locator("#calls .row").all_text_contents()
            ):
                break
        else:
            raise RuntimeError("No completed investigation with a retry observed")
        page.locator("#question").fill("Ai chịu trách nhiệm?")
        page.get_by_role("button", name="Gửi câu hỏi").click()
        expect(page.locator("#chat")).to_contain_text("Bên chịu trách nhiệm")
        expect(page.locator("#status")).to_have_text("Hoàn tất")
        page.screenshot(path=folder / "ag-ui.png", full_page=True)
        print(page.locator("#calls").inner_text())
        print(page.locator("#chat").inner_text())
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:18866")
    capture(parser.parse_args().url.rstrip("/"))
