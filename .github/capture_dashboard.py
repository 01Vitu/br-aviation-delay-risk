"""Gera prévias do dashboard no job manual de publicação."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture():
    output = Path("screenshots")
    output.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
        page = browser.new_page(viewport={"width": 1600, "height": 1050}, locale="pt-BR")
        for filename, title in [
            ("resumo", "Pontualidade aérea"),
            ("panorama", "Panorama nacional"),
            ("clima", "Efeito cascata e clima"),
            ("simulador", "Simulador de risco e custo"),
            ("auditoria", "Auditoria e SHAP"),
        ]:
            page.goto("http://127.0.0.1:8501/")
            if filename != "resumo":
                sidebar = page.locator('[data-testid="stSidebar"]')
                sidebar.get_by_text(title, exact=True).first.click()
            page.get_by_role("heading", level=1, name=title, exact=True).wait_for()
            page.get_by_text("Fontes • ANAC VRA", exact=False).first.wait_for()
            page.locator(".js-plotly-plot").first.wait_for()
            page.evaluate("async () => { await document.fonts.ready; }")
            page.wait_for_timeout(1000)
            page.screenshot(path=output / f"{filename}.png", animations="disabled")
        browser.close()


if __name__ == "__main__":
    capture()
