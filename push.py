"""Push notifications that arrive even when Harvard Hinge is closed.

When someone turns on notifications, their browser (or the installed app on
their phone) gives us a "subscription": an address at their browser's push
service plus two keys. We store it in push_subscriptions, and send() posts
an encrypted message there, which static/sw.js shows as a notification.

Sending needs a VAPID key pair (it proves the pushes come from us). Make one
with `python push.py` and set VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY (and
optionally VAPID_SUBJECT, a mailto: or https: address for push services to
contact). Without them, pushes are simply skipped and notifications only
appear while the site is open, as before.

AI citation: written with the help of Claude (Anthropic).
"""

import base64
import json
import os
import threading


def public_key():
    return os.environ.get("VAPID_PUBLIC_KEY")


def is_configured():
    return bool(os.environ.get("VAPID_PUBLIC_KEY") and os.environ.get("VAPID_PRIVATE_KEY"))


def send(sql, user_ids, title, body, url="/"):
    """Push a notification to every device user_ids turned notifications on
    for. sql is that world's database. Runs in the background, so the page
    that caused it never waits for push services."""
    if not is_configured():
        return
    if isinstance(user_ids, int):
        user_ids = [user_ids]
    if not user_ids:
        return
    subscriptions = sql.execute("SELECT * FROM push_subscriptions WHERE user_id IN (?)", list(user_ids))
    if not subscriptions:
        return
    payload = json.dumps({"title": title, "body": body, "url": url})

    def deliver():
        from pywebpush import WebPushException, webpush
        for sub in subscriptions:
            try:
                webpush(
                    subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                    data=payload, ttl=24 * 60 * 60,
                    vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                    vapid_claims={"sub": os.environ.get("VAPID_SUBJECT", "https://harvardhinge.com")},
                )
            except WebPushException as error:
                # 404/410: the person turned notifications off or uninstalled; forget it.
                if error.response is not None and error.response.status_code in (404, 410):
                    sql.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", sub["endpoint"])
            except Exception:
                pass   # a push that fails just doesn't arrive; the app still shows it when opened

    threading.Thread(target=deliver, daemon=True).start()


def generate_keys():
    """Print a new VAPID key pair to put in the environment."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    def b64(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    private = key.private_numbers().private_value.to_bytes(32, "big")
    print(f"VAPID_PUBLIC_KEY={b64(public)}")
    print(f"VAPID_PRIVATE_KEY={b64(private)}")


if __name__ == "__main__":
    generate_keys()
