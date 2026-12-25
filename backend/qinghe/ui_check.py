"""Run against a disposable instance on port 18765 (see README)."""
from playwright.sync_api import sync_playwright
from secrets import token_hex
import os

def check(page, width):
    errors=[]
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("pageerror",lambda e: print(e,flush=True))
    page.set_default_timeout(4000)
    page.goto("http://127.0.0.1:" + os.getenv("TEST_PORT","18765"))
    nav=lambda key: page.locator(f'[data-nav="{key}"]:visible').first.click()
    def shot(key):
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.wait_for_timeout(350)
        page.screenshot(path=f"{width}-{key}.png")
    page.get_by_text("在线就绪").first.wait_for(state="attached")
    shot("home")
    page.locator("[data-service-prompt]").nth(1).click()
    page.locator(".ref-chip").first.wait_for(state="attached")
    shot("chat")
    page.locator(".ref-chip").first.click()
    assert '试算不会发起扣款' in page.inner_text("#source-modal-text")
    shot("source")
    page.click("#source-modal-goto-lib")
    page.locator(".section-card").first.wait_for(state="attached")
    page.fill("#library-search","试算")
    shot("library")
    if width == 390:
        nav("chat")
        for q, text in [("10月M2是多少？", "359.06"), ("那11月呢", "361.04")]:
            page.fill("#chat-input", q)
            page.click("#chat-submit-btn")
            page.locator("#chat-messages .msg-bubble").filter(has_text=text).first.wait_for()
        for index in range(4):
            nav("home")
            with page.expect_response("**/api/ask") as event:
                page.locator("[data-service-prompt]").nth(index).click()
            assert '"refs": [{' in event.value.text()
    nav("profile")
    page.click("#auth-tab-register")
    username="qa"+token_hex(5)
    page.locator("#auth-form input").nth(0).fill(username)
    page.locator("#auth-form input").nth(1).fill(token_hex(9))
    page.click("#auth-submit-btn")
    page.wait_for_selector("#btn-logout")
    nav("chat")
    page.wait_for_timeout(350)
    assert page.locator("#chat-messages .ref-chip").count()==0
    page.fill("#chat-input","结清证明")
    page.click("#chat-submit-btn")
    page.wait_for_selector("#chat-messages .ref-chip")
    nav("profile")
    page.wait_for_selector(".history-card")
    page.click("#btn-clear-history")
    page.click("#confirm-modal-ok")
    page.wait_for_selector(".history-card",state="detached")
    page.click("#btn-logout")
    page.wait_for_selector("#auth-form")
    nav("chat")
    page.wait_for_timeout(350)
    assert page.locator("#chat-messages .ref-chip").count()==0
    assert not errors,errors
    print(width,"PASS",flush=True)

with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    for width in (390,1440,360,430):
        page=browser.new_page(viewport={"width":width,"height":860})
        check(page,width)
        page.close()
    browser.close()
