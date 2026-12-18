"""Posting clips: YouTube Shorts directly (YouTube Data API v3, the user's own Google Cloud client, OAuth in
the browser) and TikTok / Instagram through Upload-Post (an API key from upload-post.com).

Keys and tokens live in %LOCALAPPDATA%\\ClipForge\\publish_keys.json and never go to the page. A post is
uploaded at once; a later time is set on the platform itself (YouTube publishAt, Upload-Post
scheduled_date), so the program does not need to be open when the clip comes out.

Posts are kept in publish.json: [{id, file, folder, clip_id, title, hold, targets: {platform: {state, url, error,
when}}, created}]; a post with "hold" waits for the user's yes. A thread works through the pending ones; an interrupted upload is retried next start."""
import base64
import hashlib
import json
import random
import secrets
import threading
import time
import uuid
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from . import paths
from .log import log, log_exc

KEYS = paths.DATA / "publish_keys.json"
POSTS = paths.DATA / "publish.json"

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
YT_API = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
UP_API = "https://api.upload-post.com"

PLATFORMS = {"youtube": "YouTube Shorts", "tiktok": "TikTok", "instagram": "Instagram Reels"}
CHUNK = 8 * 2**20


class PublishError(Exception):
    pass


# --- keys ---------------------------------------------------------------------------------------------

_klock = threading.Lock()


def keys():
    try:
        return json.loads(KEYS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_keys(**kw):
    with _klock:
        k = keys()
        for a, b in kw.items():
            if b is None:
                k.pop(a, None)
            else:
                k[a] = b
        KEYS.parent.mkdir(parents=True, exist_ok=True)
        tmp = KEYS.with_suffix(".tmp")
        tmp.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(KEYS)
        return k


def status():
    """What the page may know: which accounts are connected (no keys, no tokens)."""
    k = keys()
    cid = k.get("yt_client_id") or ""
    return {
        "youtube": {"client": bool(cid and k.get("yt_client_secret")), "client_hint": cid[:12] + "…" if cid else "",
                    "connected": bool(k.get("yt_refresh")), "channel": k.get("yt_channel", "")},
        "uploadpost": {"connected": bool(k.get("up_key")), "user": k.get("up_user", ""),
                       "profiles": k.get("up_profiles", []), "plan": k.get("up_plan", ""),
                       "accounts": k.get("up_accounts", {})},
    }


def _hint(r):
    try:
        d = r.json()
        e = d.get("error")
        if isinstance(e, dict):
            return e.get("message") or json.dumps(e)[:200]
        return str(e or d.get("message") or d.get("error_description") or r.text[:200])
    except ValueError:
        return r.text[:200] or f"HTTP {r.status_code}"


# --- YouTube ------------------------------------------------------------------------------------------

def yt_connect(client_id, client_secret, timeout=300, open_browser=webbrowser.open):
    """OAuth for an installed app: the browser asks the user, Google sends the code to a one-off local
    address, the code becomes a refresh token. Returns the channel's name."""
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com") or not client_secret:
        raise PublishError("Нужны Client ID (…apps.googleusercontent.com) и Client secret из Google Cloud")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                got["code"] = q.get("code", [""])[0]
                got["error"] = q.get("error", [""])[0]
            ok = bool(got.get("code"))
            body = ("<h2>Готово, ClipForge подключён к YouTube.</h2><p>Это окно можно закрыть.</p>" if ok else
                    "<h2>Не получилось подключить YouTube.</h2><p>Вернись в ClipForge и попробуй ещё раз.</p>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<html><body style='font-family:sans-serif;padding:40px'>{body}</body></html>".encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    srv.timeout = 1
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = GOOGLE_AUTH + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": YT_SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
        "prompt": "consent", "state": state})
    open_browser(url)
    end = time.time() + timeout
    try:
        while not got and time.time() < end:
            srv.handle_request()
    finally:
        srv.server_close()
    if not got.get("code"):
        raise PublishError("YouTube не подключён: " + (got.get("error") or "не дождался ответа из браузера"))
    r = requests.post(GOOGLE_TOKEN, data={"code": got["code"], "client_id": client_id, "client_secret": client_secret,
                                          "redirect_uri": redirect, "grant_type": "authorization_code",
                                          "code_verifier": verifier}, timeout=30)
    if r.status_code != 200 or "refresh_token" not in r.json():
        raise PublishError("Google не выдал доступ: " + _hint(r))
    tok = r.json()
    save_keys(yt_client_id=client_id, yt_client_secret=client_secret, yt_refresh=tok["refresh_token"],
              yt_access=tok.get("access_token"), yt_expires=time.time() + float(tok.get("expires_in", 3600)) - 60)
    name = ""
    try:
        c = requests.get(YT_API + "/channels", params={"part": "snippet", "mine": "true"},
                         headers={"Authorization": "Bearer " + tok["access_token"]}, timeout=30).json()
        name = ((c.get("items") or [{}])[0].get("snippet") or {}).get("title", "")
    except Exception:
        log_exc("youtube channel")
    save_keys(yt_channel=name or "канал YouTube")
    return name


