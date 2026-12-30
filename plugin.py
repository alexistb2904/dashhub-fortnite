import asyncio
import hashlib
import io
import json
import os
import re
import struct
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from dashhub.api import Plugin, field, preset, read_capped
from dashhub.core import i18n
from dashhub.stream_deck import keyart

API = "https://fortnite-api.com"
BAD = (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError, AttributeError, LookupError)
LANGUAGES = {"zh": "zh-Hans", "pt": "pt-BR"} | {code: code for code in ("de", "es", "fr", "id", "it", "ja", "ko", "pl", "ru", "tr")}
EVERY = {"shop": 1800, "map": 3600, "news": 1800, "stats": 30}
RETRY = 60
MAX_JSON = 16 << 20
MAX_PICTURE = 12 << 20
MAX_SIDE = 4096
KEPT = 32 << 20
SIZES = {"small": 320, "large": 1280, "full": 2048}
HOSTS = ("fortnite-api.com", "epicgames.com", "unrealengine.com")
CONTENTS = ("brItems", "tracks", "cars", "instruments", "legoKits", "beans")
LOG = Path(os.environ.get("LOCALAPPDATA") or "", "FortniteGame/Saved/Logs/FortniteGame.log")
REPLAYS = LOG.parents[1] / "Demos"
REPLAY_MAGIC = 0x1CA2E27F
EVENT = 3
KEPT_MATCHES = 5000
LOG_TAIL = 8 << 20
LOG_SILENCE = 300
LOG_LINE = re.compile(r"\[(\d{4}\.\d\d\.\d\d-\d\d\.\d\d\.\d\d):\d+\]\[[ \d]+\](.*)")
PRESENCE = re.compile(r"Updating Presence to .*RichText=\[(.*)\]\s*$")
NEW_PHASE = re.compile(r"NewPhase = EAthenaGamePhase::(\w+)")
STEP = re.compile(r"PhaseStep = EAthenaGamePhaseStep::(\w+)")
LOAD_MAP = "LogLoad: LoadMap: "
LOBBY_MAP = "/Game/Maps/Frontend"
SPLIT = re.compile(r"\s+[-\u2010-\u2015|:\u00b7\u2022]\s+|\s*[\uff1a\uff5c]\s*")
PAIR = re.compile(r"(\d+)\s*[/\uff0f\u2044]\s*(\d+)")
MARKS = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
PHASES = {"Warmup": "warmup", "Aircraft": "bus", "SafeZones": "landing"}
STEPS = {"StormForming": "forming", "StormHolding": "holding", "StormShrinking": "shrinking"}
SHOWN = [["all", "fortnite.everything"], ["new", "fortnite.new_today"], ["leaving", "fortnite.leaving_today"], ["bundle", "fortnite.bundles"],
         ["outfit", "fortnite.outfits"], ["track", "fortnite.jam_tracks"]]


