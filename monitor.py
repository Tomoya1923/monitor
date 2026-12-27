import os, json, smtplib, ssl
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from email.message import EmailMessage
from playwright.sync_api import sync_playwright

URL = "https://www.chillnn.com/ja/1a0608be5192c4/plan/1a060ca4c4d3b8"
API = "https://api.chillnn.com/reservation/guest/graphql"
OP = "SelectDateDateStayStartAvailable"
QUERY = """query SelectDateDateStayStartAvailable($baseInfo: BaseInfoInput!, $dateInfo: DateStayStartAvailableInput!) {
 dateStayStartAvailable(baseInfo: $baseInfo, dateInfo: $dateInfo) {
 availableStayStartDates { date selectable available }
 }
}"""
def check():
    base = {}
    group = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(locale="ja-JP", timezone_id="Asia/Tokyo")
        page = context.new_page()
        def capture(response):
            if response.url != API:
                return
            try:
                payload = response.request.post_data_json
                if response.json().get("errors"):
                    return
                v = payload.get("variables", {})
                op = payload.get("operationName", "")
                if isinstance(op, str) and op.isascii() and op.isidentifier():
                    print("GraphQL operation:", op, flush=True)
                if op == "RCGroupUpdate":
                    group.update(v)
                if op.startswith(OP):
                    base.update(v.get("baseInfo", {}))
            except Exception:
                pass
        page.on("response", capture)
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        for label in ["チケット購入", "予約する", "空き状況を確認", "日付を選択"]:
            for role in ["button", "link"]:
                button = page.get_by_role(role, name=label, exact=True)
                if button.count() == 1 and button.is_visible():
                    button.click(timeout=5000)
                    page.wait_for_timeout(2000)
                    break
        page.wait_for_timeout(2000)
        people = page.get_by_role("button", name="人数", exact=False).filter(has_text="大人")
        if people.count() == 1 and people.is_visible():
            people.click(timeout=5000)
            page.wait_for_timeout(1000)
            for role in ("button", "spinbutton"):
                for el in page.get_by_role(role).all()[:80]:
                    if el.is_visible():
                        print("People control:", role, (el.inner_text() or "")[:80], "aria:", (el.get_attribute("aria-label") or "")[:80], "title:", (el.get_attribute("title") or "")[:80], flush=True)
            controls = page.locator("body").evaluate("""body => Array.from(body.querySelectorAll("button, select, input, [role=button], [role=spinbutton], [tabindex], svg")).filter(e => e.getBoundingClientRect().width && e.getBoundingClientRect().height).map(e => ({tag:e.tagName, cls:e.getAttribute("class")?.slice(0,180), label:e.getAttribute("aria-label"), options:e.tagName==="SELECT"?Array.from(e.options).map(o=>o.textContent.slice(0,30)):undefined, parent:e.parentElement?.innerText?.slice(0,100), icon:e.tagName.toLowerCase()==="svg"?e.getAttribute("class"):undefined})).filter(e=>/大人|人数|決定する|部屋を追加/.test(e.parent||""))""")
            for i, control in enumerate(controls):
                print("Guest control", i, json.dumps(control, ensure_ascii=False), flush=True)
            print("Guest control count:", len(controls), flush=True)
            guest_html = page.locator("body").evaluate("""body => Array.from(body.querySelectorAll("*")).filter(e=>e.children.length===0 && /^大人$|^大人\\s*2\\s*名$/.test(e.textContent.trim()) && e.getBoundingClientRect().width).map(e=>{let p=e;for(let i=0;i<3&&p.parentElement;i++)p=p.parentElement;return p.outerHTML.replace(/(data-[\\w-]+|id|value)="[^"]*"/g,"")}).slice(0,5)""")
            for html in guest_html:
                for i in range(0, min(len(html), 16000), 700):
                    print("Adult HTML:", html[i:i+700], flush=True)
            minus = page.get_by_role("button", name="大人の人数を減らす", exact=True)
            if minus.count() == 1 and minus.is_visible() and minus.is_enabled():
                minus.click(timeout=5000)
                page.wait_for_timeout(1000)
            for label in ("確定", "適用", "完了", "決定", "決定する"):
                confirm = page.get_by_role("button", name=label, exact=True)
                if minus.count() == 1 and confirm.count() == 1 and confirm.is_visible() and confirm.is_enabled():
                    confirm.click(timeout=5000)
                    page.wait_for_timeout(1000)
                    break
            if people.count() == 1 and "大人1名" in people.inner_text():
                dates = page.get_by_role("button", name="日付", exact=False).filter(has_text="未選択")
                if dates.count() == 1 and dates.is_visible():
                    dates.click(timeout=5000)
                    page.wait_for_timeout(3000)
        def adults(v):
            if isinstance(v, dict):
                if "adultNum" in v:
                    return v["adultNum"]
                for item in v.values():
                    n = adults(item)
                    if n is not None:
                        return n
            return None
        if adults(group) != 1 or not base.get("sessionID"):
            print("Calendar session captured:", bool(base.get("sessionID")), flush=True)
            print("Adult count verified:", adults(group) == 1, flush=True)
            print("Page title:", page.title()[:100], flush=True)
            for role in ("button", "link"):
                for el in page.get_by_role(role).all()[:100]:
                    if el.is_visible():
                        label = (el.inner_text() or el.get_attribute("aria-label") or "").strip()
                        if any(word in label for word in ("予約", "購入", "日付", "人数", "大人", "空き", "次へ", "選択", "宿泊")):
                            print("Visible control:", role, label[:100], flush=True)
            raise RuntimeError("One-person session not verified; UI selectors require testing")
        found = set()
        today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
        for start, end in [(date(2027,1,1),date(2027,1,31)),(date(2027,2,1),date(2027,2,28))]:
            start = max(start,today)
            if start > end:
                continue
            r = context.request.post(API, data={"operationName":OP,"query":QUERY,"variables":{"baseInfo":base,"dateInfo":{"startDt":str(start),"endDt":str(end)}}},timeout=30000)
            if not r.ok:
                raise RuntimeError("API request failed")
            data = r.json()
            if data.get("errors"):
                raise RuntimeError("GraphQL request failed")
            rows = data["data"]["dateStayStartAvailable"]["availableStayStartDates"]
            expected = {str(start+timedelta(days=i)) for i in range((end-start).days+1)}
            if not expected.issubset({row["date"] for row in rows}):
                raise RuntimeError("Incomplete calendar")
            found.update(row["date"] for row in rows if row["date"] in expected and row["selectable"] is True)
        browser.close()
        return found

def main():
    if datetime.now(ZoneInfo("Asia/Tokyo")).date() > date(2027,2,28):
        print("Monitoring period ended")
        return
    state = Path("notified.json")
    old = set(json.loads(state.read_text())) if state.exists() else set()
    new = sorted(check()-old)
    if not new:
        print("No new selectable dates")
        return
    msg = EmailMessage()
    msg["Subject"] = "【空きあり】深海浪漫奇譚"
    msg["From"] = os.environ["GMAIL_ADDRESS"]
    msg["To"] = os.environ["NOTIFY_EMAIL"]
    msg.set_content("選択可能な日付（1名）\n"+"\n".join(new)+"\n"+URL)
    with smtplib.SMTP("smtp.gmail.com",587,timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(os.environ["GMAIL_ADDRESS"],os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        smtp.send_message(msg)
    state.write_text(json.dumps(sorted(old.union(new))))
    print("Notification sent")

if __name__ == "__main__":
    main()
