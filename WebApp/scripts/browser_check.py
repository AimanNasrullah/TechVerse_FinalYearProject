"""Real-browser check of a RUNNING TechVerse server, using headless Microsoft Edge (or Chrome).

    pip install websocket-client          # only extra dependency (pure Python)
    python scripts/browser_check.py [--base http://127.0.0.1:5000] [--out browser_check_out]
                                    [--db instance/techverse.db] [--browser "C:/.../msedge.exe"]

Drives the browser over the DevTools protocol (no WebDriver binary needed), signs up a throwaway user,
visits every main page, fills and submits the real Preferences form, and reports per page: JavaScript
errors, failed requests (HTTP >= 400), broken images and whether Chart.js / Plotly charts were drawn.
Screenshots are saved to --out. With --db, the throwaway user is deleted from that SQLite file afterwards.
Exits non-zero if any page has a JavaScript error, failed request or broken image.

This catches front-end problems the pytest suite cannot (it only sees HTML strings), e.g. a CDN script
that loads but throws, or a relative image path that 404s.
"""
import argparse
import base64
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

try:
    import websocket
except ImportError:
    sys.exit("websocket-client is required: pip install websocket-client")

BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]
# Browser requests for /favicon.ico on raw JSON responses are not app errors.
IGNORED_FAILURES = ("/favicon.ico",)


class Browser:
    def __init__(self, exe, port=9333):
        self.profile = tempfile.mkdtemp(prefix="tv_browser_")
        self.proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={port}",
                                      f"--user-data-dir={self.profile}", "--window-size=1400,1000",
                                      "--no-first-run", "--disable-extensions", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = None
        for _ in range(60):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                page = next(t for t in targets if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.5)
        if page is None:
            raise RuntimeError("browser did not start with remote debugging")
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=300, suppress_origin=True)
        self.msg_id = 0
        self.events = []
        for domain in ("Page", "Runtime", "Log", "Network"):
            self.call(f"{domain}.enable")

    def call(self, method, **params):
        self.msg_id += 1
        my = self.msg_id
        self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == my:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})
            self.events.append(m)

    def drain(self, seconds):
        end = time.time() + seconds
        self.ws.settimeout(0.5)
        while time.time() < end:
            try:
                self.events.append(json.loads(self.ws.recv()))
            except websocket.WebSocketTimeoutException:
                pass
        self.ws.settimeout(300)

    def js(self, expr, await_promise=False):
        r = self.call("Runtime.evaluate", expression=expr, awaitPromise=await_promise, returnByValue=True)
        return r.get("result", {}).get("value")

    def navigate(self, url, settle):
        self.events.clear()
        self.call("Page.navigate", url=url)
        end, loaded = time.time() + 240, False
        self.ws.settimeout(1)
        while time.time() < end and not loaded:
            try:
                m = json.loads(self.ws.recv())
                self.events.append(m)
                loaded = m.get("method") == "Page.loadEventFired"
            except websocket.WebSocketTimeoutException:
                pass
        self.ws.settimeout(300)
        self.drain(settle)
        return loaded

    def problems(self):
        errors, failed = [], []
        for m in self.events:
            meth, p = m.get("method"), m.get("params", {})
            if meth == "Runtime.exceptionThrown":
                d = p["exceptionDetails"]
                desc = d.get("exception", {}).get("description") or d.get("text", "")
                errors.append(f"{desc[:200]} @ {d.get('url', '')}:{d.get('lineNumber')}")
            elif meth == "Runtime.consoleAPICalled" and p.get("type") == "error":
                errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))[:200])
            elif meth == "Log.entryAdded" and p["entry"]["level"] == "error":
                text = f'{p["entry"]["text"][:200]} {p["entry"].get("url", "")}'
                if not any(x in text for x in IGNORED_FAILURES):
                    errors.append(text)
            elif meth == "Network.responseReceived" and p["response"]["status"] >= 400:
                if not any(x in p["response"]["url"] for x in IGNORED_FAILURES):
                    failed.append(f'{p["response"]["status"]} {p["response"]["url"]}')
            elif meth == "Network.loadingFailed" and not p.get("canceled"):
                failed.append(f'FAILED {p.get("errorText")} ({p.get("type")})')
        return errors, failed

    def screenshot(self, path):
        shot = self.call("Page.captureScreenshot", format="png")
        Path(path).write_bytes(base64.b64decode(shot["data"]))

    def close(self):
        try:
            self.ws.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            shutil.rmtree(self.profile, ignore_errors=True)


