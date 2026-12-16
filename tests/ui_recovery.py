"""Run from ui_browser.py with WebKit and the test API. No provider or printer."""

from playwright.sync_api import expect


def check_recovery(browser, url, respond):
    context = browser.new_context(viewport={"width": 390, "height": 844})
    errors, posts = [], []
    identity = {"role": "maker", "oidc": True, "sketch_key": "ab" * 32}
    expired = False

    def session(route):
        if expired:
            route.fulfill(status=401, json={"error": "Session expired"})
        else:
            route.fulfill(json=identity)

    context.route("**/api/**", respond)
    context.route("**/api/session", session)
    context.route("**/api/assistant", lambda route: route.fulfill(json={"configured": False}))
    context.route("**/auth/logout", lambda route: route.fulfill(json={"ok": True}))
    context.route("**/api/manual/preview", lambda route: route.fulfill(json={"error": "No solid"}))
    context.route("**/api/projects/*/runs", lambda route: route.fulfill(
        status=202, json={"id": "failed", "state": "failed", "message": "Invalid geometry"}))
    context.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)

    def tab():
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        expect(page.locator("#openManual")).to_be_visible()
        return page

    def restore(page):
        page.locator("#recoveryOpen").click()
        page.locator("#recoveryList .restore").first.click()
        expect(page.locator("#cadResumePreview")).to_be_visible()

    try:
        first = tab()
        first.locator("#openManual").click()
        first.locator("#cadName").fill("Private sketch")
        first.locator("#cadList button").nth(1).click()
        first.locator("#cadCopy").click()
        first.get_by_label("Diameter", exact=True).fill("notReady")
        expect(first.locator("#cadDraftTime")).to_contain_text("Draft saved")
        storage = first.evaluate("JSON.stringify(localStorage)")
        assert "Private sketch" not in storage and "notReady" not in storage and identity["sketch_key"] not in storage
        first.reload()
        before = len(posts)
        restore(first)
        expect(first.locator("#cadName")).to_have_value("Private sketch")
        expect(first.locator("#cadList button")).to_have_count(4)
        first.locator("#cadList button").last.click()
        expect(first.get_by_label("Diameter", exact=True)).to_have_value("notReady")
        first.wait_for_timeout(400)  # Longer than the automatic preview delay.
        assert len(posts) == before
        with first.expect_request("**/api/manual/preview"):
            first.locator("#cadResumePreview").click()
        before = len(posts)

        expired = True
        first.locator("#cadSave").click()
        expect(first.locator("#cadLogin")).to_be_visible()
        assert len(posts) == before
        expired = False
        identity["sketch_key"] = "cd" * 32
        first.locator("#cadSave").click()
        expect(first.locator("#cadMessage")).to_contain_text("account changed")
        assert len(posts) == before
        other = tab()
        expect(other.locator("#recoveryOpen")).to_be_hidden()
        other.close()
        identity["sketch_key"] = "ab" * 32
        first.locator("#cadSave").click()
        expect(first.locator("#cadMessage")).to_contain_text("Invalid geometry")
        first.reload()
        restore(first)

        second = tab()
        restore(second)
        first.locator("#cadName").fill("First tab")
        expect(first.locator("#cadDraftTime")).to_contain_text("Draft saved")
        second.locator("#cadName").fill("Second tab")
        expect(second.locator("#cadDraftTime")).to_contain_text("Separate draft saved")
        first.locator("#cadClose").click()
        expect(first.locator("#recoveryOpen")).to_contain_text("2")
        first.locator("#recoveryOpen").click()
        expect(first.locator("#recoveryList")).to_contain_text("First tab")
        expect(first.locator("#recoveryList")).to_contain_text("Second tab")
        first.on("dialog", lambda dialog: dialog.accept())
        second.locator("#cadVariant").fill("new change")
        expect(second.locator("#cadDraftTime")).to_contain_text("Separate draft saved")
        first.locator("#recoveryList article").filter(has_text="Second tab").get_by_text("Discard").click()
        expect(first.locator("#recoveryStatus")).to_contain_text("changed in another tab")
        expect(first.locator("#recoveryOpen")).to_contain_text("2")
        first.locator("#recoveryList article").filter(has_text="First tab").get_by_text("Discard").click()
        expect(first.locator("#recoveryOpen")).to_contain_text("1")
        first.locator("#recoveryClose").click()
        second.close()

        first.locator("#openManual").click()
        first.evaluate("""() => {
          Storage.prototype.setItem = () => {throw new DOMException('Full', 'QuotaExceededError')};
        }""")
        first.locator("#cadName").fill("Over quota")
        expect(first.locator("#cadDraftTime")).to_contain_text("Draft not saved")
        first.reload()
        expect(first.locator("#recoveryOpen")).to_contain_text("1")
        first.locator("#signOut").click()
        expect(first.get_by_text("Signed out of Enmesh Studio")).to_be_visible()
        again = tab()
        expect(again.locator("#recoveryOpen")).to_be_hidden()

        # A draft can predate the current head. Require a second decision, then
        # pin the explicit save to the latest head and the original parent.
        feature = dict(shape="rectangle", operation="add", plane="XY", enabled=True,
                       x=0, y=0, offset=0, width=30, height=20, depth=4)
        sketch = dict(version=1, name="Bracket", variables={}, features=[feature])
        revision = dict(id="first", manual=sketch, measurements={"width_mm": 30})
        project = dict(id="saved", name="Bracket", messages=[], revisions=[revision])
        again.route("**/api/projects/saved", lambda route: route.fulfill(json=project))
        again.route("**/api/projects/saved/runs/latest", lambda route: route.fulfill(
            body="null", content_type="application/json"))
        again.goto(url+"?design=saved")
        again.get_by_role("button", name="Edit sketch", exact=True).click()
        again.get_by_label("Width", exact=True).fill("42")
        expect(again.locator("#cadDraftTime")).to_contain_text("Draft saved")
        again.locator("#cadClose").click()
        again.locator("#manualTab").click()
        project["revisions"].append(dict(revision, id="second", manual=dict(sketch, features=[dict(feature, width=35)])))
        again.reload()
        again.locator("#recoveryOpen").click()
        again.locator("#recoveryList .restore").click()
        expect(again.locator(".caution")).to_contain_text("Revision 2 is newer")
        expect(again.locator(".comparison")).to_contain_text("35")
        expect(again.locator(".comparison")).to_contain_text("42")
        expect(again.locator("#cad")).to_be_hidden()
        again.get_by_text("Restore older draft").click()
        expect(again.get_by_label("Width", exact=True)).to_have_value("42")
        with again.expect_request("**/api/projects/saved/runs") as saving:
            again.locator("#cadSave").click()
        body = saving.value.post_data_json
        assert (body["revision_id"], body["expected_head"]) == ("first", "second")
        assert not errors, errors
    finally:
        context.close()
