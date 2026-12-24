"""Run with Python, Playwright (Chromium) and Pillow from the repository root."""
import io
import shutil
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright


def check(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.set_default_timeout(5000)
    page.set_content(Path("komawari-studio/komawari-studio.html").read_text(encoding="utf-8"))
    evaluate = page.evaluate

    def button(label):
        page.get_by_role("button", name=label, exact=True).first.click()

    def section(label):
        page.locator("#inspector summary").filter(has_text=label).first.click()

    def png():
        with page.expect_download() as download:
            page.click("#png")
        return Image.open(download.value.path()).convert("RGB")

    def point(x, y):
        return evaluate("""([x,y])=>{
          const q=new DOMPoint(x,y).matrixTransform(paper.getScreenCTM());
          return [q.x,q.y];
        }""", [x, y])

    evaluate("addPanel([[20,20],[780,20],[780,1000],[420,1000],[420,650],[20,650]])")
    page.click("#bubble")
    page.mouse.click(*point(400, 440))
    section("連結")
    button("続きを追加")
    page.locator("#inspector select").first.select_option("round")
    assert evaluate("sel().shape==='round' && sel().chain && members(sel()).length===2")
    section("しっぽ")
    button("自由調整")
    def layout():
        return evaluate("""async () => {
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
          return ['#hint', '.workspace', '#paper', 'aside'].map(selector=>{
            const box=document.querySelector(selector).getBoundingClientRect();
            return [box.top,box.height];
          });
        }""")

    baseline = layout()
    hint = page.inner_text("#hint")
    assert hint
    for handle in ("root", "tip"):
        x, y = evaluate("key=>world(sel(),tailGeometry(sel())[key])", handle)
        page.mouse.move(*point(x, y))
        page.mouse.down()
        assert layout() == baseline
        if handle == "tip":
            page.mouse.move(*point(400, 440))
            assert layout() == baseline
            assert "外側" in page.inner_text("#hint")
            target = point(x-25, y+20)
        else:
            target = point(x-4, y-1)
        page.mouse.move(*target, steps=5)
        during = layout()
        assert during == baseline, (baseline, during)
        assert page.inner_text("#hint") == hint
        page.mouse.up()
        assert layout() == baseline
    assert evaluate("sel().pose.len>45")
    assert evaluate("""()=>{
      const [a,b]=doc.bubbles,names=['round','oval','square','capsule','diamond'];
      return names.every(x=>names.every(y=>connected([
        {...a,shape:x},{...b,shape:y,x:a.x-110,y:a.y,angle:15}
      ])));
    }""")
    page.click("#listTab")
    page.locator("#layers button").first.click()
    section("下絵")
    data = io.BytesIO()
    Image.new("RGB", (200, 200), "red").save(data, "PNG")
    page.locator("#inspector input[type=file]").set_input_files(
        {"name": "sample.png", "mimeType": "image/png", "buffer": data.getvalue()}
    )
    page.wait_for_selector("#art image")
    button("コマを埋める")
    page.click("#outTab")
    assert png().getpixel((1200, 1600))[1] > 240
    page.check("#include")
    assert "【下絵】" in page.input_value("#promptOut")
    image = png()
    assert image.getpixel((1200, 1600))[1] < 210
    assert image.getpixel((400, 1600)) == (255, 255, 255)
    with page.expect_download() as download:
        page.click("#save")
    page.click("#addPage")
    page.set_input_files("#file", download.value.path())
    page.wait_for_selector("#art image")
    assert evaluate("doc.bubbles[1].pose.len>45 && doc.panels[0].sketch.alpha===40")
    page.set_viewport_size({"width": 390, "height": 844})
    for tab in ["refs", "edit", "out"]:
        page.click("#" + tab + "Tab")
        assert evaluate("document.documentElement.scrollWidth<=innerWidth")
    # A triangle must open into the body, including when another bubble is linked.
    page.set_viewport_size({"width": 1366, "height": 768})
    evaluate("""()=>{
      const panel=doc.panels[0].id;
      doc.includeSketch=false;
      const base={panel,shape:'square',w:150,h:90,angle:0,tailStyle:'triangle',tail:'sw'};
      doc.bubbles=[
        {...base,id:'a',x:220,y:200,label:'A'},
        {...base,id:'b',x:400,y:400,label:'B',chain:'bc',rank:0,
          pose:{base:90,dir:90,len:48}},
        {...base,id:'c',x:510,y:400,label:'C',chain:'bc',rank:1,tail:'none'}
      ];
      render();
    }""")
    image = png()
    for x, y in [(186, 245), (400, 445)]:
        # Interior along the join, with black side walls on both sides.
        for dy in range(-5, 6):
            assert min(image.getpixel((2*x, 2*y+dy))) > 245
        for side in [-1, 1]:
            assert any(max(image.getpixel((2*x+side*dx, 2*y))) < 80 for dx in range(5, 35))
        assert evaluate("""([x,y])=>{
          const p=new DOMPoint(x,y).matrixTransform(paper.getScreenCTM());
          return document.elementsFromPoint(p.x,p.y).some(e=>e.hasAttribute('data-tail'));
        }""", [x,y])
    assert not errors, errors


if __name__ == "__main__":
    with ZipFile("komawari-studio-v1.3-release.zip") as archive:
        for name in ("komawari-studio.html", "操作説明.txt"):
            assert archive.read(name) == Path("komawari-studio", name).read_bytes()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
        check(browser.new_page(viewport={"width": 1366, "height": 768}))
        browser.close()
    print("v1.3 OK")
