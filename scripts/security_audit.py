"""ResumeAI security audit. Read-only except for two TEMPORARY test accounts
that it creates and then deletes.   Run from the project root:

    python scripts/security_audit.py http://localhost:8080
    python scripts/security_audit.py https://yoursite.com

Needs the server running in APP_MODE=production. Exit code 1 if anything FAILS.
"""
import json, os, re, secrets, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
import requests
from backend.security import config  # noqa: F401  (loads .env)

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/")
H = {"X-Requested-With": "resumeai"}
results = {"PASS": 0, "FAIL": 0, "WARN": 0}


def check(ok, name, detail="", warn=False):
    tag = "PASS" if ok else ("WARN" if warn else "FAIL")
    results[tag] += 1
    print(f"[{tag}] {name}" + (f"  -> {detail}" if detail and not ok else ""))


def env(name):
    return os.getenv(name, "").strip()


# ------------------------------------------------------------ 1. configuration
print("\n== 1. Configuration")
check(env("APP_MODE").lower() == "production", "APP_MODE=production")
check(len(env("SESSION_SECRET")) >= 32, "SESSION_SECRET is set and long (>=32)")
try:
    from cryptography.fernet import Fernet
    Fernet(env("KEY_ENCRYPTION_SECRET").encode()); ok = True
except Exception:
    ok = False
check(ok, "KEY_ENCRYPTION_SECRET is a valid Fernet key")
check(env("SESSION_SECRET") != env("KEY_ENCRYPTION_SECRET"), "the two secrets are different")
check(not env("LOCAL_ALLOW_ANY_EMAIL"), "LOCAL_ALLOW_ANY_EMAIL is removed")
check(not env("GOOGLE_API_KEY") and not env("META_API_KEY"),
      "no shared AI keys in .env (each user brings their own)",
      "remove GOOGLE_API_KEY / META_API_KEY from .env on the live server", warn=True)
check(env("COOKIE_SECURE").lower() != "false" or "localhost" in BASE or "127.0.0.1" in BASE,
      "COOKIE_SECURE is not disabled on a public site")
check(BASE.startswith("https://") or "localhost" in BASE or "127.0.0.1" in BASE,
      "site is served over HTTPS")
gi = ROOT / ".gitignore"
text = gi.read_text() if gi.exists() else ""
for item in (".env", "data", "assets", "generated", ".local_accounts.json"):
    check(item in text, f".gitignore covers {item}", "add it so private files are never committed", warn=True)
if os.name == "posix" and (ROOT / ".env").exists():
    mode = (ROOT / ".env").stat().st_mode & 0o077
    check(mode == 0, ".env is not readable by other users", "run: chmod 600 .env", warn=True)

# ----------------------------------------------------------------- 2. database
print("\n== 2. Database contents")
db = None
if env("DATABASE_URL"):
    from backend.storage import db
    with db._get_pool().connection() as c:
        docs = c.execute("SELECT user_email, doc_key, data FROM user_documents").fetchall()
        photos = c.execute("SELECT user_email, data FROM user_photos").fetchall()
        secrets_ = c.execute("SELECT user_email, ciphertext FROM user_secrets").fetchall()
        try:
            creds = c.execute("SELECT email, password_hash FROM user_credentials").fetchall()
        except Exception:
            creds = []
    check(all(isinstance(d, dict) and d.get("_enc") == 1 for _, _, d in docs),
          f"all {len(docs)} documents are encrypted",
          "run: python scripts/encrypt_existing.py")
    check(all(bytes(p).startswith(db.PHOTO_MAGIC) for _, p in photos),
          f"all {len(photos)} photos are encrypted")
    check(all(bytes(s).startswith(b"gAAAA") for _, s in secrets_),
          f"all {len(secrets_)} saved API-key rows are encrypted")
    check(all(h.startswith("scrypt$") for _, h in creds),
          f"all {len(creds)} passwords are salted scrypt hashes (no plain text)")
    # every document must decrypt with the current secret
    bad = 0
    for e, k, d in docs:
        try: db._open(e, d)
        except Exception: bad += 1
    check(bad == 0, "every document decrypts with the current KEY_ENCRYPTION_SECRET")
    # plaintext leak scan: personal strings from local JSON must not be in the raw dump
    needles = set()
    for f in ("contact", "profile"):
        p = ROOT / "data" / "personal" / f"{f}.json"
        if p.exists():
            for v in json.loads(p.read_text(encoding="utf-8")).values():
                if isinstance(v, str) and len(v) >= 6:
                    needles.add(v)
    raw = " ".join(json.dumps(d) for _, _, d in docs)
    leaked = [n for n in needles if n in raw]
    check(not leaked, f"no personal values from your JSON files appear in the database ({len(needles)} checked)",
          f"{len(leaked)} found in plain text")
else:
    check(False, "DATABASE_URL is set (database checks skipped)")

# ------------------------------------------------------------- 3. live server
print(f"\n== 3. Live server  {BASE}")
try:
    r = requests.get(BASE + "/auth/config", timeout=15)
    check(r.status_code == 200 and r.json().get("mode") == "production", "server runs in production mode")
except Exception as e:
    print("Cannot reach the server:", e); sys.exit(2)

