"""Posting the line-up to the owner's Instagram account, through Meta's official Instagram API.

Instagram takes no files: it collects every photo from a public web address. The photos are therefore put into the owner's own
Cloudinary account under names nobody can guess, and deleted there as soon as the post is out, or has failed.

What this needs, once: a professional (creator or business) account, and an app of one's own on Meta's developer pages, which
hands out the access token. An app that serves only its owner's account needs no review. Meta has two kinds of token: apps made
since autumn 2026 get one from "API setup with Unified login", which doesn't run out unless the owner chose so. Older apps get one
from "API setup with Instagram login", which lasts 60 days and is renewed when Aperture starts. The keys are kept in instagram.dat, encrypted by Windows for this user, and never go back to the page.
"""
import ctypes as ct
import hashlib
import http.client
import io
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

import core

HOSTS = {"unified": "https://graph.facebook.com", "instagram": "https://graph.instagram.com"}      # by the kind of login
VERSION = "v27.0"
CLOUDINARY = "https://api.cloudinary.com/v1_1"
DELIVERY = "https://res.cloudinary.com/"         # where Cloudinary serves what was uploaded
PAGES = {"professional": "https://help.instagram.com/502981923235522", "web": "https://www.instagram.com/",
         "register": "https://developers.facebook.com/async/registration/",
         "meta": "https://developers.facebook.com/apps/",         # "Page Not Found" for anyone who isn't signed in and registered
         "business": "https://business.facebook.com/",
         "guide": "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started",
         "signup": "https://cloudinary.com/users/register_free", "cloudinary": "https://console.cloudinary.com/app/settings/api-keys"}

MAX_PHOTOS = 20
MAX_CAPTION = 2200
SHAPES = (4 / 5, 1.91)                           # tallest and widest shapes the API takes
WIDTH = 1440                                     # px; Instagram shrinks anything wider
MAX_BYTES = 8_000_000
RENEW_S = 7 * 86400                              # a token is renewed when it is older than this (it must be a day old)
READY_S = 300                                    # how long Instagram may take to get a photo ready


class PostError(Exception):
    """Something the user should read. reconnect: the account has to be connected again."""

    def __init__(self, message, reconnect=False, code=None, subcode=None):
        super().__init__(message)
        self.reconnect, self.code, self.subcode = reconnect, code, subcode


class Stopped(Exception):
    pass


# ----------------------------------------------------------------------
# The keys
# ----------------------------------------------------------------------

class _Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.POINTER(ct.c_char))]


def _protect(data, undo=False):
    """Encrypt for this Windows user (DPAPI), or the way back."""
    source, result = _Blob(len(data), ct.cast(ct.create_string_buffer(data, len(data)), ct.POINTER(ct.c_char))), _Blob()
    work = ct.windll.crypt32.CryptUnprotectData if undo else ct.windll.crypt32.CryptProtectData
    if not work(ct.byref(source), None, None, None, None, 1, ct.byref(result)):      # 1: never ask anything
        raise OSError("Windows could not " + ("read" if undo else "protect") + " the Instagram keys")
    try:
        return ct.string_at(result.data, result.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.cast(result.data, ct.c_void_p))


def _file():
    return Path(core.SETTINGS_DIR) / "instagram.dat"


def _load():
    try:
        return json.loads(_protect(_file().read_bytes(), undo=True))
    except (OSError, ValueError):                # not connected, or copied from another PC
        return None


def _save(keys):
    _file().parent.mkdir(parents=True, exist_ok=True)
    partial = _file().with_suffix(".part")
    partial.write_bytes(_protect(json.dumps(keys).encode()))
    partial.replace(_file())


def account():
    """{username, expired} of the connected account, or None. Never the keys themselves."""
    keys = _load()
    return keys and {"username": keys["username"], "expired": keys["expires"] is not None and keys["expires"] < time.time()}


def expire():
    """Instagram turned the token down: remember that until the account is connected again."""
    keys = _load()
    if keys:
        _save({**keys, "expires": 0})


def disconnect():
    _file().unlink(missing_ok=True)


