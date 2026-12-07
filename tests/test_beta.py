"""Beta mode: real HarvardKey students and the demo in separate worlds.
Run from the project folder:  python seed.py && python tests/test_beta.py /tmp/some-empty-folder
AI citation: written with the help of Claude (Anthropic)."""
import io, os, sqlite3, sys
os.environ["BETA"] = "1"
os.environ["DATA_DIR"] = sys.argv[1]
sys.path.insert(0, os.getcwd())
import app as A
import harvardkey
from questions import MBTI_ITEMS, VALUE_ITEMS

harvardkey.is_configured = lambda: True
people = {}
harvardkey.identify = lambda code, uri: people[code]


def check(cond, msg):
    if not cond:
        print("FAIL:", msg); sys.exit(1)


def harvard_login(code, name, email):
    people[code] = {"name": name, "email": email}
    c = A.app.test_client()
    with c.session_transaction() as s:
        s["harvard_state"] = "st"
    r = c.get(f"/auth/harvard/callback?state=st&code={code}")
    check(r.status_code == 302, f"callback {r.status_code}")
    return c


def sign_up(c, gender, seeking, photo=False):
    data = {"class_year": "2027", "concentration": "Computer Science", "hometown": "Boston, MA",
            "about": "Hi", "intended_job": "Engineer", "politics": "3"}
    data.update({f"show_{field}": "on" for field in A.HIDEABLE})
    if photo:
        data["photo"] = (io.BytesIO(open("portraits/woman-001.jpg", "rb").read()), "me.jpg")
    r = c.post("/setup/profile", data=data, content_type="multipart/form-data"); check(r.status_code == 302, f"profile {r.status_code}")
    r = c.post("/setup/preferences", data={"gender": gender, "seeking": seeking, "height_in": "66", "concentration_area": "any",
                                          "religion": "Agnostic", "religion_importance": "2", "politics_importance": "2"})
    check(r.status_code == 302, f"prefs {r.status_code}")
    data = {f"p{i}": "4" for i in range(len(MBTI_ITEMS))}
    data.update({item["key"]: "3" for item in VALUE_ITEMS}); data["use_mbti"] = "1"
    r = c.post("/setup/personality", data=data); check(r.status_code == 302, f"personality {r.status_code}")
    r = c.post("/welcome"); check(r.status_code == 302, "welcome")


def rows(path, sql, *args):
    return sqlite3.connect(path).execute(sql, args).fetchall()


real = os.path.join(sys.argv[1], "beta.db")
anon = A.app.test_client()
r = anon.get("/register"); check(r.status_code == 302 and "/login" in r.headers["Location"], "email sign-up off")
check(b"/register" not in anon.get("/login").data, "no Create an account link")

ana = harvard_login("a", "Ana Real", "ana.real@college.harvard.edu"); sign_up(ana, "woman", "men", photo=True)
ben = harvard_login("b", "Ben Real", "ben.real@college.harvard.edu"); sign_up(ben, "man", "women")
check(sorted(r[0] for r in rows(real, "SELECT email FROM users")) == ["ana.real@college.harvard.edu", "ben.real@college.harvard.edu"], "only real people in beta.db")
check(not rows("hinge.db", "SELECT 1 FROM users WHERE email LIKE '%.real@%'"), "real people not in demo db")
photo = rows(real, "SELECT photo FROM users WHERE name = 'Ana Real'")[0][0]
check(os.path.exists(os.path.join(sys.argv[1], "beta_uploads", photo)), "real photo on the data disk")
for client, other in ((ana, "Ben Real"), (ben, "Ana Real")):
    client.get("/")
    b = client.get("/search").data.decode()
    check(other in b, f"sees {other}")
    check("Jordan Lee" not in b and "Alex Chen" not in b and "Sam Rivera" not in b, "no fake students")
ana_id = rows(real, "SELECT id FROM users WHERE name = 'Ana Real'")[0][0]
check(ben.get(f"/photo/{ana_id}?sm=1").status_code == 200, "Ana's photo served to Ben")
r = ben.post("/admire", data={"recipient_id": ana_id, "message": "hi"}); check(r.status_code == 302, "like sent")
check(rows(real, "SELECT COUNT(*) FROM notes")[0][0] == 1, "like stored in beta.db")

d = A.app.test_client()
check(d.post("/demo").status_code == 302, "demo login")
b = d.get("/search").data.decode()
check("Ana Real" not in b and "Ben Real" not in b and "Everyone" in b, "demo never sees real students")
p = A.app.test_client()
check(p.post("/login", data={"email": "alex.chen@college.harvard.edu", "password": "crimson123"}).status_code == 302, "fake student login")
d.get("/logout"); d.post("/demo")
check(len(rows(real, "SELECT id FROM users")) == 2 and rows(real, "SELECT COUNT(*) FROM notes")[0][0] == 1, "real data survives demo reset")
check(os.path.exists(os.path.join(sys.argv[1], "beta_uploads", photo)), "real photo survives demo reset")
check("Ben Real" in ana.get("/search").data.decode(), "real user still signed in after demo reset")
print("BETA PASSED")
