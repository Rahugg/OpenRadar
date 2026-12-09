"""Exercise saved Telegram pairing and polling recovery in a recreated container."""

import json
import os
import sqlite3
from pathlib import Path

from radar.bot_setup import load_pairing
from radar.credentials import read_secret_file
from radar.delivery import run_telegram_bot
from radar.governor import RunLock
from radar.app import Application


DATA = Path(os.environ["RADAR_DATA_DIR"])
TOKEN = "123456:SYNTHETIC_ci_token_ABCDEFGHIJKLMNOP"
CHAT_ID = "12345"
PAIRING = DATA / "telegram-pairing.json"
TOKEN_FILE = DATA / "telegram.token"
DATABASE = DATA / "radar.sqlite3"


def _write_private(path: Path, value: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(value)


first_start = not PAIRING.exists() and not TOKEN_FILE.exists()
if first_start:
    _write_private(TOKEN_FILE, TOKEN + "\n")
    _write_private(
        PAIRING,
        json.dumps({"chat_id": CHAT_ID, "user_id": CHAT_ID, "bot_id": TOKEN.split(":", 1)[0]}) + "\n",
    )

pairing = load_pairing(DATA)
saved_token = read_secret_file(TOKEN_FILE)
assert pairing == {"chat_id": CHAT_ID, "user_id": CHAT_ID, "bot_id": TOKEN.split(":", 1)[0]}
assert saved_token == TOKEN

row = None
if DATABASE.exists():
    with sqlite3.connect(DATABASE) as con:
        has_poll_state = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_poll_state'"
        ).fetchone()
        row = (
            con.execute(
                "SELECT offset FROM telegram_poll_state WHERE bot=?", (TOKEN.split(":", 1)[0],)
            ).fetchone()
            if has_poll_state
            else None
        )
expected_offset = 0 if row is None else row[0]
assert expected_offset == (0 if first_start else 42), expected_offset


def fake_telegram_transport(url: str, payload: dict, timeout: float = 25):
    method = url.rsplit("/", 1)[-1]
    if method == "getUpdates":
        assert payload["offset"] == expected_offset, payload
        updates = []
        if first_start:
            updates = [
                {
                    "update_id": 41,
                    "message": {
                        "text": "/doctor",
                        "from": {"id": int(CHAT_ID)},
                        "chat": {"id": int(CHAT_ID), "type": "private"},
                    },
                }
            ]
        body = {"ok": True, "result": updates}
    else:
        body = {"ok": True, "result": {"message_id": 1}}
    return 200, json.dumps(body).encode("utf-8")


with Application(DATA) as app, RunLock(DATA / "bot.lock"):
    run_telegram_bot(
        app,
        token=saved_token,
        allowed_chat_id=CHAT_ID,
        allowed_user_id=CHAT_ID,
        transport=fake_telegram_transport,
        max_polls=1,
        poll_timeout=1,
        sleep=lambda _: None,
    )

with sqlite3.connect(DATABASE) as con:
    offset = con.execute(
        "SELECT offset FROM telegram_poll_state WHERE bot=?", (TOKEN.split(":", 1)[0],)
    ).fetchone()
assert offset is not None and offset[0] == 42, offset

print("Synthetic Telegram pairing and poll cursor survived container recreation.")
