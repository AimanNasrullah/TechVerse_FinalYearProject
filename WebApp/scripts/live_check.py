"""Black-box check of a RUNNING TechVerse server over real HTTP (no test client).

    python scripts/live_check.py [--base http://127.0.0.1:5000] [--db instance/techverse.db] [--keep-user]

Signs up a throwaway user, logs in, saves preferences, then crawls every internal link, stylesheet,
script, image and iframe reachable from the pages and checks each one. With --db the throwaway user
(and its saved details) is deleted from that SQLite file afterwards.
"""
import argparse
import http.cookiejar
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

EMAIL = f"livecheck{int(time.time())}@example.com"
PASSWORD = "Live-Check-Pw-123"
results = []


def record(name, ok, detail=""):
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            self.found.append((tag, a["href"]))
        elif tag in ("script", "img", "iframe", "source") and a.get("src"):
            self.found.append((tag, a["src"]))
        elif tag == "form" and a.get("action"):
            self.found.append(("form", a["action"]))


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        cookies = urllib.request.HTTPCookieProcessor(self.jar)
        self.follow = urllib.request.build_opener(cookies)
        self.nofollow = urllib.request.build_opener(cookies, NoRedirect)

    def csrf_token(self, page):
        """CSRF token from a rendered page (hidden form field or <meta name="csrf-token">), if the app uses one."""
        _, body, _, _ = self.req("GET", page)
        m = re.search(rb'name="csrf[_-]token"\s+(?:value|content)="([^"]+)"', body)
        return m.group(1).decode() if m else None

    def req(self, method, path, data=None, json_body=None, follow=True, csrf_from=None):
        url = path if path.startswith("http") else self.base + path
        headers, body = {}, None
        token = self.csrf_token(csrf_from) if csrf_from else None
        if json_body is not None:
            body, headers = json.dumps(json_body).encode(), {"Content-Type": "application/json"}
            if token:
                headers["X-CSRFToken"] = token
        elif data is not None:
            if token:
                data = dict(data, csrf_token=token)
            body = urllib.parse.urlencode(data, doseq=True).encode()
        r = urllib.request.Request(url, data=body, headers=headers, method=method)
        opener = self.follow if follow else self.nofollow
        try:
            resp = opener.open(r, timeout=120)
            return resp.status, resp.read(), resp.headers, resp.geturl()
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers, url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--db")
    ap.add_argument("--keep-user", action="store_true")
    args = ap.parse_args()
    c = Client(args.base)

    s, body, _, _ = c.req("GET", "/login")
    record("GET /login == 200", s == 200 and b"<form" in body, f"status={s}")

    s, _, h, _ = c.req("GET", "/", follow=False)
    record("anonymous GET / redirects to login", s == 302 and "/login" in h.get("Location", ""), f"status={s}")

    s, body, _, _ = c.req("POST", "/sign-up", data={
        "email": EMAIL, "firstName": "Live", "lastName": "Check", "phoneNum": "0123456789",
        "address": "1 Test Street", "github": "", "instagram": "", "facebook": "", "linkedin": "", "x": "",
        "password1": PASSWORD, "password2": PASSWORD}, csrf_from="/sign-up")
    record("sign up", s == 200 and b"success" in body.lower(), f"status={s} body={body[:80]!r}")

    c.req("GET", "/logout")
    s, body, _, url = c.req("POST", "/login", data={"email": EMAIL, "password": PASSWORD}, csrf_from="/login")
    record("login", s == 200 and "/login" not in url, f"status={s} url={url}")

    s, body, _, _ = c.req("POST", "/login", data={"email": EMAIL, "password": "wrong-password"}, csrf_from="/login")
    record("wrong password is rejected (stays on login)", b"Incorrect" in body or b"incorrect" in body)

    s, body, _, _ = c.req("GET", "/")
    record("GET / dashboard == 200", s == 200 and b"Traceback" not in body, f"status={s} bytes={len(body)}")

    s, body, _, _ = c.req("GET", "/details")
    record("GET /details == 200", s == 200)

    s, body, _, _ = c.req("POST", "/details", data={
        "fieldOfStudy": "Computer Science", "quali": "Bachelor", "location": "Kuala Lumpur",
        "yearsOfExp": "2", "employmentType": "Full time",
        "skills": ["python", "sql"], "dataSubclass": [""], "dataRole": [""]}, csrf_from="/details")
    record("POST /details saves preferences", s == 200, f"status={s}")

    s, body, _, _ = c.req("GET", "/show_details")
    try:
        prefs = json.loads(body)
        record("/show_details returns saved skills", s == 200 and "python" in prefs[0]["skills"])
    except Exception as e:
        record("/show_details returns saved skills", False, repr(e))

    s, body, _, _ = c.req("POST", "/chat", json_body={"message": "hello"}, csrf_from="/profile")
    record("POST /chat == 503 (no key configured)", s == 503, f"status={s}")

    s, body, _, _ = c.req("GET", "/maps")
    record("GET /maps shows 'map data missing' or a map", s == 200, f"status={s}")

    # Crawl everything reachable
    seen, queue, bad = {}, ["/", "/recommendation_page", "/profile", "/updateDetails", "/chart", "/keywordVisualize",
                            "/associateKeyword", "/Cmaps", "/search?query=a", "/dropdown?query=a"], []
    host = urllib.parse.urlparse(args.base).netloc
    skip = ("/logout", "/chat")
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        s, body, hdrs, _ = c.req("GET", path)
        seen[path] = s
        text = body.decode("utf-8", "replace")
        ctype = hdrs.get("Content-Type", "")
        if s >= 400 or (ctype.startswith("text/html") and ("Traceback (most recent call last)" in text or "Internal Server Error" in text)):
            bad.append((path, s))
        if s == 200 and ctype.startswith("text/html"):
            p = Links()
            p.feed(text)
            for tag, ref in p.found:
                u = urllib.parse.urlparse(urllib.parse.urljoin(args.base + path, ref))
                if u.scheme not in ("http", "https") or u.netloc != host or not u.path:
                    continue
                if u.path in skip or ref.startswith("#"):
                    continue
                full = u.path + ("?" + u.query if u.query else "")
                if tag == "form":
                    continue
                if full not in seen:
                    queue.append(full)
    record(f"crawl: {len(seen)} internal URLs fetched", not bad,
           "" if not bad else "broken: " + ", ".join(f"{p} [{s}]" for p, s in bad[:15]))
    pages = [p for p in seen if not p.startswith("/static")]
    print(f"        pages crawled: {len(pages)}, static assets: {len(seen) - len(pages)}")

    s, _, h, _ = c.req("GET", "/logout", follow=False)
    record("logout redirects to login", s == 302, f"status={s}")
    s, _, h, _ = c.req("GET", "/", follow=False)
    record("after logout, / requires login again", s == 302)

    if args.db and not args.keep_user:
        con = sqlite3.connect(args.db)
        uid = con.execute("select id from user where email=?", (EMAIL,)).fetchone()
        if uid:
            con.execute("delete from user_details where user_id=?", (uid[0],))
            con.execute("delete from user where id=?", (uid[0],))
            con.commit()
        con.close()
        print(f"        removed throwaway user {EMAIL}")

    failed = [n for n, ok in results if not ok]
    print(f"\nSUMMARY: {len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
