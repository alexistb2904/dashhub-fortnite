import asyncio
import importlib.util
import io
import json
import os
import re
import struct
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import aiohttp
from aiohttp import web
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(os.environ.get("DASHHUB_SRC", HERE.parents[1] / "DashHub")) / "apps" / "server"))
os.environ["DASHHUB_DATA"] = str(Path(tempfile.mkdtemp()).resolve())
spec = importlib.util.spec_from_file_location("fortnite_plugin", HERE / "plugin.py")
fortnite = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fortnite)
from dashhub.core.i18n import ALL_LANGUAGES  # noqa: E402

CDN = "https://fortnite-api.com/images"
out = io.BytesIO()
Image.new("RGBA", (2048, 1024), "#ff0000").save(out, "PNG")
PNG = out.getvalue()


def entry(n, leaves="2026-12-31", since="2026-12-28", **more):
    return {"offerId": f"v2:/{n}", "regularPrice": 1000, "finalPrice": 1000, "inDate": f"{since}T00:00:00Z", "outDate": f"{leaves}T23:59:59.999Z",
            "colors": {"color1": "2da99bff", "color2": "url(x)", "color3": "1c77ccff"}, "sortPriority": -1, "layout": {"name": "Winterfest ", "rank": n}, **more}


def item(name, kind="outfit"):
    return {"name": name, "description": "Nice.", "type": {"value": kind, "displayValue": kind.title()}, "images": {"icon": f"{CDN}/{name}.png"}}


SHOP = {"date": "2026-12-30T00:00:00Z", "vbuckIcon": f"{CDN}/vbuck.png", "entries": [
    entry(1, brItems=[item("Peely")]),
    entry(2, finalPrice=800, since="2026-12-30", bundle={"name": "Hulk Bundle", "info": "Bundle", "image": f"{CDN}/hulk.png"}, brItems=[item("Hulk"), item("Smash", "emote")]),
    entry(3, leaves="2026-12-30", tracks=[{"title": "Song", "artist": "Singer", "albumArt": "https://evil.example/a.jpg"}]),
    entry(4),
    entry(5, layout=None, cars=[{"name": "Car", "type": None, "images": {"large": f"{CDN}/car.png"}}]),
]}
NEWS = {"br": {"motds": [{"id": "a", "title": "Old", "body": "", "image": f"{CDN}/a.png", "sortingPriority": 1},
                         {"id": "b", "title": "Top", "body": "Text", "image": f"{CDN}/b.png", "sortingPriority": 9},
                         {"id": "c", "title": "Hidden", "hidden": True}, {"id": "d", "title": "-", "body": "-"}]}}


class Fake:
    def __init__(self):
        self.calls, self.down = [], False

    async def handle(self, req):
        self.calls.append(req.path)
        if self.down:
            raise web.HTTPBadGateway()
        if req.path == "/p.png":
            return web.Response(body=PNG, content_type="image/png")
        assert req.query["language"] == "en" and "Authorization" not in req.headers
        return web.json_response({"data": {"/v2/shop": SHOP, "/v2/news": NEWS, "/v1/map": {"images": {"blank": f"{CDN}/map.png", "pois": f"{CDN}/map_en.png"}}}[req.path]})


class Host:
    def __init__(self):
        self.state, self.data, self.deck, self.settings, self.http = {}, Path(os.environ["DASHHUB_DATA"]), {}, {"port": 1}, None

    def set_state(self, key, value):
        self.state[key] = json.loads(json.dumps(value))