def yt_disconnect():
    k = keys()
    if k.get("yt_refresh"):
        try:
            requests.post("https://oauth2.googleapis.com/revoke", data={"token": k["yt_refresh"]}, timeout=15)
        except Exception:
            pass
    save_keys(yt_refresh=None, yt_access=None, yt_expires=None, yt_channel=None)


def _yt_token():
    k = keys()
    if not k.get("yt_refresh"):
        raise PublishError("YouTube не подключён: это на странице «Публикация», вкладка «Аккаунты»")
    if k.get("yt_access") and time.time() < float(k.get("yt_expires") or 0):
        return k["yt_access"]
    r = requests.post(GOOGLE_TOKEN, data={"client_id": k["yt_client_id"], "client_secret": k["yt_client_secret"],
                                          "refresh_token": k["yt_refresh"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        if r.status_code in (400, 401):
            save_keys(yt_access=None)
        raise PublishError("YouTube: доступ истёк, подключи заново (" + _hint(r) + ")")
    tok = r.json()
    save_keys(yt_access=tok["access_token"], yt_expires=time.time() + float(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]


def yt_upload(file, title, description, tags=(), privacy="public", publish_at=None, progress=None, cancel=None):
    """Resumable upload. Returns {"id", "url"}."""
    file = Path(file)
    size = file.stat().st_size
    status_ = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at:
        status_.update(privacyStatus="private", publishAt=publish_at)   # YouTube makes it public at that time
    meta = {"snippet": {"title": title[:100], "description": description[:4900],
                        "tags": [t.lstrip("#") for t in tags][:15], "categoryId": "20"},
            "status": status_}
    tok = _yt_token()
    r = requests.post(YT_UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json; charset=UTF-8",
                               "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"},
                      data=json.dumps(meta), timeout=60)
    if r.status_code != 200 or not r.headers.get("Location"):
        raise PublishError("YouTube не принял видео: " + _hint(r))
    where = r.headers["Location"]
    sent, fails = 0, 0
    with open(file, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise PublishError("Остановлено")
            f.seek(sent)
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            try:
                r = requests.put(where, data=chunk, timeout=120,
                                 headers={"Authorization": "Bearer " + tok,
                                          "Content-Range": f"bytes {sent}-{end}/{size}"})
            except requests.RequestException as e:
                r, err = None, str(e)
            if r is not None and r.status_code in (200, 201):
                vid = r.json().get("id")
                if progress:
                    progress(1.0)
                return {"id": vid, "url": f"https://youtube.com/shorts/{vid}"}
            if r is not None and r.status_code == 308:
                rng = r.headers.get("Range")
                sent = int(rng.split("-")[1]) + 1 if rng else 0
                fails = 0
                if progress:
                    progress(sent / size)
                continue
            if r is not None and r.status_code < 500 and r.status_code != 429:
                raise PublishError("YouTube: " + _hint(r))
            fails += 1
            if fails > 6:
                raise PublishError("YouTube: загрузка обрывается (" + (_hint(r) if r is not None else err) + ")")
            time.sleep(min(60, 2 ** fails))
            # where did it stop?
            try:
                q = requests.put(where, headers={"Authorization": "Bearer " + _yt_token(),
                                                 "Content-Range": f"bytes */{size}"}, timeout=60)
                if q.status_code in (200, 201):
                    vid = q.json().get("id")
                    return {"id": vid, "url": f"https://youtube.com/shorts/{vid}"}
                if q.status_code == 308:
                    rng = q.headers.get("Range")
                    sent = int(rng.split("-")[1]) + 1 if rng else 0
            except requests.RequestException:
                pass


# --- Upload-Post (TikTok, Instagram) -----------------------------------------------------------------

def _up_headers(key=None):
    key = key or keys().get("up_key")
    if not key:
        raise PublishError("Upload-Post не подключён: вставь ключ на странице «Публикация», вкладка «Аккаунты»")
    return {"Authorization": "Apikey " + key}


def up_connect(key):
    """Check the key; remember the plan and the profiles (each a set of connected social accounts)."""
    key = (key or "").strip()
    if not key:
        raise PublishError("Вставь API-ключ Upload-Post")
    r = requests.get(UP_API + "/api/uploadposts/me", headers=_up_headers(key), timeout=30)
    if r.status_code != 200 or not r.json().get("success", True):
        raise PublishError("Ключ не подошёл: " + _hint(r))
    plan = r.json().get("plan", "")
    profiles, accounts = [], {}
    try:
        u = requests.get(UP_API + "/api/uploadposts/users", headers=_up_headers(key), timeout=30).json()
        for p in u.get("profiles") or []:
            profiles.append(p.get("username"))
            accounts[p.get("username")] = sorted(k for k, v in (p.get("social_accounts") or {}).items() if v)
    except Exception:
        log_exc("upload-post users")
    user = keys().get("up_user")
    if user not in profiles:
        user = profiles[0] if profiles else ""
    save_keys(up_key=key, up_plan=plan, up_profiles=profiles, up_accounts=accounts, up_user=user)
    return status()["uploadpost"]


def up_disconnect():
    save_keys(up_key=None, up_plan=None, up_profiles=None, up_accounts=None, up_user=None)


def up_upload(file, platforms, title, captions, when=None, cancel=None, idem=None):
    """One request for all the chosen platforms. Returns {platform: {"url"?, "error"?, "job"?}}."""
    k = keys()
    user = k.get("up_user")
    if not user:
        raise PublishError("Upload-Post: нет профиля. Создай профиль и подключи TikTok/Instagram на upload-post.com")
    data = [("user", user), ("title", title[:150])]
    data += [("platform[]", p) for p in platforms]
    if "tiktok" in platforms:
        data.append(("tiktok_title", captions.get("tiktok", title)[:2200]))
    if "instagram" in platforms:
        data += [("instagram_description", captions.get("instagram", title)[:2200]), ("media_type", "REELS")]
    if when:
        data.append(("scheduled_date", when))
    else:
        data.append(("async_upload", "true"))
    headers = dict(_up_headers(), **({"Idempotency-Key": idem} if idem else {}))
    with open(file, "rb") as f:
        r = requests.post(UP_API + "/api/upload", headers=headers, data=data,
                          files={"video": (Path(file).name, f, "video/mp4")}, timeout=900)
    if r.status_code not in (200, 202):
        raise PublishError("Upload-Post: " + _hint(r))
    d = r.json()
    if d.get("success") is False:
        raise PublishError("Upload-Post: " + _hint(r))
    out = {}
    if d.get("job_id"):
        return {p: {"job": d["job_id"], "state": "scheduled"} for p in platforms}
    if d.get("request_id"):
        return _up_wait(d["request_id"], platforms, cancel)
    for p, v in (d.get("results") or {}).items():
        if p in platforms:
            out[p] = {"url": v.get("url")} if v.get("success") else {"error": v.get("error") or v.get("skip_reason")}
    return out


def _up_wait(request_id, platforms, cancel=None, limit=900):
    end = time.time() + limit
    while time.time() < end:
        if cancel is not None and cancel.is_set():
            break
        time.sleep(8)
        try:
            r = requests.get(UP_API + "/api/uploadposts/status", params={"request_id": request_id},
                             headers=_up_headers(), timeout=30)
            d = r.json()
        except (requests.RequestException, ValueError):
            continue
        if d.get("status") in ("completed", "failed"):
            out = {}
            for v in d.get("results") or []:
                p = v.get("platform")
                if p in platforms:
                    out[p] = {"url": v.get("url") or v.get("post_url")} if v.get("success") else \
                        {"error": v.get("message") or "не опубликовано"}
            return out or {p: {"error": d.get("status")} for p in platforms}
    return {p: {"state": "sent", "request": request_id} for p in platforms}


# --- texts --------------------------------------------------------------------------------------------

def texts(c):
    """Title, description and per-platform captions of a clip (from its «О клипе» texts)."""
    p = c.get("publish") or {}
    title = (p.get("title") or c.get("title") or "клип").strip()
    desc = (p.get("description") or "").strip()
    tags = p.get("hashtags") or {}

    def tag_list(k):
        t = tags.get(k) or []
        t = t if isinstance(t, list) else str(t).split()
        return [x if x.startswith("#") else "#" + x for x in t if x]
    yt_tags = tag_list("youtube")
    if "#shorts" not in [t.lower() for t in yt_tags]:
        yt_tags.append("#shorts")
    return {"title": title, "description": desc,
            "youtube": {"title": title[:100], "description": "\n\n".join(x for x in (desc, " ".join(yt_tags)) if x),
                        "tags": yt_tags},
            "tiktok": " ".join([p.get("hook") or title] + tag_list("tiktok")),
            "instagram": "\n\n".join(x for x in (p.get("hook") or title, desc, " ".join(tag_list("instagram"))) if x)}


def slots(n, per_day=4, hour_from=12, hour_to=22, taken=(), now=None, rnd=random):
    """n free posting times (UTC, ISO): per_day places a day, spread evenly between two local hours, a few minutes off
    the round numbers. `taken`: the times (ISO) posts already have."""
    now = (now or datetime.now()).astimezone()
    per_day = max(1, int(per_day))
    a, b = int(hour_from), int(hour_to)
    span = (b - a if b > a else 24 - a + b) * 60 / per_day      # minutes between two places
    busy = [parse(x) for x in taken if x]
    out, day = [], now.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(400):
        for k in range(per_day):
            t = day + timedelta(minutes=a * 60 + span * (k + 0.5))
            if len(out) >= n or t < now + timedelta(minutes=30):
                continue
            if any(abs((t - x).total_seconds()) < span * 30 for x in busy):
                continue
            j = min(9, span / 6)
            out.append(iso(t + timedelta(minutes=rnd.uniform(-j, j))))
        if len(out) >= n:
            break
        day += timedelta(days=1)
    return out


def parse(when):
    return datetime.fromisoformat(when.replace("Z", "+00:00"))


def iso(t):
    return t.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --- the posts ----------------------------------------------------------------------------------------

class Publisher:
    """The posts and a thread that uploads the pending ones, one at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.cancel = threading.Event()
        self.current = None
        try:
            self.posts = json.loads(POSTS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.posts = []
        for p in self.posts:   # cut off by closing the program: again
            for t in p["targets"].values():
                if t.get("state") == "uploading":
                    t["state"] = "pending"
        threading.Thread(target=self._loop, daemon=True).start()

    def _save(self):
        tmp = POSTS.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.posts[-500:], ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(POSTS)
        except OSError:
            log_exc("publish save")

    def add(self, file, folder, clip_id, targets, t, when=None, privacy="public", hold=False):
        """targets: ["youtube", "tiktok", "instagram"]; t: texts(); when: ISO UTC or None (now)."""
        post = {"id": uuid.uuid4().hex[:10], "file": str(file), "folder": str(folder), "clip_id": clip_id,
                "title": t["title"], "texts": t, "privacy": privacy, "when": when, "created": time.time(), "hold": bool(hold),
                "targets": {p: {"state": "pending"} for p in targets if p in PLATFORMS}}
        with self.lock:
            self.posts.append(post)
            self._save()
        self.wake.set()
        return post

    def for_clip(self, file):
        return [p for p in self.posts if p["file"] == str(file)]

    def view(self, limit=60):
        return list(reversed(self.posts[-limit:]))

    def retry(self, pid):
        with self.lock:
            for p in self.posts:
                if p["id"] == pid:
                    for t in p["targets"].values():
                        if t.get("state") == "error":
                            t.update(state="pending", error="")
            self._save()
        self.wake.set()

    def remove(self, pid):
        with self.lock:
            self.posts = [p for p in self.posts if p["id"] != pid or self.current == pid]
            self._save()

    def taken(self, targets=None):
        """The times that have a post already (on one of these platforms)."""
        return [p["when"] for p in self.posts if p.get("when") and (not targets or set(targets) & set(p["targets"]))]

    def approve(self, ids, now=False):
        """The user's yes: the posts go out at their time (a time that has passed, or `now`: at once)."""
        with self.lock:
            for p in self.posts:
                if p["id"] in ids and p.get("hold"):
                    p["hold"] = False
                    if now or (p.get("when") and parse(p["when"]) < datetime.now(timezone.utc) + timedelta(minutes=16)):
                        p["when"] = None
            self._save()
        self.wake.set()

    def move(self, pid, when):
        """Another time for a post that has not been uploaded yet."""
        with self.lock:
            p = next((p for p in self.posts if p["id"] == pid), None)
            if not p:
                raise PublishError("Ролик не найден")
            if not p.get("hold"):
                raise PublishError("Этот ролик уже загружен на площадку: время меняется там")
            p["when"] = when
            self._save()

    def _loop(self):
        while True:
            self.wake.wait(30)
            self.wake.clear()
            while True:
                with self.lock:
                    post = next((p for p in self.posts if not p.get("hold") and any(t["state"] == "pending" for t in p["targets"].values())),
                                None)
                if not post:
                    break
                try:
                    self._do(post)
                except Exception:
                    log_exc("publish")
                time.sleep(1)

    def _set(self, post, plats, **kw):
        with self.lock:
            for p in plats:
                post["targets"][p].update(kw)
            self._save()

    def _do(self, post):
        self.current = post["id"]
        t, file = post["texts"], post["file"]
        try:
            if not Path(file).exists():
                self._set(post, [p for p, v in post["targets"].items() if v["state"] == "pending"], state="error",
                          error="файл клипа удалён")
                return
            if post["targets"].get("youtube", {}).get("state") == "pending":
                self._set(post, ["youtube"], state="uploading", progress=0)
                try:
                    yt = t["youtube"]
                    res = yt_upload(file, yt["title"], yt["description"], yt["tags"], post.get("privacy") or "public",
                                    post.get("when"), lambda x: post["targets"]["youtube"].update(progress=round(x, 3)),
                                    self.cancel)
                    self._set(post, ["youtube"], state="scheduled" if post.get("when") else "done", url=res["url"],
                              error="")
                    log(f"published to youtube: {res['url']}")
                except Exception as e:
                    self._set(post, ["youtube"], state="error", error=str(e))
            up = [p for p in ("tiktok", "instagram") if post["targets"].get(p, {}).get("state") == "pending"]
            if up:
                self._set(post, up, state="uploading")
                try:
                    res = up_upload(file, up, t["title"], {"tiktok": t["tiktok"], "instagram": t["instagram"]},
                                    post.get("when"), self.cancel, idem=post["id"])
                    for p in up:
                        r = res.get(p) or {"error": "нет ответа"}
                        if r.get("error"):
                            self._set(post, [p], state="error", error=str(r["error"]))
                        else:
                            st = "scheduled" if post.get("when") else ("sent" if r.get("state") == "sent" else "done")
                            self._set(post, [p], state=st, url=r.get("url") or "", job=r.get("job") or "",
                                      error="")
                except Exception as e:
                    self._set(post, up, state="error", error=str(e))
        finally:
            self.current = None
