"""What the app stores need: installable app, push notifications, reports,
moderation, account deletion, privacy and terms.
Run from the project folder:  python seed.py && python tests/test_store.py
AI citation: written with the help of Claude (Anthropic)."""
import json, os, sys, time, types
os.environ.pop("BETA", None)
os.environ["VAPID_PUBLIC_KEY"] = "BPublicKeyForTests"
os.environ["VAPID_PRIVATE_KEY"] = "private-key-for-tests"
os.environ["ADMIN_EMAILS"] = "demo@college.harvard.edu"
sys.path.insert(0, os.getcwd())

sent = []   # pushes "delivered" by the fake push service
fake = types.ModuleType("pywebpush")
class WebPushException(Exception):
    response = None
fake.WebPushException = WebPushException
fake.webpush = lambda subscription_info, data, **kw: sent.append((subscription_info["endpoint"], json.loads(data)))
sys.modules["pywebpush"] = fake

import app as A
db = A.db.demo


def check(cond, msg):
    if not cond:
        print("FAIL:", msg); sys.exit(1)


def uid(email):
    return db.execute("SELECT id FROM users WHERE email = ?", email)[0]["id"]


def login(email):
    c = A.app.test_client()
    check(c.post("/login", data={"email": email, "password": "crimson123"}).status_code == 302, f"login {email}")
    return c


anon = A.app.test_client()
r = anon.get("/sw.js"); check(r.status_code == 200 and b"showNotification" in r.data and r.headers["Service-Worker-Allowed"] == "/", "service worker")
r = anon.get("/static/manifest.webmanifest"); check(r.status_code == 200 and json.loads(r.data)["display"] == "standalone", "manifest")
for icon in ["icon-192", "icon-512", "icon-maskable-512", "apple-touch-icon"]:
    check(anon.get(f"/static/icons/{icon}.png").status_code == 200, icon)
page = anon.get("/").data
check(b'rel="manifest"' in page and b"/static/pwa.js" in page and b'data-signed-in="0"' in page, "install tags on every page")
check(b"Not affiliated with Harvard University" in page and b"/privacy" in page, "landing footer")
check(b"Privacy policy" in anon.get("/privacy").data and b"Terms of use" in anon.get("/terms").data, "privacy and terms pages")
check(anon.get("/push/key").get_json()["key"] == "BPublicKeyForTests", "push key")

# Push: Alex subscribes; demo's like and message reach Alex's phone
demo = A.app.test_client(); demo.post("/demo")
alex = login("alex.chen@college.harvard.edu")
check(alex.post("/push/subscribe", json={"endpoint": "https://push.example/alex", "keys": {"p256dh": "k", "auth": "a"}}).get_json()["ok"], "subscribe")
check(alex.post("/push/subscribe", json={"endpoint": "http://bad", "keys": {}}).status_code == 400, "bad subscription refused")
demo.post("/admire", data={"recipient_id": uid("alex.chen@college.harvard.edu")})
time.sleep(0.5)
check(any(e == "https://push.example/alex" and "match" in d["body"].lower() for e, d in sent), f"match pushed to Alex: {sent}")

# A secret admirer messages: the push and the report never reveal them
demo_id = uid("demo@college.harvard.edu"); ryan_id = uid("ryan.kim@college.harvard.edu")
chat = db.execute("SELECT id FROM notes WHERE sender_id = ? AND recipient_id = ? AND kind = 'like'", ryan_id, demo_id)[0]["id"]
demo.post("/push/subscribe", json={"endpoint": "https://push.example/demo", "keys": {"p256dh": "k", "auth": "a"}})
ryan = login("ryan.kim@college.harvard.edu")
sent.clear(); ryan.post(f"/chat/{chat}", data={"kind": "text", "body": "hey :)"}); time.sleep(0.5)
check(sent and sent[0][1]["title"] == "Your secret admirer" and sent[0][1]["body"] == "hey :)", f"anonymous message push: {sent}")
page = demo.get(f"/report/chat/{chat}").data.decode()
check("this secret admirer" in page and "Ryan" not in page, "report form keeps the admirer secret")
r = demo.post(f"/report/chat/{chat}", data={"reason": "harassment", "details": "rude", "block": "on"})
check(r.status_code == 302, "report sent")
report = db.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 1")[0]
check(report["reported_id"] == ryan_id and report["reason"] == "harassment", "report stored with the real person")
check(db.execute("SELECT blocked FROM notes WHERE id = ?", chat)[0]["blocked"] == 1, "reporting also blocked them")
check(demo.get(f"/report/user/{uid('owen.fischer@college.harvard.edu')}").status_code == 200, "report from a profile")

# Moderation
check(alex.get("/admin/reports").status_code == 404, "non-moderators can't see reports")
check(b"Ryan Kim" in demo.get("/admin/reports").data and b"Review reports" in demo.get("/settings").data, "moderator sees reports")
r = demo.post("/admin/reports", data={"id": report["id"], "action": "remove"})
check(r.status_code == 302 and not db.execute("SELECT 1 FROM users WHERE id = ?", ryan_id), "moderator deleted the account")
check(db.execute("SELECT status FROM reports WHERE id = ?", report["id"])[0]["status"] == "removed", "report kept on record")

# Deleting your own account
priya = login("priya.shah@college.harvard.edu"); priya_id = uid("priya.shah@college.harvard.edu")
photo = db.execute("SELECT photo FROM users WHERE id = ?", priya_id)[0]["photo"]
check(priya.post("/settings/delete", data={"confirm": "nope"}).status_code == 400, "must type DELETE")
r = priya.post("/settings/delete", data={"confirm": "DELETE"}); check(r.status_code == 302, "deleted")
check(not db.execute("SELECT 1 FROM users WHERE id = ?", priya_id), "user row gone")
for table, column in [("notes", "sender_id"), ("notes", "recipient_id"), ("messages", "sender_id"), ("answers", "user_id"),
                      ("notifications", "actor_id"), ("spotify_accounts", "user_id")]:
    check(not db.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", priya_id), f"nothing left in {table}")
check(not os.path.exists(os.path.join(A.DEMO_UPLOADS, photo)), "photo file deleted")
check(A.app.test_client().post("/login", data={"email": "priya.shah@college.harvard.edu", "password": "crimson123"}).status_code == 403, "can't log in")
check(demo.get("/roster").status_code == 200 and demo.get("/").status_code in (200, 302), "others' pages still work")
print("STORE PASSED")
