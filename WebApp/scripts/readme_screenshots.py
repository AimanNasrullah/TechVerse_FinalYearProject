"""Capture the README screenshots (docs/screenshots/*.png) from a RUNNING TechVerse server with the job data loaded.

    uv run python scripts/readme_screenshots.py --db instance/techverse.db [--base http://127.0.0.1:5000]
                                                [--out ../docs/screenshots] [--browser "C:/.../msedge.exe"]

Uses the same headless Edge/Chrome driver as browser_check.py. Signs up a temporary "Demo User", saves example
preferences so the recommendations page has results, and captures one region of a page per screenshot.
With --db, the demo user is deleted from that SQLite file afterwards.
"""
import argparse
import base64
import json
import sqlite3
import sys
import time
from pathlib import Path

from browser_check import BROWSER_CANDIDATES, Browser

WEBAPP_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT = WEBAPP_DIR.parent / "docs" / "screenshots"

PREFERENCES = {
    "fieldOfStudy": "Computer Science",
    "quali": "degree",
    "location": "kuala lumpur",
    "yearsOfExp": "2",
    "skills": "python",
    "dataSubclass": "Developers/Programmers",
    "dataRole": "developer",
}

# file name, page, elements whose bounding box is captured (CSS selector or "h2:<heading text>"), max height in px
SHOTS = [
    ("trending-skills", "/", ["h2:Top Trending IT Skills", "#programmingSkillChart"], None),
    ("skill-network", "/", ["#graph"], None),
    ("salaries-wordcloud", "/", ["#pieChart", "#barChart", "h2:Average Low Salary", "h2:Average High Salary",
                                 "img[src*='wordcloud']"], None),
    ("categories-map", "/", [".plotly-graph-div:not(#graph)", "#mapFrame"], None),
    ("association-rules", "/associateKeyword", ["header.major", "#keywords-table"], 760),
    ("recommendations", "/recommendation_page", ["header.major", "body"], 900),
]

# Hide the fixed navigation bar and flash messages so they do not cover the captured regions.
HIDE_CHROME = """(() => {
  const s = document.createElement('style');
  s.textContent = '#header, .alert { display: none !important; }';
  document.head.appendChild(s);
})()"""

REGION = """((selectors, maxHeight) => {
  const find = sel => sel.startsWith('h2:')
    ? Array.from(document.querySelectorAll('h2')).find(h => h.innerText.trim().toLowerCase() === sel.slice(3).toLowerCase())
    : document.querySelector(sel);
  const rects = [];
  for (const sel of selectors) {
    const el = find(sel);
    if (!el) return 'not found: ' + sel;
    rects.push(el.getBoundingClientRect());
  }
  const pad = 24;
  const top = Math.max(0, Math.min(...rects.map(r => r.top)) + scrollY - pad);
  const left = Math.max(0, Math.min(...rects.map(r => r.left)) - pad);
  const right = Math.min(document.documentElement.clientWidth, Math.max(...rects.map(r => r.right)) + pad);
  let height = Math.max(...rects.map(r => r.bottom)) + scrollY + pad - top;
  if (maxHeight) height = Math.min(height, maxHeight);
  return {x: left, y: top, width: right - left, height: height};
})"""


def sign_up(b, base, email, password):
    b.navigate(base + "/sign-up", 2)
    fields = {"email": email, "firstName": "Demo", "lastName": "User", "phoneNum": "0123456789",
              "address": "1 Demo Street", "password1": password, "password2": password}
    result = b.js(f"""(async () => {{
        const fd = new FormData();
        const v = {json.dumps(fields)};
        for (const k in v) fd.append(k, v[k]);
        fd.append('csrf_token', document.querySelector('input[name="csrf_token"]').value);
        const r = await fetch('/sign-up', {{method: 'POST', body: fd}});
        return await r.text();
    }})()""", await_promise=True)
    if '"success":true' not in (result or "").replace(" ", ""):
        sys.exit(f"sign-up failed: {result!r}")


def save_preferences(b, base):
    b.navigate(base + "/details", 3)
    filled = b.js(f"""(() => {{
        const form = document.querySelector('form[method="POST"], form[method="post"]');
        const v = {json.dumps(PREFERENCES)};
        for (const k in v) {{ const el = form.elements[k]; if (!el) return 'missing ' + k; el.value = v[k]; }}
        const radio = Array.from(form.querySelectorAll('input[name="employmentType"]'))
            .find(r => /full/i.test(r.value)) || form.querySelector('input[name="employmentType"]');
        radio.checked = true;
        HTMLFormElement.prototype.submit.call(form);
        return 'ok';
    }})()""")
    if filled != "ok":
        sys.exit(f"could not fill the Preferences form: {filled}")
    b.drain(4)


def capture(b, base, out, name, path, selectors, max_height):
    b.navigate(base + path, 10)
    b.js(HIDE_CHROME)
    region = b.js(f"({REGION})({json.dumps(selectors)}, {json.dumps(max_height)})")
    if not isinstance(region, dict):
        raise RuntimeError(f"{name} ({path}): {region}")
    # Scroll there first: the theme fades sections in when they enter the viewport.
    b.js(f"window.scrollTo(0, {max(0, region['y'] - 100)})")
    b.drain(2.5)
    shot = b.call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                  clip={**region, "scale": 1})
    target = out / f"{name}.png"
    target.write_bytes(base64.b64decode(shot["data"]))
    print(f"saved {target.name:<24} {int(region['width'])}x{int(region['height'])} "
          f"{target.stat().st_size // 1024} KB")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--db", help="SQLite file to remove the demo user from afterwards")
    ap.add_argument("--browser", help="path to msedge/chrome executable")
    args = ap.parse_args()

    exe = args.browser or next((c for c in BROWSER_CANDIDATES if Path(c).exists()), None)
    if not exe:
        sys.exit("No Edge/Chrome found; pass --browser")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    email = f"demo{int(time.time())}@example.com"

    b = Browser(exe)
    try:
        sign_up(b, base, email, "Demo-User-Pw-123")
        save_preferences(b, base)
        for shot in SHOTS:
            capture(b, base, out, *shot)
    finally:
        b.close()
        if args.db:
            con = sqlite3.connect(args.db)
            row = con.execute("select id from user where email=?", (email,)).fetchone()
            if row:
                con.execute("delete from user_details where user_id=?", (row[0],))
                con.execute("delete from user where id=?", (row[0],))
                con.commit()
            con.close()
            print(f"removed demo user {email}")


if __name__ == "__main__":
    main()