anon = requests.Session()
for method, path in [("get", "/personal/"), ("get", "/projects/"), ("get", "/skills/"),
                     ("get", "/contact/"), ("get", "/summary/"), ("get", "/education/"),
                     ("get", "/experience/"), ("get", "/certifications/"), ("get", "/achievements/"),
                     ("get", "/keys"), ("get", "/ai/providers"), ("get", "/personal/photo"),
                     ("put", "/personal/"), ("post", "/projects/"), ("post", "/generate"),
                     ("get", "/generated/pdf/resume.pdf"), ("get", "/auth/me")]:
    r = getattr(anon, method)(BASE + path, headers=H, json={} if method != "get" else None, timeout=15)
    check(r.status_code == 401, f"{method.upper():4} {path} refuses anonymous access", f"got {r.status_code}")
r = anon.post(BASE + "/projects/", json={}, timeout=15)  # no CSRF header
check(r.status_code in (401, 403), "write without the CSRF header is refused", f"got {r.status_code}")
for path in ("/docs", "/openapi.json", "/redoc"):
    r = anon.get(BASE + path, timeout=15)
    check(r.status_code in (404, 405) or "text/html" in r.headers.get("content-type", "") and "swagger" not in r.text.lower(),
          f"API docs not exposed: {path}", f"got {r.status_code}")
for path in ("/generated/../.env", "/generated/%2e%2e/.env", "/..%2f.env", "/.env", "/.git/config", "/data/personal/contact.json"):
    r = anon.get(BASE + path, timeout=15)
    body = r.text[:2000]
    check(r.status_code != 200 or "<!doctype html" in body.lower(),
          f"no file leak at {path}", f"got {r.status_code} with non-HTML content")
hdrs = requests.get(BASE + "/", timeout=15).headers
check(hdrs.get("X-Content-Type-Options", "").lower() == "nosniff", "header X-Content-Type-Options: nosniff", "", warn=True)
check("X-Frame-Options" in hdrs, "header X-Frame-Options (clickjacking)", "", warn=True)
if BASE.startswith("https://"):
    check("Strict-Transport-Security" in hdrs, "header Strict-Transport-Security (HSTS)", "set it on your host/proxy", warn=True)

# ------------------------------------------- 4. two temporary users: isolation
print("\n== 4. Two temporary test accounts (deleted at the end)")
tag = secrets.token_hex(4)
users = [f"audit-a-{tag}@example.com", f"audit-b-{tag}@example.com"]
pw = "Audit-" + secrets.token_urlsafe(12)
sess = []
try:
    for i, email in enumerate(users):
        s = requests.Session()
        r = s.post(BASE + "/auth/register", json={"name": f"Audit {i}", "email": email, "password": pw}, headers=H, timeout=15)
        if r.status_code != 200:
            check(False, "can create a temporary account", f"{r.status_code} {r.text[:120]} (is ALLOW_PASSWORD_SIGNUP=true?)")
            break
        sess.append(s)
        if i == 0:
            sc = r.headers.get("set-cookie", "").lower()
            check("httponly" in sc, "session cookie is HttpOnly (JavaScript cannot steal it)")
            check("samesite" in sc, "session cookie has SameSite")
            check("secure" in sc or not BASE.startswith("https://"), "session cookie is Secure on HTTPS")
    if len(sess) == 2:
        a, b = sess
        secret_title = "SECRET-" + secrets.token_hex(6)
        a.post(BASE + "/projects/", json={"title": secret_title}, headers=H, timeout=15)
        check(secret_title in a.get(BASE + "/projects/", timeout=15).text, "user A can read their own data")
        rb = b.get(BASE + "/projects/", timeout=15)
        check(secret_title not in rb.text and rb.json() == [], "user B can NOT see user A's data")
        check(b.get(BASE + "/personal/", timeout=15).json() == {}, "a new user starts with empty data")
        fake = "AIza" + secrets.token_urlsafe(30).replace("_", "x").replace("-", "y")
        r = a.put(BASE + "/keys/gemini", json={"api_key": fake}, headers=H, timeout=15)
        check(r.status_code == 200 and fake not in r.text, "saving a key never echoes it back")
        check(fake not in a.get(BASE + "/keys", timeout=15).text, "GET /keys never returns the full key")
        check(b.get(BASE + "/keys", timeout=15).json()["providers"]["gemini"]["saved"] is False,
              "user B does not get user A's API key")
        if db:
            with db._get_pool().connection() as c:
                rows = c.execute("SELECT user_email, ciphertext FROM user_secrets WHERE user_email=%s", (users[0],)).fetchall()
                docs_raw = " ".join(str(r_[0]) for r_ in c.execute("SELECT data::text FROM user_documents WHERE user_email=%s", (users[0],)).fetchall())
            check(rows and fake.encode() not in bytes(rows[0][1]), "the saved API key is not readable in the database")
            check(secret_title not in docs_raw, "user A's project title is not readable in the database")
        # brute force throttle
        c_ = requests.Session(); statuses = []
        for _ in range(7):
            statuses.append(c_.post(BASE + "/auth/login", json={"email": users[0], "password": "wrong-password"}, headers=H, timeout=15).status_code)
        check(429 in statuses, "repeated wrong passwords are rate-limited (429)", f"statuses {statuses}")
        # session logout
        a.post(BASE + "/auth/logout", headers=H, timeout=15)
        check(a.get(BASE + "/projects/", timeout=15).status_code == 401, "after logout the session no longer works")
finally:
    if db:
        with db._get_pool().connection() as c:
            for email in users:
                c.execute("DELETE FROM users WHERE email = %s", (email,))
        print("(temporary test accounts deleted)")

print(f"\nRESULT: {results['PASS']} passed, {results['WARN']} warnings, {results['FAIL']} failed")
sys.exit(1 if results["FAIL"] else 0)