# ----------------------------------------------------------------------
# Requests
# ----------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The keys must not travel on to another address."""

    def redirect_request(self, *args):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _request(url, data=None, headers=None, timeout=60):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    try:
        with _opener.open(request, timeout=timeout) as reply:
            return json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            answer = json.loads(error.read())
        except ValueError:
            answer = {}
        raise _explain(answer.get("error") if isinstance(answer, dict) else None, error.code) from None
    except (OSError, http.client.HTTPException):
        raise PostError(f"No answer from {urllib.parse.urlsplit(url).hostname}. Check your internet connection.") from None
    except ValueError:
        raise PostError("The answer could not be read. Try again.") from None


def _explain(error, status):
    if not isinstance(error, dict):
        return PostError(f"The server answered with an error ({status}).", code=status)
    code, subcode = error.get("code"), error.get("error_subcode")
    if code == 190:
        return PostError("Instagram no longer accepts the connection. Connect the account again.", reconnect=True, code=code)
    message = error.get("error_user_msg") or error.get("message") or f"The server answered with an error ({status})."
    return PostError(str(message)[:400], code=code or status, subcode=subcode)


def _graph(keys, path, params=None, post=False):
    url, data = f"{HOSTS[keys['login']]}/{VERSION}/{path}", None
    if post:
        data = urllib.parse.urlencode(params).encode()
    elif params:
        url += "?" + urllib.parse.urlencode(params)
    return _request(url, data, {"Authorization": f"Bearer {keys['token']}"})


def _sign(params, secret):
    text = "&".join(f"{key}={params[key]}" for key in sorted(params))
    return hashlib.sha1((text + secret).encode()).hexdigest()       # the way Cloudinary asks for it


def _cloudinary(keys, action, params, photo=None):
    params = {**params, "timestamp": int(time.time())}
    fields = {**params, "api_key": keys["key"], "signature": _sign(params, keys["secret"])}
    mark = secrets.token_hex(16)
    body = b"".join(f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode() for name, value in fields.items())
    if photo is not None:
        body += f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="photo.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + photo + b"\r\n"
    try:
        return _request(f"{CLOUDINARY}/{keys['cloud']}/image/{action}", body + f"--{mark}--\r\n".encode(),
                        {"Content-Type": f"multipart/form-data; boundary={mark}"}, timeout=120)
    except PostError as error:
        if error.code == 401:
            raise PostError("Cloudinary doesn't accept these keys. Check the cloud name, API key and API secret.") from None
        raise PostError(f"Cloudinary: {error}") from None


# ----------------------------------------------------------------------
# Connecting
# ----------------------------------------------------------------------

def connect(token, cloud, key, secret):
    """Check the keys with both services, then keep them. Returns account()."""
    token, cloud, key, secret = (re.sub(r"\s", "", str(value or "")) for value in (token, cloud, key, secret))
    if not token:
        raise PostError("The Instagram access token is missing.")
    if not re.fullmatch(r"[\w-]+", cloud) or not key.isdigit() or not secret:
        raise PostError("The Cloudinary cloud name, API key or API secret is missing or incomplete.")
    keys = {"token": token, "cloud": cloud, "key": key, "secret": secret}
    # Tokens don't say what they are for. The older kind starts with "IG"; that isn't documented, so the other host gets its turn too.
    logins = ("instagram", "unified") if token.startswith("IG") else ("unified", "instagram")
    for login in logins:
        try:
            keys.update(_owner({**keys, "login": login}), login=login)
            break
        except PostError as error:
            if not error.reconnect:
                raise PostError(f"Instagram: {error}" if error.code else str(error)) from None
    else:
        raise PostError("Instagram doesn't accept this access token.")
    _check_permission(keys)
    _check_cloudinary(keys)
    _save({**keys, "renewed": time.time(), "expires": time.time() + 59 * 86400 if keys["login"] == "instagram" else None})
    return account()


