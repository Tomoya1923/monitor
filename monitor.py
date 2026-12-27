import os, json, smtplib, ssl
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from email.message import EmailMessage
from playwright.sync_api import sync_playwright, expect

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
            combo = page.locator("label").filter(has_text="大人").locator("..").get_by_role("combobox")
            if combo.count() != 1:
                raise RuntimeError("Adult selector not unique")
            combo.click(timeout=5000)
            options = page.get_by_role("option")
            print("Adult options:", options.all_text_contents(), flush=True)
            one = page.get_by_role("option", name="1", exact=True)
            one.click(timeout=5000)
            try:
                expect(combo).to_have_text("1", timeout=10000)
            except AssertionError:
                print("Adult selector after click:", repr(combo.inner_text()), flush=True)
                print("Adult selector expanded:", combo.get_attribute("aria-expanded"), flush=True)
                raise RuntimeError("Adult selection not verified")
            print("Adult dropdown confirms 1", flush=True)
            page.get_by_role("button", name="決定する", exact=True).click(timeout=5000)
            page.wait_for_timeout(2000)
            if people.count() != 1 or "大人1名" not in people.inner_text():
                raise RuntimeError("Confirmed guest count not verified")
            print("UI confirms one adult", flush=True)
            dates = page.get_by_role("button", name="日付", exact=False).filter(has_text="未選択")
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
