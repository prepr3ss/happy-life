#!/usr/bin/env python3
"""Browser smoke test for dashboard.html using Playwright and the installed Chrome."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIP: playwright is not installed.")
    raise SystemExit(0)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA_PATH = ROOT / "data" / "dashboard_data.json"
DASHBOARD_PATH = ROOT / "dashboard.html"
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_chrome() -> str:
    found = shutil.which("chrome") or shutil.which("msedge")
    if found:
        return found
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise RuntimeError("Chrome or Edge was not found.")


def expected_counts(data: dict, warm_min: int, hot_min: int) -> dict[str, int]:
    import build_dashboard

    config = dict(data["config"])
    config["warm_min"] = warm_min
    config["hot_min"] = hot_min
    counts = {"Hot": 0, "Warm": 0, "Cold": 0}
    for row in data["rows"]:
        status, _ = build_dashboard.score_row(row, config)
        counts[status] += 1
    return counts


def normalized_name(value: str) -> str:
    import re

    return re.sub(r"[^a-z0-9 ]", "", value.lower()).strip()


def expected_unique_count(data: dict) -> int:
    keys = set()
    without_phone = 0
    for row in data["rows"]:
        if not row.get("phone"):
            without_phone += 1
            continue
        keys.add((row["phone"], normalized_name(row.get("name", ""))))
    return len(keys) + without_phone


def kpi_values(page) -> list[str]:
    return page.locator(".kpi-value").all_text_contents()


def kpi_counts(page) -> dict[str, int]:
    values = kpi_values(page)
    return {
        "total": int(values[0].replace(".", "")),
        "Hot": int(values[1].replace(".", "")),
        "Warm": int(values[2].replace(".", "")),
        "Cold": int(values[3].replace(".", "")),
    }


def main() -> int:
    if not DASHBOARD_PATH.exists():
        print("FAIL: dashboard.html is missing. Run python build_dashboard.py.")
        return 1
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    expected = expected_counts(data, int(data["config"]["warm_min"]), int(data["config"]["hot_min"]))
    errors: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=find_chrome(),
            args=["--allow-file-access-from-files"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(f"pageerror: {error}"))
        page.on(
            "console",
            lambda message: errors.append(f"console {message.type}: {message.text}")
            if message.type == "error"
            else None,
        )
        page.goto(DASHBOARD_PATH.as_uri())
        page.wait_for_selector("#kpiGrid .kpi")
        page.wait_for_function("() => document.querySelectorAll('canvas').length === 6")
        page.wait_for_timeout(300)

        counts = kpi_counts(page)
        assert counts["total"] == len(data["rows"]), counts
        assert counts["Hot"] == expected["Hot"], (counts, expected)
        assert counts["Warm"] == expected["Warm"], (counts, expected)
        assert counts["Cold"] == expected["Cold"], (counts, expected)
        print("PASS default KPIs:", counts)

        assert page.evaluate("() => typeof Chart !== 'undefined'"), "Chart.js missing"
        canvas_sizes = page.evaluate(
            "() => [...document.querySelectorAll('canvas')].map(c => [c.width, c.height])"
        )
        assert all(width > 0 and height > 0 for width, height in canvas_sizes), canvas_sizes
        print("PASS charts initialized:", canvas_sizes)

        def budget_column() -> list[int]:
            values = page.eval_on_selector_all(
                "tbody tr[data-id]",
                "els => els.map(tr => tr.cells[5] ? tr.cells[5].innerText.trim() : '')",
            )
            return [int(re.sub(r"[^0-9]", "", value) or 0) for value in values]

        def name_column() -> list[str]:
            return page.eval_on_selector_all(
                "tbody tr[data-id]",
                "els => els.map(tr => tr.cells[1] ? tr.cells[1].innerText.trim() : '')",
            )

        default_name = name_column()[0]
        page.locator('th[data-sort="budget"]').click()
        page.wait_for_timeout(150)
        budgets = budget_column()
        assert budgets[0] > 0, budgets
        assert budgets[0] <= budgets[1], budgets
        assert page.get_attribute('th[data-sort="budget"]', "aria-sort") == "ascending"
        page.locator('th[data-sort="budget"]').click()
        page.wait_for_timeout(150)
        budgets = budget_column()
        assert budgets[0] >= budgets[1], budgets
        assert page.get_attribute('th[data-sort="budget"]', "aria-sort") == "descending"
        page.locator('th[data-sort="name"]').click()
        page.wait_for_timeout(150)
        names = name_column()
        assert names[0] and names[0] != default_name, (names[0], default_name)
        page.locator('th[data-sort="name"]').click()
        page.wait_for_timeout(150)
        names = name_column()
        assert names[0] and names[0] != "—", names
        page.locator('th[data-sort="status"]').click()
        page.wait_for_timeout(150)
        print("PASS header sorting and row reorder")

        page.locator('[data-status="Hot"]').click()
        page.wait_for_timeout(150)
        table_count = int(page.locator("#tableCount").inner_text().replace(".", ""))
        assert table_count == counts["Hot"], (table_count, counts["Hot"])
        print("PASS status filter count:", table_count)

        page.locator('[data-status="All"]').click()
        page.fill("#hotMin", "1500000")
        page.dispatch_event("#hotMin", "change")
        page.wait_for_timeout(250)
        changed = kpi_counts(page)
        new_expected = expected_counts(data, 500_000, 1_500_000)
        assert changed["Hot"] == new_expected["Hot"], (changed, new_expected)
        assert changed["Hot"] < counts["Hot"], (changed, counts)
        print("PASS hot threshold recalculation:", changed)

        page.fill("#warmMin", "300000")
        page.dispatch_event("#warmMin", "change")
        page.wait_for_timeout(250)
        lower_warm = kpi_counts(page)
        new_expected = expected_counts(data, 300_000, 1_500_000)
        assert lower_warm["Warm"] == new_expected["Warm"], (lower_warm, new_expected)
        assert lower_warm["Cold"] < changed["Cold"], (lower_warm, changed)
        print("PASS warm threshold recalculation:", lower_warm)

        page.locator("#resetConfig").click()
        page.wait_for_timeout(250)
        reset_counts = kpi_counts(page)
        assert reset_counts == counts, (reset_counts, counts)
        print("PASS reset to recommended:", reset_counts)

        page.locator("tbody tr[data-id]").first.click()
        page.wait_for_selector("#detailDrawer.open")
        drawer_name = page.locator("#drawerName").inner_text()
        assert drawer_name.strip(), "Drawer name is empty"
        page.locator("#drawerClose").click()
        page.wait_for_timeout(150)
        print("PASS drawer open/close:", drawer_name)

        page.locator("#dedupePhone").check()
        page.wait_for_timeout(250)
        unique_count = kpi_counts(page)["total"]
        expected_unique = expected_unique_count(data)
        assert unique_count == expected_unique, (unique_count, expected_unique)
        print("PASS unique prospects dedupe:", unique_count)
        page.locator("#dedupePhone").uncheck()
        page.wait_for_timeout(250)

        followup_key = page.get_attribute("tbody tr[data-key]", "data-key")
        page.locator(f'tr[data-key="{followup_key}"] select[data-followup-key]').select_option("followed_up")
        page.wait_for_timeout(250)
        assert "followed-up" in (page.get_attribute(f'tr[data-key="{followup_key}"]', "class") or "")
        assert page.locator(".kpi-value").all_text_contents()[4] == "1"
        page.locator(f'tr[data-key="{followup_key}"] td:nth-child(2)').click(button="right")
        page.wait_for_timeout(150)
        assert page.locator("#rowMenu").is_visible()
        page.locator('#rowMenu [data-action="contacted"]').click()
        page.wait_for_timeout(250)
        assert page.locator(f'tr[data-key="{followup_key}"] select[data-followup-key]').input_value() == "contacted"
        page.locator(f'tr[data-key="{followup_key}"] select[data-followup-key]').select_option("new")
        page.wait_for_timeout(250)
        assert "followed-up" not in (page.get_attribute(f'tr[data-key="{followup_key}"]', "class") or "")
        print("PASS follow-up quick action, right-click menu, and row state")

        mobile_context = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
        )
        mobile_page = mobile_context.new_page()
        mobile_page.goto(DASHBOARD_PATH.as_uri())
        mobile_page.wait_for_selector("tbody tr[data-key]")
        mobile_page.wait_for_timeout(300)
        mobile_page.locator("tbody tr[data-key] [data-row-menu]").first.click()
        mobile_page.wait_for_timeout(200)
        assert mobile_page.locator("#rowMenu").is_visible()
        mobile_page.locator('#rowMenu [data-action="new"]').click()
        mobile_context.close()
        print("PASS mobile Actions menu")

        browser.close()

    if errors:
        print("FAIL console/page errors:")
        for error in errors:
            print("  ", error)
        return 1

    print("PASS browser QA: no console or page errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())