def _owner(keys):
    """{user_id, username} of the account a token is for."""
    if keys["login"] == "instagram":
        me = _graph(keys, "me", {"fields": "user_id,username"})
        found = me["data"] if isinstance(me.get("data"), list) else [me]               # the documentation shows both forms
        found = [{"id": one.get("user_id"), "username": one.get("username")} for one in found]
    else:                                        # here "me" is the app's own user, not the Instagram account
        found = _graph(keys, "me/assigned_instagram_accounts", {"fields": "id,username"}).get("data") or []
    found = [one for one in found if one.get("id") and one.get("username")]
    if not found:
        raise PostError("This access token doesn't include a professional account. Generate it again and select your account when Meta asks what to share.")
    if len(found) > 1:                           # never guess where a post goes
        raise PostError("This access token is for several accounts (" + ", ".join("@" + str(one["username"]) for one in found[:5])
                        + "). Generate it again and select only the one you post to.")
    return {"user_id": str(found[0]["id"]), "username": str(found[0]["username"])}


def _check_permission(keys):
    """Asking how much was posted takes the same permission as posting."""
    try:
        _graph(keys, f"{keys['user_id']}/content_publishing_limit", {"fields": "quota_usage"})
    except PostError as error:
        if error.code == 10 or 200 <= (error.code or 0) < 300:
            raise PostError("This access token isn't allowed to post. In Meta's configuration, add the permission instagram_content_publish, "
                            "then generate the token again.") from None
        core.debug(f"publishing limit: {error}")


def _check_cloudinary(keys):
    """Prove the keys with a dot: upload it and delete it again."""
    dot = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(dot, "JPEG")
    name = _new_name()
    _host(keys, name, dot.getvalue())
    _unhost(keys, name)


