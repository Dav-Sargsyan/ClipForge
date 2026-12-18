"""The user's own Telegram bot: finished clips come to the chat with buttons, a link to a stream sent to the bot
goes to the queue.

The token is in publish_keys.json and never goes to the page. The bot obeys one chat only: the one that sent the
code shown in the program. Messages are taken by long polling, so nothing has to be open to the internet."""
import json
import re
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import requests

from . import paths, publish
from .log import log, log_exc

FILE = paths.DATA / "telegram.json"      # what the buttons under the sent clips belong to
API = "https://api.telegram.org/bot"
LIMIT = 49 * 2 ** 20                     # a bot may send files up to 50 MB


class TgError(Exception):
    pass


def call(token, method, data=None, files=None, timeout=30):
    try:
        r = requests.post(f"{API}{token}/{method}", data=data, files=files, timeout=timeout)
        d = r.json()
    except (requests.RequestException, ValueError) as e:
        raise TgError("Телеграм не отвечает: " + str(e).replace(token, "…")) from None
    if not d.get("ok"):
        if d.get("error_code") in (401, 404):
            raise TgError("Токен не подошёл: скопируй его у @BotFather целиком")
        raise TgError("Телеграм: " + str(d.get("description") or "ошибка"))
    return d["result"]


def fit(file, settings=None):
    """The file itself, or a smaller copy that a bot is allowed to send."""
    p = Path(file)
    if p.stat().st_size <= LIMIT:
        return p, False
    from . import sources
    dur = sources.probe_local(p, settings)[0] or 60
    rate = int(LIMIT * 8 * 0.93 / dur / 1000) - 128
    out = Path(tempfile.gettempdir()) / f"clipforge_tg_{p.stem[:40]}.mp4"
    subprocess.run([paths.ffmpeg(settings), "-v", "error", "-y", "-i", str(p), "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{rate}k",
                    "-maxrate", f"{rate}k", "-bufsize", f"{rate * 2}k", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)],
                   check=True, creationflags=0x08000000)
    return out, True


