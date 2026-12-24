"""Regression checks for editing, image import, JSON and PNG. Run from project root."""
import base64
import io
import json
import shutil
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright


def image_file(fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), "red").save(buf, fmt)
    return {"name": "sample." + fmt.lower(), "mimeType": "image/" + fmt.lower(),
            "buffer": buf.getvalue()}


def check(page):
    errors = []
    page.on("pageerror", lambda err: errors.append(err))
    page.set_default_timeout(4000)
    with ZipFile("komawari-studio-v1.3-release.zip") as archive:
        source = archive.read("komawari-studio.html").decode()
    ev = page.evaluate

    def reset():
        page.goto("about:blank")
        page.set_content(source)

    def save():
        with page.expect_download() as dl:
            page.click("#save")
        return json.loads(dl.value.path().read_text(encoding="utf-8"))

    def load(project):
        page.set_input_files("#file", {"name": "test.json", "mimeType": "application/json",
                                       "buffer": json.dumps(project).encode()})
        page.wait_for_function("()=>/開けませんでした|プロジェクトを開きました/.test($('hint').textContent)")

    def point(x, y):
        return ev("""([x,y])=>{
          const q=new DOMPoint(x,y).matrixTransform(paper.getScreenCTM());
          return [q.x,q.y];
        }""", [x, y])

    def section(label):
        page.locator("#inspector summary").filter(has_text=label).first.click()

    def refs():
        page.click("#refsTab")
        page.locator("#refsView summary").filter(has_text="参考画像").first.click()

    def png():
        with page.expect_download() as dl:
            page.click("#png")
        return Image.open(dl.value.path()).convert("RGB")

    # Switch while the import is suspended at its first await.
    reset()
    refs()
    ev("""async data=>{
      const t=new DataTransfer(), input=$('refFiles');
      t.items.add(new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],
                           'ref.png',{type:'image/png'}));
      input.files=t.files;
      const reading=input.onchange({target:input});
      addPage();
      await reading;
    }""", base64.b64encode(image_file()["buffer"]).decode())
    assert [len(d["refs"]) for d in save()["pages"]] == [0, 0]
    assert "中止" in page.inner_text("#refStatus")
    assert page.is_enabled("#addRef")
    assert "参考画像2枚目：" not in ev("promptText().split('【参考画像の対応】').at(-1)")
    print("PASS: page change cancels pending reference import")

    # Mixed batch, standalone broken file, reference notice and atomic JSON load.
    broken = image_file()
    broken["buffer"] = broken["buffer"][:10]
    page.set_input_files("#refFiles", broken)
    page.wait_for_function("()=>!$('addRef').disabled")
    assert ev("doc.refs.length===0")
    assert "追加できません" in page.inner_text("#refStatus")
    page.set_input_files("#refFiles", [broken] + [image_file(fmt) for fmt in ("PNG", "JPEG", "WEBP")])
    page.wait_for_function("()=>!$('addRef').disabled")
    assert page.is_visible("#refStatus")
    message = page.inner_text("#refStatus")
    assert "3枚追加" in message and "1枚を追加できません" in message
    page.locator("#refRows input").first.fill("人物資料")
    page.click("#outTab")
    assert not page.inner_text("#promptStatus")
    assert "人物資料" in page.input_value("#promptOut")
    good = save()
    reset()
    load(good)
    assert ev("doc.refs.length===3")
    assert ev("doc.refs[0].role==='人物資料'")
    good["pages"][1]["refs"][0]["data"] = "data:image/png;base64," + base64.b64encode(broken["buffer"]).decode()
    page.click("#rect")
    load(good)
    assert "開けません" in page.inner_text("#hint")
    assert ev("doc.panels.length===1 && doc.refs.length===3")
    print("PASS: image decoding, JSON preservation, notification location")

    reset()
    page.click("#rect")
    page.click("#undo")
    page.click("#refsTab")
    page.dispatch_event("#overall", "input")
    assert page.is_enabled("#redo")
    page.fill("#overall", "駅のホーム")
    page.click("#editTab")
    assert page.is_disabled("#redo")
    assert save()["pages"][0]["overall"] == "駅のホーム"
    page.click("#undo")
    assert ev("doc.overall===''")
    page.click("#redo")
    page.click("#rect")
    page.fill("#quickEdit textarea", "描写")
    page.locator("#quickEdit textarea").press_sequentially("123")
    page.click("#undo")
    assert ev("doc.panels.length===1 && !doc.panels[0].scene")
    page.click("#redo")
    assert ev("doc.panels[0].scene==='描写123'")
    page.click("#bubble")
    page.mouse.click(*point(150, 200))
    section("連結")
    page.get_by_text("続きを追加", exact=True).click()
    page.locator("#quickEdit input").fill("話者")
    page.locator("#quickEdit textarea").fill("セリフ")
    page.click("#undo")
    assert ev("doc.bubbles.length===2 && doc.bubbles.every(b=>b.speaker==='話者' && !b.dialogue)")
    page.click("#undo")
    assert ev("doc.bubbles.every(b=>!b.speaker)")
    print("PASS: redo invalidation, grouped text history, linked speakers")

    reset()
    page.click("#rect")
    page.click("#bubble")
    page.mouse.click(*point(150, 200))
    section("しっぽ")
    page.get_by_text("自由調整", exact=True).click()
    page.get_by_label("長さ（px）").fill("220")
    page.get_by_label("長さ（px）").press("Tab")
    for abort in (True, False):
        page.mouse.move(*point(150, 200))
        page.mouse.down()
        page.mouse.move(*point(150, 1110), steps=4)
        assert ev("drag!==null && !validPose(sel(),[sel()])")
        assert page.is_disabled("#save")
        assert ev("""()=>{
          let called=false;
          const original=download;
          try{download=()=>{called=true};$('save').onclick();return !called}
          finally{download=original}
        }""")
        if abort:
            page.keyboard.press("Escape")
        page.mouse.up()
        assert page.is_enabled("#save")
        assert ev("validateProject(projectData()).pages[0].bubbles[0].y===200")
    project = save()
    reset()
    load(project)
    assert ev("doc.bubbles[0].pose.len===110")
    print("PASS: saving blocked during drag, restored after Escape and release")

    reset()
    page.click("#rect")
    section("下絵")
    page.locator("#inspector input[type=file]").set_input_files(image_file())
    page.wait_for_selector("#art image")
    page.get_by_text("下絵を調整", exact=True).click()
    page.mouse.move(*point(130, 190))
    page.mouse.down()
    page.mouse.move(*point(620, 190), steps=5)
    page.mouse.up()
    page.click("#outTab")
    page.check("#include")
    assert "【下絵】" not in page.input_value("#promptOut")
    assert "下絵なし" in page.inner_text("#note")
    assert all(r <= g + 50 for _, (r, g, b) in png().getcolors(1 << 20))
    assert len(save()["images"]) == 1
    assert ev("""()=>{
      const panel=doc.panels[0],s=panel.sketch;
      panel.pts=[[0,0],[400,0],[400,100],[100,100],[100,400],[0,400]];
      panel.sketch={...s,zoom:.25,u:.25,v:.25};
      if(exported(doc).length)return false;
      panel.sketch.u=-.125;
      if(exported(doc).length)return false;
      panel.sketch.u=-.15;
      return exported(doc).length===1;
    }""")
    print("PASS: off-panel, concave cutout, edge contact and partial overlap")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
        check(browser.new_page(viewport={"width": 1366, "height": 768}))
        browser.close()
