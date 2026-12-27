"""Windows: py -3.12 watch.py. Ctrl+C stops the monitor."""
import getpass
import os
from pathlib import Path
import smtplib
import ssl
import subprocess
import sys
import time
import venv
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
END = datetime(2027, 3, 1, tzinfo=JST)


def watch(run, clock=time.time, sleep=time.sleep, end=END.timestamp()):
    while clock() < end:
        start = clock()
        print(datetime.fromtimestamp(start, JST).isoformat(), flush=True)
        try:
            run()
        except (subprocess.SubprocessError, OSError) as exc:
            print("Check failed:", type(exc).__name__, "Retrying in next cycle.", flush=True)
        sleep(max(0, min(start + 600, end) - clock()))


def main():
    if time.time() >= END.timestamp():
        print("Monitoring period ended.")
        return
    import msvcrt
    source = Path(__file__).resolve().parent
    work = Path.home() / ".chillnn-monitor"
    work.mkdir(exist_ok=True, mode=0o700)
    os.chdir(work)
    with open("watch.lock", "a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("Already running.")
        python = work / "env" / "Scripts" / "python.exe"
        if not Path("installed-v1").exists() or not python.exists():
            venv.create("env", with_pip=True)
            subprocess.run([python, "-m", "pip", "install", "playwright==1.51.0", "tzdata"], check=True)
            subprocess.run([python, "-m", "playwright", "install", "chromium"], check=True)
            Path("installed-v1").touch()
        state = Path("notified.json")
        previous = source / state
        if previous.exists() and not state.exists():
            state.write_bytes(previous.read_bytes())
        address = input("Gmail address: ").strip()
        password = "".join(getpass.getpass("Gmail app password (hidden): ").split())
        if len(password) != 16 or not address.endswith("@gmail.com"):
            sys.exit("Check Gmail address and 16-character app password.")
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(address, password)
        env = dict(os.environ, GMAIL_ADDRESS=address, NOTIFY_EMAIL=address,
                   GMAIL_APP_PASSWORD=password, PYTHONUTF8="1")
        watch(lambda: subprocess.run([python, "-u", source / "monitor.py"],
                                     env=env, timeout=300, check=True))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
