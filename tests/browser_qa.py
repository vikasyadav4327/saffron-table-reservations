"""Real Chromium QA and screenshots; optional Playwright development dependency."""
import datetime as dt
import os
import sys
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import app
SHOTS=ROOT/"screenshots";SHOTS.mkdir(exist_ok=True)
NOW=dt.datetime(2027,1,5,10,0)
def wait_text(page,selector,text):expect(page.locator(selector)).to_contain_text(text,timeout=6000)
def enter_booking(page,when="2027-01-05",guests="2",time="17:00"):
    # Same-value fill may not produce a change event, so wait for server-driven buttons.
    page.locator("#date").fill(when);page.locator("#party").select_option(guests)
    slot=page.locator(f'.slot[data-time="{time}"]')
    expect(slot).to_be_enabled(timeout=6000)
    slot.click()
    expect(page.locator("#submit")).to_be_enabled()
def contrast(page,state):
    values=page.evaluate(r"""() => {
      const rgb=s=>{const a=s.match(/[\d.]+/g).map(Number);return [a[0],a[1],a[2],a[3]??1]};
      const f=x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4};
      const lum=x=>.2126*f(x[0])+.7152*f(x[1])+.0722*f(x[2]);
      const active=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&!e.closest('[hidden],.sr,.skip,script,style,option,.hero,.story-right')&&!e.disabled;
      return Array.from(document.querySelectorAll("body *")).filter(e=>active(e)&&(Array.from(e.childNodes).some(n=>n.nodeType===3&&n.textContent.trim())||e.matches('select,input'))).map(e=>{let bg=[255,255,255,1],chain=[];for(let x=e;x;x=x.parentElement)chain.push(rgb(getComputedStyle(x).backgroundColor));for(const c of chain.reverse())bg=[c[0]*c[3]+bg[0]*(1-c[3]),c[1]*c[3]+bg[1]*(1-c[3]),c[2]*c[3]+bg[2]*(1-c[3]),1];const fg=rgb(getComputedStyle(e).color),a=lum(fg),b=lum(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);return {label:e.textContent.trim().slice(0,70),ratio,pass:ratio>=4.5};});
    }""")
    assert values and all(x["pass"] for x in values),(state,[x for x in values if not x["pass"]])
    print(f"  {state}: {len(values)} active non-image text/control samples; minimum {min(x['ratio'] for x in values):.2f}:1")