class FortniteError(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def moment(text):
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def color(value):
    value = str(value or "")[:6]
    return f"#{value}" if len(value) == 6 and all(c in "0123456789abcdefABCDEF" for c in value) else None


def picture_of(entry, contents):
    renders = (entry.get("newDisplayAsset") or {}).get("renderImages") or []
    first = contents[0]
    images = first.get("images") or {}
    return ((entry.get("bundle") or {}).get("image") or first.get("albumArt") or (renders[0].get("image") if renders else None)
            or images.get("featured") or images.get("large") or images.get("icon") or images.get("small") or images.get("smallIcon"))


def shape_offer(entry, today, keep):
    contents = [i for key in CONTENTS for i in entry.get(key) or []]
    if not contents:
        return None
    first, bundle = contents[0], entry.get("bundle")
    kinds = {(i.get("type") or {}).get("value") for i in contents}
    colors = [c for k in ("color1", "color3", "color2") if (c := color((entry.get("colors") or {}).get(k)))]
    leaves = moment(entry["outDate"])
    return {
        "id": hashlib.sha1(entry["offerId"].encode()).hexdigest()[:12],
        "name": (bundle or {}).get("name") or first.get("name") or first.get("title") or "?",
        "kind": "bundle" if bundle else "track" if entry.get("tracks") else "outfit" if "outfit" in kinds else "other",
        "sub": first.get("artist") or (bundle or {}).get("info") or (first.get("type") or {}).get("displayValue") or "",
        "text": "" if bundle else first.get("description") or "",
        "section": ((entry.get("layout") or {}).get("name") or "").strip(),
        "price": entry["finalPrice"],
        "was": entry["regularPrice"] if entry["regularPrice"] > entry["finalPrice"] else None,
        "new": moment(entry["inDate"]).date() == today,
        "leaving": leaves.date() == today,
        "until": int(leaves.timestamp()),
        "colors": colors[:2],
        "ink": color((entry.get("colors") or {}).get("textBackgroundColor")),
        "items": [[i.get("name") or i.get("title") or "?", (i.get("type") or {}).get("displayValue") or ""] for i in contents] if len(contents) > 1 else [],
        "photo": bool(entry.get("tracks") or entry.get("cars")),
        "img": keep(picture_of(entry, contents)),
    }


def shape_shop(data, keep):
    today = moment(data["date"]).date()
    entries = sorted(data["entries"], key=lambda e: (-((e.get("layout") or {}).get("rank") or 0), -(e.get("sortPriority") or 0)))
    return {"day": str(today), "vbuck": keep(data.get("vbuckIcon")), "offers": [o for e in entries if (o := shape_offer(e, today, keep))]}


def shop_wait(day, at):
    if day < str(datetime.fromtimestamp(at, timezone.utc).date()):
        return 2 * RETRY
    return min(EVERY["shop"], 86400 - at % 86400 + 15)


def shape_map(data, keep):
    return {"plain": keep(data["images"]["blank"]), "named": keep(data["images"]["pois"])}


def shape_news(data, keep):
    # A story that is not translated yet comes with "-" as its title.
    motds = [m for m in (data.get("br") or {}).get("motds") or [] if not m.get("hidden") and (m.get("title") or "-") != "-"]
    motds.sort(key=lambda m: -(m.get("sortingPriority") or 0))
    return [{"id": m["id"], "title": m.get("title") or "", "body": m.get("body") or "", "img": keep(m.get("image") or m.get("tileImage"))} for m in motds]


def text_at(data, at):
    size, = struct.unpack_from("<i", data, at)
    end = at + 4 + (size if size >= 0 else -2 * size)
    return data[at + 4:end].decode("latin-1" if size >= 0 else "utf-16-le", "replace").rstrip("\0"), end


def read_replay(path):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    with open(path, "rb") as f:
        head = f.read(8192)
        size = f.seek(0, os.SEEK_END)
        magic, version = struct.unpack_from("<II", head)
        if magic != REPLAY_MAGIC or version < 6:
            return None
        at = 8
        if version >= 7:
            at += 4 + 20 * struct.unpack_from("<i", head, at)[0]
        _, at = text_at(head, at + 12)
        ticks, _, encrypted, length = struct.unpack_from("<qIIi", head, at + 4)
        at += 24
        # The game writes the key of its events in clear in the same file.
        key = head[at:at + length]
        at += length
        found = {}
        while at + 8 <= size:
            f.seek(at)
            kind, length = struct.unpack("<Ii", f.read(8))
            if length < 0:
                break
            if kind == EVENT:
                data = f.read(min(length, 4096))
                _, pos = text_at(data, 0)
                _, pos = text_at(data, pos)
                name, pos = text_at(data, pos)
                if name in ("AthenaMatchStats", "AthenaMatchTeamStats"):
                    start, _, body_size = struct.unpack_from("<IIi", data, pos)
                    body = data[pos + 12:pos + 12 + body_size]
                    if encrypted:
                        body = Cipher(algorithms.AES(key), modes.ECB()).decryptor().update(body)
                    found[name] = start, body
            at += 8 + length
    if len(found) < 2:
        return None
    ended, body = found["AthenaMatchStats"]
    _, accuracy, assists, kills, damage = struct.unpack_from("<IfIII", body)
    _, place, total = struct.unpack_from("<III", found["AthenaMatchTeamStats"][1])
    if not 1 <= place <= total:
        return None
    return {"at": (datetime(1, 1, 1) + timedelta(microseconds=ticks // 10)).isoformat(timespec="seconds"), "place": place, "total": total, "kills": kills,
            "assists": assists, "damage": damage, "accuracy": round(accuracy, 3), "seconds": ended // 1000}


def sum_up(matches):
    wins, kills = sum(m["place"] == 1 for m in matches), sum(m["kills"] for m in matches)
    count = len(matches)
    return {"matches": count, "wins": wins, "win_rate": round(100 * wins / count, 1) if count else 0, "kills": kills, "kd": round(kills / max(1, count - wins), 2),
            "minutes": sum(m["seconds"] for m in matches) // 60}


def shape_stats(matches, now):
    found = sorted(matches.values(), key=lambda m: m["at"], reverse=True)
    if not found:
        return None
    since = lambda days: [m for m in found if m["at"] >= (now - timedelta(days=days)).date().isoformat()]
    return {"today": sum_up(since(0)), "week": sum_up(since(6)), "all": sum_up(found),
            "recent": [{k: m[k] for k in ("at", "place", "total", "kills")} for m in found[:12]]}


def shrink(data, side):
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        if max(img.size) > MAX_SIDE:
            raise ValueError("picture too large")
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        img.thumbnail((side, side), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "WEBP", quality=82)
        return out.getvalue()


class MatchLog:
    """What the text log of the game on this PC says about the current match."""

    def __init__(self, path):
        self.path = path
        self.head, self.offset, self.rest, self.last = None, 0, b"", 0
        self.online, self.picked = None, ""
        self._reset("off")

    def _reset(self, state, mode=""):
        self.now = {"state": state, "mode": mode, "left": None, "total": None, "players": None, "max": None, "phase": None, "since": None,
                    "circle": 0, "started": None, "ended": None}

    def read(self, at):
        try:
            with open(self.path, "rb") as f:
                head = f.read(64)
                size = f.seek(0, os.SEEK_END)
                if head != self.head or size < self.offset:
                    # The game renames the old log and starts a new one at each launch.
                    self.head, self.offset, self.rest, self.last = head, max(0, size - LOG_TAIL), b"", 0
                    self.online, self.picked = None, ""
                    self._reset("off")
                f.seek(self.offset)
                data = self.rest + f.read(size - self.offset)
                self.offset = size
        except OSError:
            self._reset("off")
            return self.now
        *lines, self.rest = data.split(b"\n")
        for line in lines:
            if found := LOG_LINE.match(line.decode("utf-8", "replace")):
                self.last = datetime.strptime(found[1], "%Y.%m.%d-%H.%M.%S").replace(tzinfo=timezone.utc).timestamp()
                self.take(found[2], int(self.last))
        if self.now["state"] != "off" and at - self.last > LOG_SILENCE:
            self._reset("off")
        return self.now

    def take(self, text, at):
        now = self.now
        if found := PRESENCE.search(text):
            self._presence(found[1])
        elif text.startswith(LOAD_MAP):
            self.online = not text.startswith(LOAD_MAP + LOBBY_MAP)
            self._reset(*("joined", self.picked) if self.online else ("lobby",))
        elif "LogBattleRoyaleGamePhaseLogic" in text:
            if found := NEW_PHASE.search(text):
                if found[1] == "EndGame":
                    now.update(state="ended", ended=at)
                elif phase := PHASES.get(found[1]):
                    if phase == "warmup" or "OldPhase = EAthenaGamePhase::Setup" in text:
                        self._reset("playing", now["mode"])
                        now = self.now
                    if phase == "bus" or now["started"] is None and phase == "landing":
                        now.update(started=at, left=None, total=None)
                    now.update(phase=phase, since=at)
            elif now["state"] == "playing" and (found := STEP.search(text)) and (phase := STEPS.get(found[1])):
                now.update(phase=phase, since=at, circle=now["circle"] + (phase == "holding"))
        elif text.startswith("LogExit: Exiting"):
            self._reset("off")

    def _presence(self, text):
        # The game writes this text in its own language, so only the numbers and what was written before are trusted.
        text = MARKS.sub("", text).strip()
        parts = [p.strip() for p in SPLIT.split(text) if p.strip()]
        if not parts:
            return
        counted = next((p for p in reversed(parts) if re.search(r"\d", p)), None)
        others = [p for p in parts if p is not counted]
        numbers = [int(n) for n in re.findall(r"\d+", counted or "")]
        if self.online is not False and (pair := PAIR.search(counted or "")):
            if self.now["state"] != "playing":
                self._reset("playing")
            self.now.update(mode=self.picked if self.picked in others or not others else others[-1], players=int(pair[1]), max=int(pair[2]), left=None)
        elif self.online is not False and numbers and (self.now["phase"] or self.online is None):
            if self.now["state"] == "ended":
                return
            if self.now["state"] != "playing":
                self._reset("playing")
            self.now.update(mode=" - ".join(others) or self.picked, left=numbers[-1], total=max(self.now["total"] or 0, numbers[-1]))
        else:
            self.picked = text
            if not self.online:
                self._reset("lobby", text)
            elif self.now["state"] == "joined":
                self.now["mode"] = text


def chosen(offers, w):
    show = w.get("show") or "all"
    return [o for o in offers if show == "all" or (o[show] if show in ("new", "leaving") else o["kind"] == show)]


class Fortnite(Plugin):
    id = "fortnite"
    name = "fortnite.name"
    description = "fortnite.description"
    icon = "gamepad"
    keywords = ["Fortnite", "Epic Games", "V-Bucks", "Battle Royale", "item shop"]
    opt_in = True
    on_demand = True
    reads = ()
    interval = 3
    credits = (("Fortnite-API", "https://fortnite-api.com"),)
    retired = ("player", "platform", "key")
    widgets = [
        dict(type="fortnite.match", may=[], label="fortnite.live_match", icon="target", w=4, h=4, note="fortnite.live_match_help", fields=[]),
        dict(type="fortnite.shop", may=[], label="fortnite.item_shop", icon="cart", w=8, h=6, fields=[
            field("show", "fortnite.show", kind="select", default="all", choices=SHOWN),
            field("header", "fortnite.show_countdown", kind="bool", default=True),
        ]),
        dict(type="fortnite.showcase", may=[], label="fortnite.showcase", icon="gift", w=4, h=4, fields=[
            field("show", "fortnite.show", kind="select", default="all", choices=SHOWN),
            field("every", "fortnite.seconds_per_item", kind="number", default=10),
        ]),
        dict(type="fortnite.map", may=[], label="fortnite.map", icon="map-pin", w=6, h=6, fields=[
            field("names", "fortnite.show_names", kind="bool", default=True),
        ]),
        dict(type="fortnite.news", may=[], label="fortnite.news", icon="image", w=6, h=4, fields=[
            field("every", "fortnite.seconds_per_story", kind="number", default=12),
        ]),
        dict(type="fortnite.stats", may=[], label="fortnite.stats", icon="trophy", w=6, h=4, note="fortnite.stats_help", fields=[
            field("period", "fortnite.period", kind="select", default="all",
                  choices=[["today", "fortnite.today"], ["week", "fortnite.week"], ["all", "fortnite.lifetime"]]),
        ]),
    ]
    presets = [
        preset("fortnite.players_left", "user", "value", text="{fortnite_match.left}", label="fortnite.players_left", icon="user"),
        preset("fortnite.leaving_today", "gift", "fortnite.showcase", w=4, h=4, show="leaving"),
        preset("fortnite.wins", "trophy", "value", text="{fortnite_stats.all.wins}", label="fortnite.wins", icon="trophy"),
    ]
    stream_deck_support = {"fortnite.match": "full", "fortnite.showcase": "simple", "fortnite.shop": "simple", "fortnite.map": "simple", "fortnite.news": "simple", "fortnite.stats": "full"}

    async def start(self):
        self.found, self.urls, self.kept, self.kept_size = {}, {}, {}, 0
        self.slots = asyncio.Semaphore(3)
        self.log = MatchLog(LOG)
        self.seen, self.matches = {}, await self.storage.get("matches", {})
        self._forget()

    async def configure(self):
        self._forget()

    def _forget(self):
        self.next, self.problems, self.language = {}, {}, None

    def status(self):
        kind = self.problems.get("shop") or self.problems.get("map") or self.problems.get("news")
        if kind:
            return "error", self.t(f"fortnite.problem_{kind}")
        return None

    async def _get(self, path, params):
        try:
            async with self.http.get(API + path, params=params, allow_redirects=False) as r:
                if r.status != 200:
                    raise FortniteError("off")
                body = await read_capped(r, MAX_JSON)
            return (await asyncio.to_thread(json.loads, body))["data"]
        except BAD:
            raise FortniteError("off") from None

    async def _translated(self, path):
        try:
            return await self._get(path, {"language": self.language})
        except FortniteError:
            if self.language == "en":
                raise
            # Some languages lack a part of the API, such as the news in Chinese.
            return await self._get(path, {"language": "en"})

    async def _read(self, part):
        if part == "stats":
            if new := await asyncio.to_thread(self._new_matches):
                self.matches = dict(sorted({**self.matches, **new}.items())[-KEPT_MATCHES:])
                await self.storage.set("matches", self.matches)
            return shape_stats(self.matches, datetime.now()), {}
        path, shaper = {"shop": ("/v2/shop", shape_shop), "map": ("/v1/map", shape_map), "news": ("/v2/news", shape_news)}[part]
        urls = {}

        def keep(url):
            parts = urlsplit(url or "")
            if parts.scheme != "https" or not any(parts.hostname == h or str(parts.hostname).endswith(f".{h}") for h in HOSTS):
                return None
            name = hashlib.sha1(url.encode()).hexdigest()[:16]
            urls[name] = url
            return name

        return shaper(await self._translated(path), keep), urls

    def _new_matches(self):
        new = {}
        try:
            files = [(f.path, f.stat().st_size) for f in os.scandir(REPLAYS) if f.name.endswith(".replay")]
        except OSError:
            return new
        for path, size in files:
            if self.seen.get(path) == size:
                continue
            try:
                match = read_replay(path)
            except (OSError, ValueError, OverflowError, struct.error):
                match = None
            self.seen[path] = size
            # The game deletes its oldest replays, so what they said is kept.
            if match and match["at"] not in self.matches:
                new[match["at"]] = match
        return new

    async def poll(self):
        language = LANGUAGES.get(i18n.current(), "en")
        if language != self.language:
            self.language, self.next = language, {}
        now = time.monotonic()
        due = [part for part in EVERY if now >= self.next.get(part, 0)]
        self.publish(dict(await asyncio.to_thread(self.log.read, time.time())), part="match")
        if due:
            await asyncio.gather(*(self._refresh(part, now) for part in due))
            self._publish()

    async def _refresh(self, part, now):
        try:
            self.found[part], self.urls[part] = await self._read(part)
            self.problems.pop(part, None)
            self.next[part] = now + (shop_wait(self.found[part]["day"], time.time()) if part == "shop" else EVERY[part])
        except (FortniteError, *BAD) as e:
            self.problems[part] = e.kind if isinstance(e, FortniteError) else "off"
            self.next[part] = now + (RETRY if self.problems[part] == "off" else EVERY[part])

    def _publish(self):
        shop = self.found.get("shop") or {"offers": []}
        self.publish({"problems": self.problems, "vbuck": shop.get("vbuck"), "offers": len(shop["offers"]),
                      "new": sum(o["new"] for o in shop["offers"]), "leaving": sum(o["leaving"] for o in shop["offers"])})
        for part in EVERY:
            found = self.found.get(part)
            self.publish(found["offers"] if part == "shop" and found else found, part=part)

    def routes(self):
        return [("GET", "picture", self._picture)]

    async def _picture(self, req):
        name, size = req.query.get("id"), req.query.get("size", "small")
        url = next((urls[name] for urls in self.urls.values() if name in urls), None)
        if not url or size not in SIZES:
            raise web.HTTPNotFound()
        data = self.kept.pop((name, size), None)
        if data is None:
            data = await self._fetch(url, SIZES[size])
            self.kept_size += len(data)
        self.kept_size -= len(self.kept.pop((name, size), b""))
        self.kept[name, size] = data
        while self.kept_size > KEPT:
            self.kept_size -= len(self.kept.pop(next(iter(self.kept))))
        return web.Response(body=data, content_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

    async def _fetch(self, url, side):
        # A shop picture takes 16 MB once decoded, so only a few are open at a time.
        async with self.slots:
            try:
                async with self.http.get(url, allow_redirects=False) as r:
                    data = await read_capped(r, MAX_PICTURE) if r.status == 200 else b""
                if not data or len(data) > MAX_PICTURE:
                    raise ValueError("no picture")
                return await asyncio.to_thread(shrink, data, side)
            except BAD:
                raise web.HTTPNotFound() from None

    def stream_deck(self, w, wide, high):
        state, kind = self.host.state, w["type"].partition(".")[2]
        if kind == "match":
            m = state.get("fortnite_match") or {}
            count = m.get("left") if m.get("left") is not None else m.get("players")
            if m.get("state") != "playing" or count is None:
                return keyart.away("target")
            faces = [keyart.big(str(count), self.t("fortnite.players_left" if m["left"] is not None else "fortnite.players"))]
            return {"faces": faces + ([keyart.big(str(m["circle"]), self.t("fortnite.circle"))] if m["circle"] and wide * high > 1 else [])}
        if kind == "stats":
            s = (state.get("fortnite_stats") or {}).get(w.get("period") or "all")
            if not s:
                return keyart.away("trophy")
            texts = [("wins", keyart.fmt(s["wins"])), ("kd", f"{s['kd']:.2f}"), ("win_rate", f"{s['win_rate']:.1f}%"), ("matches", keyart.fmt(s["matches"])),
                     ("kills", keyart.fmt(s["kills"]))]
            return {"faces": [keyart.big(text, self.t(f"fortnite.{key}")) for key, text in texts][:wide * high]}
        if kind == "map":
            found = state.get("fortnite_map") or {}
            pictures = [found.get("plain" if w.get("names") is False else "named")]
        elif kind == "news":
            pictures = [n["img"] for n in state.get("fortnite_news") or []]
        else:
            pictures = [o["img"] for o in chosen(state.get("fortnite_shop") or [], w)]
        pictures = [p for p in pictures if p]
        if not pictures:
            return keyart.away("gamepad")
        turn = 0 if kind in ("shop", "map") else int(time.time() // 20)
        port = self.host.settings["port"]
        return {"faces": [{"t": "cover", "icon": "gamepad", "src": keyart.image(f"http://127.0.0.1:{port}/p/fortnite/picture?id={pictures[(turn + i) % len(pictures)]}")}
                          for i in range(min(wide * high, len(pictures)))]}
