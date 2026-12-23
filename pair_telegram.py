"""Interactive, local-only enrollment. No credential is echoed or logged."""

from getpass import getpass
import secrets, time, webbrowser, re, sys
from dotenv import set_key
from ledger import telegram
from safety import ROOT


def enroll():
    if not sys.stdin.isatty():
        raise ValueError()
    print(
        "Use a dedicated Telegram bot. In verified @BotFather send /newbot, choose a name and username. Do not share the token in chat."
    )
    webbrowser.open("https://t.me/BotFather")
    token = getpass("Paste the token here (hidden): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise ValueError()
    user = telegram(token, "getMe", {})["username"]
    nonce = secrets.token_urlsafe(24)
    url = "https://t.me/" + user + "?start=" + nonce
    webbrowser.open(url)
    print(
        "In your private chat with @"
        + user
        + " press Start. Waiting up to three minutes."
    )
    start = time.monotonic()
    offset = 0
    while time.monotonic() - start < 180:
        for event in telegram(token, "getUpdates", {"offset": offset, "timeout": 3}):
            offset = event["update_id"] + 1
            msg = event.get("message", {})
            chat = msg.get("chat", {})
            if (
                chat.get("type") != "private"
                or msg.get("text") != "/start " + nonce
                or chat["id"] != msg["from"]["id"]
            ):
                continue
            telegram(
                token,
                "sendMessage",
                {
                    "chat_id": chat["id"],
                    "text": "Trading_jarvis • Personal alerts paired. No order was sent.",
                },
            )
            set_key(str(ROOT / ".env"), "TELEGRAM_BOT_TOKEN", token)
            set_key(str(ROOT / ".env"), "TELEGRAM_CHAT_ID", str(chat["id"]))
            print("Paired. Restart Trading_jarvis to load alerts.")
            return
    print("No private confirmation received. Nothing saved.")


if __name__ == "__main__":
    try:
        enroll()
    except Exception:
        print(
            "Pairing failed. Check the dedicated bot token and network. No token printed."
        )
        sys.exit(1)