class Bot:
    """`act(action, folder, clip_id)` does what a button says and returns the answer ("publish" | "plan" | "delete"),
    `link(text)` takes a stream into the queue, `status()` tells what is going on."""

    def __init__(self, act, link, status, settings=dict, thread=True):
        self.act, self.link, self.status, self.settings = act, link, status, settings
        self.code = ""
        self.error = ""
        self.offset = 0
        self.lock = threading.Lock()
        self.wake = threading.Event()
        try:
            self.items = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = {}
        if thread:
            threading.Thread(target=self._loop, daemon=True).start()

    # for the page
    def view(self):
        k = publish.keys()
        return {"token": bool(k.get("tg_token")), "bot": k.get("tg_bot") or "", "chat": k.get("tg_name") or "",
                "connected": bool(k.get("tg_token") and k.get("tg_chat")), "code": self.code, "error": self.error}

    def connect(self, token):
        token = (token or "").strip()
        if not re.fullmatch(r"\d{5,}:[\w-]{30,}", token):
            raise TgError("Это не похоже на токен: он выглядит как 123456789:AAF…")
        me = call(token, "getMe")
        self.code = f"{secrets.randbelow(900000) + 100000}"
        self.error, self.offset = "", 0
        publish.save_keys(tg_token=token, tg_bot=me.get("username"), tg_chat=None, tg_name=None)
        self.wake.set()
        return self.view()

    def disconnect(self):
        publish.save_keys(tg_token=None, tg_bot=None, tg_chat=None, tg_name=None)
        self.code = self.error = ""
        return self.view()

    # sending
    def send(self, text, **kw):
        k = publish.keys()
        if k.get("tg_token") and k.get("tg_chat"):
            return call(k["tg_token"], "sendMessage", dict(chat_id=k["tg_chat"], text=text[:4000], disable_web_page_preview="true", **kw))

    def send_clip(self, folder, c):
        k = publish.keys()
        if not (k.get("tg_token") and k.get("tg_chat")):
            raise TgError("Телеграм не подключён")
        sid = secrets.token_hex(5)
        file, tmp = fit(c["file"], self.settings())
        try:
            why = "\n".join(str(r) for r in (c.get("reasons") or [])[:3])
            with open(file, "rb") as f:
                call(k["tg_token"], "sendVideo", {"chat_id": k["tg_chat"], "caption": f"{c.get('title') or 'Клип'}\n\n{why}".strip()[:1000],
                                                  "supports_streaming": "true", "width": 1080, "height": 1920,
                                                  "reply_markup": json.dumps(self._keys(sid))},
                     files={"video": (Path(c["file"]).name, f, "video/mp4")}, timeout=600)
        finally:
            if tmp:
                file.unlink(missing_ok=True)
        with self.lock:
            self.items[sid] = [str(folder), c["id"]]
            self.items = dict(list(self.items.items())[-400:])
            FILE.write_text(json.dumps(self.items, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def _keys(sid, sure=False):
        if sure:
            return {"inline_keyboard": [[{"text": "Да, удалить", "callback_data": "delete:" + sid},
                                         {"text": "Не надо", "callback_data": "back:" + sid}]]}
        return {"inline_keyboard": [[{"text": "Опубликовать", "callback_data": "publish:" + sid},
                                     {"text": "По плану", "callback_data": "plan:" + sid}],
                                    [{"text": "Удалить", "callback_data": "sure:" + sid}]]}

    # receiving
    def handle(self, u, token):
        """One update from Telegram."""
        k = publish.keys()
        m, q = u.get("message"), u.get("callback_query")
        if q:
            chat = (q.get("message") or {}).get("chat", {}).get("id")
            if str(chat) != str(k.get("tg_chat")):
                return
            what, _, sid = str(q.get("data") or "").partition(":")
            item, mark = self.items.get(sid), None
            if not item:
                text = "Этот клип я уже не помню: открой его в программе"
            elif what in ("sure", "back"):
                text, mark = "", self._keys(sid, what == "sure")
            elif what in ("publish", "plan", "delete"):
                try:
                    text = self.act(what, *item)
                    mark = {"inline_keyboard": []}
                except Exception as e:
                    text = str(e) or "Не получилось"
            else:
                return
            call(token, "answerCallbackQuery", {"callback_query_id": q["id"], "text": text[:190]})
            if mark is not None:
                call(token, "editMessageReplyMarkup", {"chat_id": chat, "message_id": q["message"]["message_id"],
                                                       "reply_markup": json.dumps(mark)})
            return
        if not m or (m.get("chat") or {}).get("type") != "private":
            return
        chat, text = m["chat"], (m.get("text") or "").strip()
        if not k.get("tg_chat"):
            if self.code and secrets.compare_digest(re.sub(r"\D", "", text) or "-", self.code):
                name = chat.get("username") or chat.get("first_name") or "чат"
                publish.save_keys(tg_chat=chat["id"], tg_name=name)
                self.code = ""
                self.send("Готово, я подключён к ClipForge.\n\nСюда придут готовые клипы. Пришли ссылку на стрим, и я поставлю его в очередь.\n"
                          "/status: что сейчас делается")
            else:
                call(token, "sendMessage", {"chat_id": chat["id"], "text": "Пришли код, который показывает программа ClipForge."})
            return
        if str(chat["id"]) != str(k["tg_chat"]):
            return
        url = re.search(r"(https?://)?(www\.|m\.)?(twitch\.tv|kick\.com|youtube\.com|youtu\.be|vk\.com|vkvideo\.ru)/\S+", text)
        if url:
            try:
                self.send(self.link(url.group(0)))
            except Exception as e:
                self.send(str(e) or "Не получилось")
        elif text.startswith(("/status", "/queue")):
            self.send(self.status())
        else:
            self.send("Пришли ссылку на стрим или видео.\n/status: что сейчас делается")

    def _loop(self):
        while True:
            token = publish.keys().get("tg_token")
            if not token:
                self.wake.wait(30)
                self.wake.clear()
                continue
            try:
                ups = call(token, "getUpdates", {"offset": self.offset, "timeout": 25,
                                                 "allowed_updates": '["message","callback_query"]'}, timeout=40)
                self.error = ""
            except TgError as e:
                if str(e) != self.error:
                    log(f"telegram: {e}")
                self.error = str(e)
                self.wake.wait(15)
                self.wake.clear()
                continue
            for u in ups:
                self.offset = u["update_id"] + 1
                try:
                    self.handle(u, token)
                except Exception:
                    log_exc("telegram")
