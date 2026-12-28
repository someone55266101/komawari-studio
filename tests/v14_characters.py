"""Exercise the character library in the offline distribution."""
import base64
import io
import json
import shutil
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright


def png(color):
    data = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(data, "PNG")
    return {"name": "sample.png", "mimeType": "image/png", "buffer": data.getvalue()}


def check(p):
    errors = []
    p.on("pageerror", lambda e: errors.append(e))
    p.on("dialog", lambda d: d.accept())
    p.set_default_timeout(4500)
    with ZipFile("komawari-studio-v1.4-release.zip") as archive:
        p.set_content(archive.read("komawari-studio.html").decode())
    ev = p.evaluate
    modal = p.locator("#libraryDialog")

    def click(name):
        modal.get_by_role("button", name=name, exact=True).first.click()

    def add():
        p.click("#chooseCharacters")
        modal.locator("input[type=checkbox]").first.check()
        modal.locator(".librarySubmit").click()

    def save():
        with p.expect_download() as event:
            p.click("#save")
        return json.loads(event.value.path().read_bytes())

    def load(data):
        p.set_input_files("#file", {"name": "work.json", "mimeType": "application/json",
                                    "buffer": json.dumps(data).encode()})
        p.wait_for_function("()=>/開けませんでした|プロジェクトを開きました/.test($('hint').textContent)")

    p.click("#refsTab")
    p.locator("#refsView summary").filter(has_text="参考画像").first.click()
    p.click("#manageCharacters")
    click("＋ 新規登録")
    modal.get_by_label("キャラクター名（必須）").fill("美咲")
    modal.locator("textarea").fill("制服")
    modal.locator("input[type=file]").set_input_files(png("red"))
    click("登録する")
    modal.locator(".masterRow").wait_for()
    click("閉じる")
    add()
    p.click("#addPage")
    add()
    p.locator("#refRows textarea").fill("雨合羽")
    p.click("#manageCharacters")
    assert modal.get_by_role("button", name="削除").is_disabled()
    click("編集")
    modal.locator("textarea").fill("夏服")
    modal.locator("input[type=file]").set_input_files(png("blue"))
    click("変更を反映")
    modal.locator(".masterRow").wait_for()
    click("閉じる")
    assert "美咲　雨合羽" in p.input_value("#promptOut")
    p.click("#prevPage")
    assert "美咲　夏服" in p.input_value("#promptOut")
    p.click("#nextPage")
    data = save()
    assert data["version"] == 6 and len(data["refAssets"]) == 1
    assert data["refAssets"][0]["data"].endswith(base64.b64encode(png("blue")["buffer"]).decode())
    assert "detailOverride" not in data["pages"][0]["refs"][0]
    assert data["pages"][1]["refs"][0]["detailOverride"] == "雨合羽"
    assert "base64" not in json.dumps(data["pages"])
    load(data)
    p.click("#refsTab")
    assert p.locator("#refRows textarea").input_value() == "雨合羽"
    p.locator("#refRows textarea").fill("")
    empty = save()
    assert empty["pages"][1]["refs"][0]["detailOverride"] == ""
    load(empty)
    p.click("#refsTab")
    assert p.locator("#refRows textarea").input_value() == ""
    p.locator("#refRows").get_by_text("マスターに戻す").click()
    assert p.locator("#refRows textarea").input_value() == "夏服"
    p.locator("#refRows").get_by_text("外す", exact=True).click()
    assert "美咲" not in p.input_value("#promptOut")
    p.click("#prevPage")
    assert "美咲　夏服" in p.input_value("#promptOut")
    data["pages"][0]["refs"][0]["characterId"] = "missing"
    load(data)
    assert "開けません" in p.inner_text("#hint") and ev("characters.length===1")
    print("PASS: selection, shared edits, overrides, round trip, invalid ID")

    # Simulate the v1.3 format. Equal bytes with distinct names must share one asset.
    encoded = "data:image/png;base64," + base64.b64encode(png("red")["buffer"]).decode()
    old = {"version": 5, "currentPage": 0, "images": [], "pages": [
        {"version": 4, "panels": [], "bubbles": [], "refs": [
            {"name": str(i)+".png", "role": "制服" if i == 0 else "私服", "data": encoded}
        ]} for i in range(2)]}
    load(old)
    assert ev("!characters.length && doc.refs[0].role==='制服'")
    migrated = save()
    assert len(migrated["refAssets"]) == 1
    assert migrated["pages"][1]["refs"][0]["name"] == "1.png"
    p.click("#refsTab")
    p.locator("#refRows").get_by_text("マスターに登録").click()
    modal.locator("input[type=checkbox]").last.check()
    modal.get_by_label("キャラクター名（必須）").fill("蓮")
    click("登録する")
    p.click("#nextPage")
    assert "蓮　私服" in p.input_value("#promptOut")
    p.click("#editTab")
    p.click("#undo")
    assert ev("doc.refs[0].role==='私服'")
    p.click("#redo")
    assert ev("doc.refs[0].detailOverride==='私服'")
    mixed = save()
    mixed["characters"].append(dict(mixed["characters"][0], id="unused", name="葵"))
    refs = mixed["pages"][1]["refs"]
    refs.extend([{"kind": "local", "assetId": mixed["refAssets"][0]["id"],
                  "name": "room.png", "role": "室内"}] * 11)
    load(mixed)
    p.click("#refsTab")
    assert ev("doc.refs.length===12 && characters.length===2")
    p.click("#chooseCharacters")
    boxes = modal.locator("input[type=checkbox]")
    assert boxes.first.is_disabled()
    boxes.last.check()
    assert modal.locator(".librarySubmit").is_disabled()
    click("閉じる")
    p.locator("#refRows").get_by_text("↓ 下へ").first.click()
    output = p.input_value("#promptOut")
    assert output.index("室内") < output.index("蓮　私服") and "葵" not in output
    assert len(save()["refAssets"]) == 1
    refs.append(refs[-1])
    load(mixed)
    assert "開けません" in p.inner_text("#hint") and ev("doc.refs.length===12")
    print("PASS: unused masters, mixed order, duplicate and 12-image limits")
    assert not errors, errors
    print("PASS: legacy conversion, filename preservation, per-page undo and redo")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
        check(browser.new_page(viewport={"width": 1366, "height": 768}))
        browser.close()
