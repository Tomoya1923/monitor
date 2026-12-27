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
        page.wait_for_timeout(5000)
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
    with smtplib.SMTP_SSL("smtp.gmail.com",465,context=ssl.create_default_context(),timeout=30) as smtp:
        smtp.login(os.environ["GMAIL_ADDRESS"],os.environ["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)
    state.write_text(json.dumps(sorted(old.union(new))))
    print("Notification sent")

if __name__ == "__main__":
    main()