def renew():
    """Called at every start: a token of the older kind that isn't renewed within 60 days is lost."""
    keys = _load()
    if not keys or keys["login"] != "instagram" or time.time() - keys["renewed"] < RENEW_S or keys["expires"] < time.time():
        return
    # The one request that has to carry the token in its address.
    reply = _request(f"{HOSTS['instagram']}/refresh_access_token?" + urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": keys["token"]}))
    latest = _load()
    if reply.get("access_token") and latest and latest["token"] == keys["token"]:       # not connected anew in the meantime
        _save({**keys, "token": reply["access_token"], "renewed": time.time(), "expires": time.time() + int(reply.get("expires_in", 59 * 86400))})


# ----------------------------------------------------------------------
# Posting
# ----------------------------------------------------------------------

def shape(size):
    return min(max(size[0] / size[1], SHAPES[0]), SHAPES[1])


def prepare(path, ratio):
    """A copy for Instagram: cut to the post's shape like the preview shows it, no wider than needed, and without the
    shooting details and location the file carries."""
    image = core.open_image_upright(path)
    w, h = image.size
    if w / h > ratio:
        cut = round(h * ratio)
        image = image.crop(((w - cut) // 2, 0, (w - cut) // 2 + cut, h))
    else:
        cut = min(h, round(w / ratio))
        image = image.crop((0, (h - cut) // 2, w, (h - cut) // 2 + cut))
    if image.width > WIDTH:
        image = image.resize((WIDTH, round(WIDTH / ratio)), Image.Resampling.LANCZOS)
    # Rounding may leave the shape a hair outside of what Instagram takes.
    if image.width / image.height < SHAPES[0]:
        image = image.crop((0, 0, image.width, int(image.width / SHAPES[0])))
    elif image.width / image.height > SHAPES[1]:
        image = image.crop((0, 0, int(image.height * SHAPES[1]), image.height))
    colors = image.info.get("icc_profile")       # Instagram converts to sRGB itself
    image.info.clear()
    for quality in (95, 90, 80):
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, subsampling=0, icc_profile=colors)      # not optimize: Pillow fails with it on grainy photos
        if out.tell() <= MAX_BYTES:
            break
    return out.getvalue()


def _new_name():
    return "aperture-" + secrets.token_hex(16)


def _host(keys, name, photo):
    """Returns the photo's public address."""
    url = _cloudinary(keys, "upload", {"public_id": name}, photo).get("secure_url")
    if not isinstance(url, str) or not url.startswith(DELIVERY):
        raise PostError("Cloudinary gave no address for the photo.")
    return url


def _unhost(keys, name):
    _cloudinary(keys, "destroy", {"public_id": name, "invalidate": "true"})


def _wait_ready(keys, container, stopped):
    end = time.monotonic() + READY_S
    pause = 1.0
    while True:
        state = _graph(keys, container, {"fields": "status_code,status"})
        if state.get("status_code") == "FINISHED":
            return
        if state.get("status_code") in ("ERROR", "EXPIRED"):
            raise PostError(f"Instagram could not use a photo ({state.get('status') or state['status_code']}).")
        if time.monotonic() > end:
            raise PostError("Instagram is taking too long to get the photos ready. Nothing was posted.")
        if stopped():
            raise Stopped
        time.sleep(pause)
        pause = min(pause * 1.5, 10)


def publish(paths, caption, report, stopped):
    """Post the photos in this order. report(done, total) follows the photos. Returns {"link", "left"}: the post's address, and
    how many photos could not be deleted from Cloudinary. Raises Stopped when stopped before anything was posted."""
    keys = _load()
    if not keys:
        raise PostError("No Instagram account is connected.", reconnect=True)
    if not 1 <= len(paths) <= MAX_PHOTOS:
        raise PostError(f"A post takes 1 to {MAX_PHOTOS} photos.")
    if len(caption) > MAX_CAPTION:
        raise PostError(f"Title and description are longer than {MAX_CAPTION} characters.")
    me, single = keys["user_id"], len(paths) == 1
    with Image.open(paths[0]) as first:
        size = first.size if first.getexif().get(0x0112, 1) < 5 else first.size[::-1]
    ratio = shape(size)
    hosted, done = [], []

    def hand_over(path):
        if stopped():
            raise Stopped
        photo, name = prepare(path, ratio), _new_name()
        hosted.append(name)                      # first: an upload without an answer may have arrived
        url = _host(keys, name, photo)
        container = _graph(keys, f"{me}/media", {"image_url": url, **({"caption": caption} if single else {"is_carousel_item": "true"})}, post=True)["id"]
        _wait_ready(keys, container, stopped)
        done.append(path)
        report(len(done), len(paths))
        return container

    try:
        with ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(hand_over, path) for path in paths]
            try:
                containers = [job.result() for job in jobs]
            except BaseException:
                pool.shutdown(wait=True, cancel_futures=True)
                raise
        post = containers[0]
        if not single:
            post = _graph(keys, f"{me}/media", {"media_type": "CAROUSEL", "children": ",".join(containers), "caption": caption}, post=True)["id"]
            _wait_ready(keys, post, stopped)
        if stopped():
            raise Stopped
        media = _release(keys, post)
    finally:
        left = 0
        for name in hosted:
            try:
                _unhost(keys, name)
            except (PostError, OSError) as error:
                core.debug(f"left on Cloudinary: {name} ({error})")
                left += 1
    return {"link": _link(keys, media), "left": left}


def _release(keys, post):
    """The step that makes it public. It is never simply repeated: when no answer comes, the post may be out already."""
    for attempt in range(4):
        try:
            return _graph(keys, f"{keys['user_id']}/media_publish", {"creation_id": post}, post=True).get("id")
        except (PostError, OSError) as error:
            refused = isinstance(error, PostError) and error.code and error.code not in (-1, 1, 2) and not 500 <= error.code < 600
            if refused and error.subcode in (2207027, 2207008) and attempt < 3:      # "not ready yet": certainly not posted
                time.sleep(5 * (attempt + 1))
                continue
            if refused:
                raise
        for pause in (2, 5, 10):                 # no clear answer: ask what became of it
            time.sleep(pause)
            try:
                if _graph(keys, post, {"fields": "status_code"}).get("status_code") == "PUBLISHED":
                    return None
            except (PostError, OSError):
                pass
        raise PostError("Instagram didn't confirm the post. Look at your profile before you try again: it may be there already.")


def _link(keys, media):
    try:
        if media is None:                        # posted without an answer: it is the newest one
            media = _graph(keys, f"{keys['user_id']}/media", {"limit": 1})["data"][0]["id"]
        link = _graph(keys, media, {"fields": "permalink"}).get("permalink")
    except (PostError, OSError, LookupError, TypeError):
        return None
    return link if isinstance(link, str) and link.startswith("https://www.instagram.com/") else None