def replay(name, at, place=None, kills=0, seconds=600, encrypted=True):
    text = lambda t: struct.pack("<i", len(t) + 1) + t.encode() + b"\0"
    key = bytes(range(32))

    def event(kind, body):
        if encrypted:
            body += bytes([16 - len(body) % 16]) * (16 - len(body) % 16)
            body = Cipher(algorithms.AES(key), modes.ECB()).encryptor().update(body)
        data = text("id") + text("AthenaReplayBrowserEvents") + text(kind) + struct.pack("<IIi", seconds * 1000, seconds * 1000, len(body)) + body
        return struct.pack("<Ii", 3, len(data)) + data

    name_ = "Partie é\0".encode("utf-16-le")
    head = struct.pack("<IIi", fortnite.REPLAY_MAGIC, 7, 1) + bytes(20) + struct.pack("<iIi", seconds * 1000, 1, 1) + struct.pack("<i", -len(name_) // 2) + name_
    head += struct.pack("<IqIIi", 0, (at - datetime(1, 1, 1)) // timedelta(microseconds=1) * 10, 0, encrypted, 32) + key
    chunks = struct.pack("<Ii", 1, 9000) + bytes(9000) + event("AthenaMatchStats", struct.pack("<If10I", 0, 0.5, 2, kills, 900, *[0] * 7))
    if place:
        chunks += event("AthenaMatchTeamStats", struct.pack("<III", 0, place, 80))
    (fortnite.REPLAYS / name).write_bytes(head + chunks)


async def missing(call):
    try:
        await call
    except web.HTTPNotFound:
        return
    raise AssertionError("no 404")


def check_match():
    path = Path(os.environ["DASHHUB_DATA"]) / "FortniteGame.log"
    log = fortnite.MatchLog(path)
    start = 1798632000
    assert log.read(start)["state"] == "off", "no log, no game"
    lines = []

    def after(seconds, *texts):
        stamp = time.strftime("%Y.%m.%d-%H.%M.%S", time.gmtime(start + seconds))
        lines.extend(f"[{stamp}:021][ 47]{text}\r\n" for text in texts)
        path.write_text("\ufeffLog file open, one\r\n" + "".join(lines), encoding="utf-8", newline="")
        return dict(log.read(start + seconds))

    presence = lambda text: f"LogEOSSDK: LogEOSPresence: Updating Presence to [Online]. LocalUserId=[8d0...852] Template=[] RichText=[{text}]"
    phase = lambda old, new: f"LogBattleRoyaleGamePhaseLogic: HandleGamePhaseChanged. OldPhase = EAthenaGamePhase::{old}. NewPhase = EAthenaGamePhase::{new}"
    step = lambda name: f"LogBattleRoyaleGamePhaseLogic: UpdateGamePhaseStep. Phase = EAthenaGamePhase::SafeZones. PhaseStep = EAthenaGamePhaseStep::{name}"

    lobby, server = "LogLoad: LoadMap: /Game/Maps/Frontend?closed", "LogLoad: LoadMap: 1.2.3.4/Delilah/Maps/Delilah_Terrain?EncryptionToken=x"
    m = after(0, presence(""), presence("Battle Royale"))
    assert (m["state"], m["mode"]) == ("lobby", "Battle Royale")
    m = after(10, phase("Setup", "Warmup"), presence("Zero Build - Trio - 26 restants"))
    assert (m["state"], m["phase"], m["left"], m["mode"], m["started"]) == ("playing", "warmup", 26, "Zero Build - Trio", None)
    m = after(50, phase("Warmup", "Aircraft"), presence("Zero Build - Trio - 78 Left"))
    assert (m["phase"], m["left"], m["total"], m["started"]) == ("bus", 78, 78, start + 50)
    m = after(200, phase("Aircraft", "SafeZones"), step("StormForming"), step("None"), step("StormHolding"), presence(""), presence("Zero Build - Trio - 45 Left"))
    assert (m["phase"], m["circle"], m["left"], m["total"], m["since"]) == ("holding", 1, 45, 78, start + 200)
    m = after(290, step("StormShrinking"))
    assert (m["phase"], m["circle"]) == ("shrinking", 1) and after(360, step("StormHolding"))["circle"] == 2
    m = after(900, phase("SafeZones", "EndGame"), step("StormShrinking"), presence("Zero Build - Trio - 3 Left"))
    assert (m["state"], m["ended"], m["phase"]) == ("ended", start + 900, "holding")
    assert after(910, presence("Battle Royale"))["state"] == "lobby"
    assert after(912, lobby, presence("Dans le salon (3/4)"))["state"] == "lobby", "a party in the lobby is not a match"
    m = after(915, presence("PILLARS"), server)
    assert (m["state"], m["mode"]) == ("joined", "PILLARS")
    m = after(920, phase("Setup", "SafeZones"), presence("Partie joignable - PILLARS - 4 / 12"))
    assert (m["state"], m["mode"], m["players"], m["max"], m["left"]) == ("playing", "PILLARS", 4, 12, None)
    assert log.read(start + 1000)["state"] == "playing" and log.read(start + 1300)["state"] == "off", "a game that crashed is not left on screen"
    # Guesses of how other languages may put it, to check that the words and their order don't matter.
    for text, mode, left in (("Zero Build - Trios - 78 Left", "Zero Build - Trios", 78), ("Nullbau - Trio - Noch 78", "Nullbau - Trio", 78),
                             ("Quedan 78 - Cero construcción", "Cero construcción", 78), ("ゼロビルド - トリオ - 残り78人", "ゼロビルド - トリオ", 78),
                             ("빌드 제로 - 78명 남음", "빌드 제로", 78), ("零建造：剩余78人", "零建造", 78), ("Осталось: 78 — Без строительства", "Без строительства", 78),
                             ("\u200fبدون بناء - متبقي ٧٨", "بدون بناء", 78), ("Zero Build 78 left", "Zero Build", 78)):
        m = after(1302, lobby, presence("Zero Build"), server, phase("Setup", "Warmup"), phase("Warmup", "Aircraft"), presence(text))
        assert (m["state"], m["mode"], m["left"]) == ("playing", mode, left), (text, m)
    for text in ("4／12 - PILLARS - 参加可能", "Joinable - PILLARS - 4 / 12", "PILLARS (4/12)"):
        m = after(1303, lobby, presence("PILLARS"), server, presence(text))
        assert (m["mode"], m["players"], m["max"]) == ("PILLARS", 4, 12), (text, m)
    assert after(1304, lobby, presence("World 2"), server, presence("World 2"))["left"] is None
    after(1305, lobby)
    assert after(1310, presence("Battle Royale"))["state"] == "lobby" and after(1320, "LogExit: Exiting.")["state"] == "off"
    path.write_text("Log file open, two\r\n", encoding="utf-8")
    assert log.read(start + 1400)["state"] == "off" and log.offset == path.stat().st_size, "a new log is read from its start"


async def main():
    check_match()
    fortnite.LOG = Path(os.environ["DASHHUB_DATA"]) / "none.log"
    fortnite.REPLAYS = Path(os.environ["DASHHUB_DATA"]) / "Demos"
    noon = 1798632000
    assert fortnite.shop_wait("2026-12-30", noon) == 1800
    assert fortnite.shop_wait("2026-12-30", noon + 43200 - 60) == 75, "the new shop is read just after midnight UTC"
    assert fortnite.shop_wait("2026-12-29", noon) == 120

    fake = Fake()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", fake.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    fortnite.API = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    host = Host()
    p = fortnite.Fortnite(host, HERE)
    p.t = lambda key, **values: key
    p.config = {}
    async with aiohttp.ClientSession() as host.http:
        await p.start()
        await p.poll()
        assert sorted(fake.calls) == ["/v1/map", "/v2/news", "/v2/shop"]
        assert p.status() is None and host.state["fortnite"]["problems"] == {} and host.state["fortnite_stats"] is None
        assert not p.settings and not p.missing_settings(), "no widget asks for a key"
        assert (host.state["fortnite"]["offers"], host.state["fortnite"]["new"], host.state["fortnite"]["leaving"]) == (4, 1, 1)
        shop = host.state["fortnite_shop"]
        assert [o["name"] for o in shop] == ["Song", "Hulk Bundle", "Peely", "Car"]
        song, hulk, peely, car = shop
        assert [o["kind"] for o in shop] == ["track", "bundle", "outfit", "other"]
        assert (hulk["price"], hulk["was"], hulk["new"], hulk["leaving"], hulk["items"]) == (800, 1000, True, False, [["Hulk", "Outfit"], ["Smash", "Emote"]])
        assert (peely["was"], peely["items"], peely["section"], peely["colors"]) == (None, [], "Winterfest", ["#2da99b", "#1c77cc"])
        assert song["img"] is None and song["sub"] == "Singer" and song["leaving"], "pictures only come from the known hosts"
        assert fortnite.chosen(shop, {"show": "leaving"}) == [song] and fortnite.chosen(shop, {"show": "bundle"}) == [hulk] and fortnite.chosen(shop, {}) == shop
        assert [n["title"] for n in host.state["fortnite_news"]] == ["Top", "Old"]

        before = len(fake.calls)
        await p.poll()
        assert len(fake.calls) == before, "nothing is read again before its time"

        ask = lambda **query: SimpleNamespace(query=query)
        p.urls["shop"][peely["img"]] = f"{fortnite.API}/p.png"
        for size, side in (("small", 320), ("large", 1280)):
            r = await p._picture(ask(id=peely["img"], size=size))
            assert Image.open(io.BytesIO(r.body)).size == (side, side // 2) and r.content_type == "image/webp"
        before = len(fake.calls)
        await p._picture(ask(id=peely["img"]))
        assert len(fake.calls) == before and p.kept_size == sum(map(len, p.kept.values()))
        await missing(p._picture(ask(id="nope")))
        await missing(p._picture(ask(id=peely["img"], size="huge")))

        fortnite.REPLAYS.mkdir()
        now = datetime.now()
        replay("a.replay", now, 1, 6)
        replay("b.replay", now - timedelta(days=3), 12, 2, encrypted=False)
        replay("c.replay", now - timedelta(days=40), 40, 1)
        replay("creative.replay", now)
        (fortnite.REPLAYS / "broken.replay").write_bytes(struct.pack("<IIi", fortnite.REPLAY_MAGIC, 7, 2 ** 30))
        p.next = {}
        await p.poll()
        stats = host.state["fortnite_stats"]
        assert stats["all"] == {"matches": 3, "wins": 1, "win_rate": 33.3, "kills": 9, "kd": 4.5, "minutes": 30}, stats
        assert (stats["today"]["matches"], stats["today"]["kd"], stats["week"]["matches"]) == (1, 6.0, 2)
        assert [(m["place"], m["total"], m["kills"]) for m in stats["recent"]] == [(1, 80, 6), (12, 80, 2), (40, 80, 1)]
        for w in p.widgets:
            assert p.stream_deck({"type": w["type"]}, 2, 2)

        (fortnite.REPLAYS / "a.replay").unlink()
        again = fortnite.Fortnite(host, HERE)
        again.t = p.t
        await again.start()
        await again.poll()
        assert host.state["fortnite_stats"] == stats, "a match stays once the game deleted its replay"

        fake.down = True
        p.next = {}
        await p.poll()
        assert host.state["fortnite"]["problems"]["shop"] == "off" and host.state["fortnite_shop"], "a cut keeps the shop on screen"
    await runner.cleanup()

    texts = {lang: json.loads((HERE / f"locales/{lang}.json").read_text(encoding="utf-8")) for lang in ALL_LANGUAGES}
    for lang, found in texts.items():
        assert texts["en"].keys() == found.keys(), lang
        for key, text in found.items():
            assert text and set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", texts["en"][key])), (lang, key)
    code = (HERE / "plugin.py").read_text(encoding="utf-8") + (HERE / "widget.js").read_text(encoding="utf-8")
    types = {w["type"] for w in fortnite.Fortnite.widgets}
    used = set(re.findall(r'"(fortnite\.[a-z_]+)"', code)) - (types - texts["en"].keys())
    assert used <= texts["en"].keys(), used - texts["en"].keys()


asyncio.run(main())
print("fortnite: ok")
