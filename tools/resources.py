#!/usr/bin/env python3
"""turn the files of an extracted Discord.app into Celeste's: name, icon, pictures, texts, sounds"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import struct
import sys
import zipfile
import zlib

import hermes_text
from macho_check import walk_machos

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICTURES = os.path.join(ROOT, "pictures")
BUNDLE_ID = "gg.celeste.app"
DISCORD_ID = "com.hammerandchisel.discord"
VERSION = open(os.path.join(ROOT, "VERSION")).read().strip()

HOST = re.compile(r"(?<![A-Za-z0-9.-])(?:www\.)?discord\.(?:com|gg)(?![A-Za-z0-9-])")

# the android app's names of the fonts the app store only delivers on demand
WEIGHTS = {"normal": 400, "medium": 500, "semibold": 600, "bold": 700, "extrabold": 800}


def say(text):
    print("[resources] " + text)


def celeste(value):
    if isinstance(value, str):
        value = HOST.sub("celeste.gg", value)
        for old, new in (("hTKzmak", "vJApcb3"), ("Discord", "Celeste"), ("Nitro", "Premium")):
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [celeste(v) for v in value]
    if isinstance(value, dict):
        return {k: celeste(v) for k, v in value.items()}
    return value


def unpack(blob):
    if blob[:4] == b"DCZ1":
        return zlib.decompress(blob[4:], -15)
    if blob[:4] == b"DCZ2":
        import subprocess
        return subprocess.run(["zstd", "-dcq"], input=blob[4:], capture_output=True, check=True).stdout
    raise SystemExit(f"[resources] unknown packing {blob[:4]!r}")


def pack(raw):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return b"DCZ1" + c.compress(raw) + c.flush()


def texts(app):
    path = os.path.join(app, "metro_deflated_assets.pack")
    data = open(path, "rb").read()
    if data[:4] != b"DCP1":
        raise SystemExit("[resources] the pack of texts has another form")
    count = struct.unpack_from("<I", data, 4)[0]
    table, body, changed = [], [], 0
    at = 8 + 16 * count
    for i in range(count):
        key, off, size = struct.unpack_from("<QII", data, 8 + 16 * i)
        blob = data[off : off + size]
        raw = unpack(blob)
        if re.search(rb"Discord|Nitro|discord\.|hTKzmak", raw):
            new = json.dumps(celeste(json.loads(raw)), ensure_ascii=False, separators=(",", ":")).encode()
            if new != raw:
                blob, changed = pack(new), changed + 1
        table.append(struct.pack("<QII", key, at, len(blob)))
        body.append(blob)
        at += len(blob)
    with open(path, "wb") as f:
        f.write(data[:8] + b"".join(table) + b"".join(body))
    if not changed:
        raise SystemExit("[resources] no text was renamed")
    say(f"{changed} of {count} files of texts renamed")


def bundle(app):
    path = os.path.join(app, "main.jsbundle")
    with open(path, "rb") as f:
        b = hermes_text.Bundle(f.read())
    hermes_text.rename(b)
    with open(path, "wb") as f:
        f.write(b.data)


class Catalogue:
    """names inside an Assets.car; a renamed picture is no longer found there, so the loose file of that name is used"""

    def __init__(self, path):
        self.path = path
        self.data = d = bytearray(open(path, "rb").read())
        if d[:8] != b"BOMStore":
            raise SystemExit("[resources] Assets.car has another form")
        _, _, index, _, names, _ = struct.unpack_from(">6I", d, 8)
        n = struct.unpack_from(">I", d, index)[0]
        self.blocks = [struct.unpack_from(">II", d, index + 4 + 8 * i) for i in range(n)]
        p, trees = names + 4, {}
        for _ in range(struct.unpack_from(">I", d, names)[0]):
            block, size = struct.unpack_from(">IB", d, p)
            trees[bytes(d[p + 5 : p + 5 + size])] = block
            p += 5 + size
        node = struct.unpack_from(">I", d, self.blocks[trees[b"FACETKEYS"]][0] + 8)[0]
        while True:
            o = self.blocks[node][0]
            leaf = struct.unpack_from(">H", d, o)[0]
            if leaf:
                break
            node = struct.unpack_from(">I", d, o + 12)[0]
        self.keys, self.order = {}, []
        while node:
            o = self.blocks[node][0]
            _, count, node, _ = struct.unpack_from(">HHII", d, o)
            for j in range(count):
                k = struct.unpack_from(">I", d, o + 12 + 8 * j + 4)[0]
                off, size = self.blocks[k]
                name = bytes(d[off : off + size]).rstrip(b"\0")
                self.keys[name] = off
                self.order.append(name)

    def __contains__(self, name):
        return name.encode() in self.keys

    def hide(self, name):
        old = name.encode()
        at = self.order.index(old)
        # the tree is searched by order, so the new name keeps the place of the old one
        for last in range(old[-1] - 1, 0x20, -1):
            new = old[:-1] + bytes([last])
            before = self.order[at - 1] if at else b""
            after = self.order[at + 1] if at + 1 < len(self.order) else b"\xff"
            if before < new < after:
                off = self.keys[old]
                self.data[off : off + len(new)] = new
                self.order[at] = new
                return
        raise SystemExit(f"[resources] {name} cannot be renamed in Assets.car")

    def save(self):
        with open(self.path, "wb") as f:
            f.write(self.data)


def pictures(app):
    car = Catalogue(os.path.join(app, "Assets.car"))
    if car.order != sorted(car.order):
        raise SystemExit("[resources] the names of Assets.car are not in the expected order")
    hidden, loose, lost = set(), 0, []
    top = os.path.join(PICTURES, "assets")
    for folder, _, files in os.walk(top):
        for name in sorted(files):
            src = os.path.join(folder, name)
            rel = os.path.relpath(src, PICTURES)
            base, scale = re.fullmatch(r"(.+?)((?:@\dx)?\.png)", rel).groups()
            key = "metro_" + hashlib.sha256(base.encode()).hexdigest()
            if os.path.exists(os.path.join(app, rel)):
                shutil.copyfile(src, os.path.join(app, rel))
                loose += 1
            elif key in car or key in hidden:
                if key not in hidden:
                    car.hide(key)
                    del car.keys[key.encode()]
                    hidden.add(key)
                shutil.copyfile(src, os.path.join(app, key + scale))
            else:
                lost.append(rel)
    for name in ("logo", "clyde", "discord-logo"):
        if name in car:
            car.hide(name)
            hidden.add(name)
        else:
            lost.append(name)
    for name in sorted(os.listdir(os.path.join(PICTURES, "native"))):
        shutil.copyfile(os.path.join(PICTURES, "native", name), os.path.join(app, name))
    car.save()
    say(f"{len(hidden)} pictures of the catalogue and {loose} loose ones replaced")
    if lost:
        say("no longer in this Discord: " + ", ".join(lost))


def icons(app, info):
    folder = os.path.join(PICTURES, "icons")
    names = sorted({re.match(r"[A-Za-z0-9]+?Icon", f).group() for f in os.listdir(folder)})
    for f in os.listdir(folder):
        shutil.copyfile(os.path.join(folder, f), os.path.join(app, f))
    for key, sizes in (("CFBundleIcons", ["60x60"]), ("CFBundleIcons~ipad", ["60x60", "76x76"])):
        # no CFBundleIconName: with it ios takes the icon of Assets.car
        entry = lambda n: {"CFBundleIconFiles": [n + s for s in sizes]}
        info[key] = {
            "CFBundlePrimaryIcon": entry("AppIcon"),
            "CFBundleAlternateIcons": {n: entry(n) for n in names if n != "AppIcon"},
        }
    say(f"the icon and {len(names) - 1} others")


def on_demand(app, info, android):
    """the app store sends these files after the installation, a sideloaded app never gets them"""
    path = os.path.join(app, "OnDemandResources.plist")
    if not os.path.exists(path):
        return
    wanted = {"sounds": info.get("DCDOnDemandSounds", []), "fonts": info.get("DCDOnDemandFonts", [])}
    if android:
        with zipfile.ZipFile(android) as z:
            have = {n.lower(): n for n in z.namelist()}
            for name in wanted["sounds"]:
                src = have.get("res/raw/" + name)
                if src:
                    open(os.path.join(app, name), "wb").write(z.read(src))
            for name in wanted["fonts"]:
                family, weight, style = re.fullmatch(r"(.+)-(\d+)-(.+)\.ttf", name).groups()
                word = next(k for k, v in WEIGHTS.items() if v == int(weight))
                italic = "italic" if style.endswith("italic") else ""
                src = have.get(f"assets/fonts/{family}-{word}{italic}.ttf")
                if src:
                    open(os.path.join(app, name), "wb").write(z.read(src))
    with open(path, "rb") as f:
        resources = plistlib.load(f)
    for tag, names in wanted.items():
        lacking = [n for n in names if not os.path.exists(os.path.join(app, n))]
        if lacking:
            say(f"{tag}: {len(lacking)} of {len(names)} files are missing (give the android app with --android)")
        elif names:
            # a tag the list does not name is looked for in the app itself
            resources["NSBundleResourceRequestTags"].pop(tag, None)
            say(f"{tag}: {len(names)} files put in the app")
    with open(path, "wb") as f:
        plistlib.dump(resources, f, fmt=plistlib.FMT_BINARY)


def describe(app, info):
    info["CFBundleIdentifier"] = BUNDLE_ID
    info["CFBundleDisplayName"] = info["CFBundleName"] = "Celeste"
    info["CelesteVersion"] = VERSION
    # universal links need a paid apple team, a scheme of our own does not
    info["CFBundleURLTypes"] = [{"CFBundleURLName": BUNDLE_ID, "CFBundleURLSchemes": ["celeste"]}]
    info["NSUserActivityTypes"] = [t for t in info.get("NSUserActivityTypes", []) if not t.startswith("com.discord.")]
    for key, value in list(info.items()):
        if key.endswith("UsageDescription"):
            info[key] = value.replace("Discord", "Celeste")
    info["NSUserTrackingUsageDescription"] = "Celeste does not track you."
    info["SENTRY_RELEASE"] = ""


def extensions(app, keep):
    folder = os.path.join(app, "PlugIns")
    if not os.path.isdir(folder):
        return
    if not keep:
        # each of them takes one of the ten names a free apple account has a week, and none works without a paid team
        shutil.rmtree(folder)
        say("the extensions are left out")
        return
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name, "Info.plist")
        with open(path, "rb") as f:
            info = plistlib.load(f)
        info["CFBundleIdentifier"] = info["CFBundleIdentifier"].replace(DISCORD_ID, BUNDLE_ID, 1)
        info["CFBundleDisplayName"] = info.get("CFBundleDisplayName", "").replace("Discord", "Celeste") or "Celeste"
        with open(path, "wb") as f:
            plistlib.dump(info, f, fmt=plistlib.FMT_BINARY)


def group(app):
    """the folder the app shares with its extensions; under discord's name it would be discord's own"""
    old, new = b"group.com.hammerandchisel.discord", b"group.gg.celeste.app.sharedfolder"
    assert len(old) == len(new)
    for path in walk_machos(app):
        with open(path, "rb") as f:
            data = f.read()
        if old + b"\0" in data:
            with open(path, "r+b") as f:
                f.write(data.replace(old + b"\0", new + b"\0"))
            say(f"{os.path.relpath(path, app)}: the shared folder has our name")


def second_client(app):
    """discord's new client is a program of its own that no patch reaches; without it the app starts the usual one"""
    for name in ("PhoenixFatClient.framework", "MuxCore.framework"):
        path = os.path.join(app, "Frameworks", name)
        if os.path.isdir(path):
            shutil.rmtree(path)
            say(f"{name} left out")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("app", help="path to the extracted Discord.app")
    ap.add_argument("--android", help="an android Discord.apk, for the sounds and fonts the app store keeps aside")
    ap.add_argument("--extensions", action="store_true", help="keep the share sheet, the screen broadcast and the lock screen")
    args = ap.parse_args()
    path = os.path.join(args.app, "Info.plist")
    with open(path, "rb") as f:
        info = plistlib.load(f)
    second_client(args.app)
    texts(args.app)
    bundle(args.app)
    pictures(args.app)
    icons(args.app, info)
    on_demand(args.app, info, args.android)
    describe(args.app, info)
    extensions(args.app, args.extensions)
    group(args.app)
    with open(path, "wb") as f:
        plistlib.dump(info, f, fmt=plistlib.FMT_BINARY)
    return 0


if __name__ == "__main__":
    sys.exit(main())