with tempfile.TemporaryDirectory() as tmp:
 store=app.Store(Path(tmp)/"test.sqlite",lambda:NOW);store.seed_demo()
 server=app.make_server(store);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f"http://127.0.0.1:{server.server_port}/"
 try:
  with sync_playwright() as pw:
   launch={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"]}
   if os.environ.get("CHROMIUM_PATH"):launch["executable_path"]=os.environ["CHROMIUM_PATH"]
   b=pw.chromium.launch(**launch);page=b.new_page(viewport={"width":1440,"height":960},reduced_motion="reduce",device_scale_factor=1)
   req=[];errors=[];page.on("request",lambda r:req.append(r.url));page.on("pageerror",lambda e:errors.append(str(e)))
   page.goto(url);expect(page.locator(".dish")).to_have_count(14);wait_text(page,"#connection","connected")
   expect(page.locator(".slot")).to_have_count(3)
   assert page.locator(".hero-art img").evaluate("(e)=>e.complete&&e.naturalWidth===960")
   assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
   page.screenshot(path=str(SHOTS/"01-desktop.png"));contrast(page,"Desktop default")
   print("PASS 01 desktop entry, original generated photo, 14 dishes, real API data, no overflow")
   page.get_by_role("button",name="Mains",exact=True).click();expect(page.locator(".dish")).to_have_count(4)
   page.locator("#diet").select_option("Vegan");expect(page.locator(".dish")).to_have_count(1)
   assert "Harissa cauliflower" in page.locator(".dish").inner_text()
   page.locator("#diet").select_option("All");page.get_by_role("button",name="All",exact=True).click();expect(page.locator(".dish")).to_have_count(14)
   page.locator("#menu").scroll_into_view_if_needed();page.locator("#menu").screenshot(path=str(SHOTS/"02-menu.png"))
   print("PASS 02 combined menu filtering, reset, all original menu entries")
   page.locator("#date").fill("2027-01-11");wait_text(page,"#slot-status","Closed");expect(page.locator("#submit")).to_be_disabled()
   page.locator("#date").fill("2027-01-10");expect(page.locator(".slot")).to_have_count(2);assert "12:00 PM" in page.locator(".slot").first.inner_text()
   page.locator("#date").fill("2027-02-06");wait_text(page,"#slot-status","next 30 days")
   print("PASS 03 Monday closed, Sunday lunch and out-of-range validation via server")
   enter_booking(page,"2027-01-06","4","17:00")
   wait_text(page,'.slot[data-time="17:00"]',"10 seats left")
   page.locator("#reserve").screenshot(path=str(SHOTS/"03-booking.png"))
   before=store.availability("2027-01-06")["slots"][0]["remaining"]
   page.locator("#occasion").select_option("Anniversary");enter_booking(page,"2027-01-06","4","17:00")
   page.locator("#submit").click();expect(page.locator("#confirmation")).to_be_visible()
   assert page.locator("#confirmation").evaluate("(e)=>e===document.activeElement")
   ref=store.list_day("2027-01-06")["reservations"][-1]["ref"]
   summary=page.locator("#summary").inner_text();assert "4" in summary and "Anniversary" in summary and "Booked" in summary
   assert store.availability("2027-01-06")["slots"][0]["remaining"]==before-4
   page.locator("#reserve").screenshot(path=str(SHOTS/"04-confirmed.png"));contrast(page,"Confirmation")
   print("PASS 04 submitted local record, confirmation focus and actual capacity reduction")
   admin=b.new_page(viewport={"width":1440,"height":960},reduced_motion="reduce")
   admin.goto(url+"admin");admin.locator("#diary-date").fill("2027-01-06")
   wait_text(admin,"#admin-status","4 reservation records")
   admin.locator("#refresh").focus();admin.locator("#refresh").blur();admin.screenshot(path=str(SHOTS/"05-admin.png"),full_page=True);contrast(admin,"Admin diary")
   row=admin.locator("#diary tr").filter(has_text="Anniversary");button=row.get_by_role("button",name="Cancel reservation",exact=False);button.click()
   expect(admin.locator("#cancel-dialog")).to_be_visible();assert admin.locator("#cancel-no").evaluate("(e)=>e===document.activeElement")
   admin.locator("#cancel-no").click();expect(admin.locator("#cancel-dialog")).to_be_hidden();assert button.evaluate("(e)=>e===document.activeElement")
   button.click();admin.locator("#cancel-yes").click();expect(admin.locator("#cancel-dialog")).to_be_hidden();expect(row).to_contain_text("Cancelled")
   assert store.availability("2027-01-06")["slots"][0]["remaining"]==before
   admin.screenshot(path=str(SHOTS/"07-admin-after-cancellation.png"),full_page=True)
   admin.locator("#status-filter").select_option("Cancelled");expect(admin.locator("#diary tr")).to_have_count(1)
   print("PASS 05 staff filters, Cancel dialog keyboard focus, release and retained audit")
   page.locator("#new-booking").click();expect(page.locator("#booking")).to_be_visible();wait_text(page,'.slot[data-time="17:00"]',"10 seats left")
   print("PASS 06 customer refresh shows released seats")
   # Competing clients both see the same seat count; a third write consumes most capacity.
   a=b.new_page();a.goto(url);enter_booking(a,"2027-01-06","6","17:00")
   c=b.new_page();c.goto(url);enter_booking(c,"2027-01-06","6","17:00")
   a.locator("#submit").click();expect(a.locator("#confirmation")).to_be_visible()
   c.locator("#submit").click();wait_text(c,"#form-error","4 seats left")
   expect(c.locator('.slot[data-time="17:00"]')).to_be_disabled()
   assert store.availability("2027-01-06")["slots"][0]["remaining"]==4
   print("PASS 07 two independent browsers: stale seat selection receives conflict and refreshed slots")
   mobile=b.new_page(viewport={"width":390,"height":844},device_scale_factor=1,is_mobile=True,has_touch=True,reduced_motion="reduce")
   mobile.goto(url);expect(mobile.locator(".dish")).to_have_count(14);wait_text(mobile,"#connection","connected")
   assert mobile.evaluate("document.documentElement.scrollWidth===innerWidth");mobile.screenshot(path=str(SHOTS/"06-mobile.png"));contrast(mobile,"Mobile default")
   mobile.locator("#nav-toggle").focus();mobile.keyboard.press("Enter");expect(mobile.locator("#nav")).to_be_visible();mobile.keyboard.press("Escape");assert mobile.locator("#nav-toggle").evaluate("(e)=>e===document.activeElement")
   mobile.keyboard.press("Enter");mobile.keyboard.press("Tab");mobile.keyboard.press("Enter");expect(mobile.locator("#nav")).to_be_hidden();assert mobile.locator("#menu").evaluate("(e)=>e===document.activeElement")
   enter_booking(mobile,"2027-01-10","2","12:00");mobile.locator("#submit").focus();mobile.keyboard.press("Enter");expect(mobile.locator("#confirmation")).to_be_visible()
   assert mobile.evaluate("document.documentElement.scrollWidth===innerWidth")
   mobile.locator("#reserve").screenshot(path=str(SHOTS/"08-mobile-booking.png"))
   print("PASS 08 mobile keyboard menu focus recovery and booking workflow, no overflow")
   tiny=b.new_page(viewport={"width":320,"height":700},device_scale_factor=1,is_mobile=True,has_touch=True)
   tiny.goto(url);expect(tiny.locator(".dish")).to_have_count(14);assert tiny.evaluate("document.documentElement.scrollWidth===innerWidth")
   tiny.goto(url+"admin");wait_text(tiny,"#admin-status","records")
   assert tiny.evaluate("document.documentElement.scrollWidth===innerWidth")
   assert tiny.locator(".table-scroll").evaluate("(e)=>e.scrollWidth>e.clientWidth")
   print("PASS 09 320px storefront/admin responsive; admin table has contained scrolling")
   assert all(u.startswith(url) for u in req),req
   assert not errors,errors
   print("PASS 10 no external network requests/JS exceptions, local API only")
   b.close()
 finally:
  server.shutdown();server.server_close();thread.join()
