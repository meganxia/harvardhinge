"""Normal mode (no BETA): one world, as in the CS50 demo.
Run from the project folder:  python seed.py && python tests/test_normal.py
AI citation: written with the help of Claude (Anthropic)."""
import os, re, sys
os.environ.pop("BETA", None)
sys.path.insert(0, os.getcwd())
import app as A


def check(cond, msg):
    if not cond:
        print("FAIL:", msg); sys.exit(1)


check(not A.BETA and A.world() == "demo", "one world")
c = A.app.test_client()
check(c.get("/register").status_code == 200, "email sign-up page works")
check(b"/register" in c.get("/login").data, "Create an account link")
r = c.post("/demo"); check(r.status_code == 302, "demo login")
check(b"You have 1 like left today" in c.get("/").data, "intro")
check(b"You liked each other!" in c.get("/recap").data, "match screen")
b = c.get("/search").data.decode(); check("Everyone" in b and "/photo/" in b, "Huzz Hunter")
photo = re.search(r'src="(/photo/\d+\?v=[0-9a-f]+&amp;sm=1)"', b).group(1).replace("&amp;", "&")
check(c.get(photo).status_code == 200, "photo thumbnail")
# Crawl every linked page as the demo: nothing may crash.
seen, todo, bad = set(), ["/", "/search", "/roster", "/huzz", "/me", "/activity", "/settings"], []
while todo and len(seen) < 150:
    p = todo.pop(0)
    if p in seen or re.search(r"logout|/static|/photo|/voice|connect|\.ics|/demo|/auth/|/settings/delete", p):
        continue
    seen.add(p); r = c.get(p)
    if r.status_code >= 500:
        bad.append(p)
    todo += [h for h in re.findall(r'href="(/[^"#]*)"', r.data.decode(errors="ignore")) if h not in seen]
check(not bad, f"500s: {bad}")
n = A.app.test_client()
r = n.post("/register", data={"name": "New Person", "email": "new.person@college.harvard.edu",
                              "password": "longpassword1", "confirmation": "longpassword1"})
check(r.status_code == 302 and "/setup" in r.headers["Location"], f"register {r.status_code}")
print(f"NORMAL PASSED ({len(seen)} pages crawled)")