FILL_DETAILS_FORM = """
(() => {
  const form = document.querySelector('form[method="POST"], form[method="post"]');
  if (!form) return 'no form';
  const filled = [];
  form.querySelectorAll('select').forEach(s => {
    const opt = Array.from(s.options).find(o => o.value && o.value.toLowerCase() !== 'null' && o.value !== 'other');
    if (opt) { if (s.multiple) { opt.selected = true; } else { s.value = opt.value; } filled.push(s.name + '=' + opt.value); }
  });
  form.querySelectorAll('input[type=text], input[type=number], input:not([type])').forEach(i => {
    if (!i.value && i.name && i.offsetParent !== null) { i.value = i.type === 'number' ? '2' : 'Computer Science'; filled.push(i.name); }
  });
  HTMLFormElement.prototype.submit.call(form);
  return filled.join(', ');
})()"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--out", default="browser_check_out")
    ap.add_argument("--db", help="SQLite file to remove the throwaway user from afterwards")
    ap.add_argument("--browser", help="path to msedge/chrome executable")
    args = ap.parse_args()

    exe = args.browser or next((c for c in BROWSER_CANDIDATES if Path(c).exists()), None)
    if not exe:
        sys.exit("No Edge/Chrome found; pass --browser")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    email = f"browsercheck{int(time.time())}@example.com"
    password = "Browser-Check-Pw-123"
    report, bad = {}, []

    b = Browser(exe)

    def visit(name, path, settle=4):
        loaded = b.navigate(base + path, settle)
        errors, failed = b.problems()
        broken = b.js("Array.from(document.images).filter(i => i.complete && i.naturalWidth === 0).map(i => i.src)") or []
        b.screenshot(out / f"{name}.png")
        info = {
            "path": b.js("location.pathname"),
            "title": b.js("document.title"),
            "loaded": loaded,
            "chartjs": b.js("typeof Chart !== 'undefined' ? Chart.version : null"),
            "plotly_charts": b.js("document.querySelectorAll('.js-plotly-plot').length"),
            "canvases": b.js("document.querySelectorAll('canvas').length"),
            "js_errors": errors,
            "failed_requests": failed,
            "broken_images": broken,
        }
        report[name] = info
        ok = loaded and not errors and not failed and not broken
        if not ok:
            bad.append(name)
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<28} {info['path']:<26} chartjs={info['chartjs']} "
              f"plotly={info['plotly_charts']} canvas={info['canvases']}"
              + ("" if ok else f"\n        errors={errors} failed={failed} broken_images={broken}"), flush=True)
        return info

    try:
        visit("01_login", "/login", 2)
        visit("02_signup", "/sign-up", 2)
        result = b.js(f"""
            (async () => {{
                const fd = new FormData();
                const v = {json.dumps({"email": email, "firstName": "Browser", "lastName": "Check",
                                       "phoneNum": "0123456789", "address": "1 Test Street",
                                       "password1": password, "password2": password})};
                for (const k in v) fd.append(k, v[k]);
                const csrf = document.querySelector('input[name="csrf_token"]');
                if (csrf) fd.append('csrf_token', csrf.value);
                const r = await fetch('/sign-up', {{method: 'POST', body: fd}});
                return await r.text();
            }})()""", await_promise=True)
        signed_up = '"success":true' in (result or "").replace(" ", "")
        print(f"[{'PASS' if signed_up else 'FAIL'}] sign-up via fetch: {result!r}")
        if not signed_up:
            bad.append("signup")

        dash = visit("03_dashboard", "/", 12)
        if not dash["plotly_charts"] or not dash["canvases"]:
            bad.append("dashboard charts not drawn")
            print("[FAIL] dashboard charts not drawn")
        visit("04_details", "/details", 4)
        chart = visit("05_chart", "/chart", 4)
        if not chart["canvases"] or not chart["chartjs"]:
            bad.append("chart page not drawn")
            print("[FAIL] /chart bar chart not drawn")
        visit("06_keywordVisualize", "/keywordVisualize", 5)
        visit("07_associateKeyword", "/associateKeyword", 5)
        visit("08_profile", "/profile", 3)
        visit("09_maps", "/maps", 3)
        visit("10_cmaps", "/Cmaps", 3)
        visit("11_recommendation_no_prefs", "/recommendation_page", 4)
        visit("12_keyword_details", "/keyword_details/python", 5)
        visit("13_jobDetails_no_prefs", "/jobDetails/1", 3)
        visit("14_setSkills", "/setSkills", 3)

        visit("15_details_form", "/details", 3)
        filled = b.js(FILL_DETAILS_FORM)
        print(f"        submitted Preferences form: {filled}")
        b.drain(4)
        visit("16_show_details", "/show_details", 2)
        visit("17_recommendation_with_prefs", "/recommendation_page", 6)
        visit("18_updateDetails", "/updateDetails", 4)
        visit("19_jobDetails_with_prefs", "/jobDetails/1", 3)
        visit("20_profile_with_prefs", "/profile", 3)
    finally:
        b.close()
        (out / "report.json").write_text(json.dumps(report, indent=2))
        if args.db:
            con = sqlite3.connect(args.db)
            row = con.execute("select id from user where email=?", (email,)).fetchone()
            if row:
                con.execute("delete from user_details where user_id=?", (row[0],))
                con.execute("delete from user where id=?", (row[0],))
                con.commit()
            con.close()
            print(f"        removed throwaway user {email}")

    print(f"\nSUMMARY: {len(report)} pages, {len(bad)} problems" + (f": {bad}" if bad else ""))
    print(f"Screenshots: {out.resolve()}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
