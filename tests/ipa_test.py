#!/usr/bin/env python3
"""what can be known of a built Celeste.ipa without a telephone: tests/ipa_test.py Celeste.ipa"""
import hashlib
import json
import os
import plistlib
import re
import struct
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.dont_write_bytecode = True

import hermes_text  # noqa: E402
import macho_check  # noqa: E402
import resources  # noqa: E402

failed = 0


def check(what, right, seen=""):
    global failed
    failed += not right
    print(("ok    " if right else "FAIL  ") + what + (f": {seen}" if seen != "" else ""))


def load_commands(path):
    with open(path, "rb") as f:
        raw = f.read()
    p, out = 32, {"load": [], "weak": [], "rpath": [], "minos": None, "sign": None, "end": 0, "size": len(raw)}
    for _ in range(struct.unpack_from("<I", raw, 16)[0]):
        cmd, size = struct.unpack_from("<II", raw, p)
        text = lambda: raw[p + struct.unpack_from("<I", raw, p + 8)[0] : p + size].split(b"\0")[0].decode()
        if cmd in (0xC, 0x8000001F):
            out["load"].append(text())
        elif cmd == 0x80000018:
            out["weak"].append(text())
        elif cmd == 0x8000001C:
            out["rpath"].append(text())
        elif cmd == 0x32:
            v = struct.unpack_from("<I", raw, p + 12)[0]
            out["minos"] = f"{v >> 16}.{v >> 8 & 255}"
        elif cmd == 0x1D:
            out["sign"] = struct.unpack_from("<II", raw, p + 8)
        elif cmd == 0x19:
            off, length = struct.unpack_from("<QQ", raw, p + 40)
            out["end"] = max(out["end"], off + length)
        p += size
    out["raw"] = raw
    return out


def pages_match(m):
    """the hashes of the code directory against the bytes of the file"""
    raw, (off, _) = m["raw"], m["sign"]
    blobs = struct.unpack_from(">I", raw, off + 8)[0]
    good = 0
    for i in range(blobs):
        kind, at = struct.unpack_from(">II", raw, off + 12 + 8 * i)
        d = off + at
        if struct.unpack_from(">I", raw, d)[0] != 0xFADE0C02:
            continue
        hashes, _, _, slots, limit = struct.unpack_from(">5I", raw, d + 16)
        size, algo, _, page = struct.unpack_from("4B", raw, d + 36)
        new = {1: hashlib.sha1, 2: hashlib.sha256}[algo]
        for n in range(slots):
            block = raw[n << page : min((n + 1) << page, limit)]
            if new(block).digest()[:size] != raw[d + hashes + n * size : d + hashes + (n + 1) * size]:
                return False
        good += 1
    return good > 0


def main():
    with zipfile.ZipFile(sys.argv[1]) as z, tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(sys.argv[1]))) as tmp:
        names = z.namelist()
        check("every file of the archive reads back", z.testzip() is None, len(names))
        check("only Payload/Discord.app", all(n.startswith("Payload/Discord.app") or n == "Payload/" for n in names))
        modes = {n: z.getinfo(n).external_attr >> 16 for n in names}
        check("the program may be run", modes["Payload/Discord.app/Discord"] & 0o111 == 0o111)
        z.extractall(tmp)
        app = os.path.join(tmp, "Payload", "Discord.app")
        with open(os.path.join(app, "Info.plist"), "rb") as f:
            info = plistlib.load(f)
        check("name and identifier", (info["CFBundleDisplayName"], info["CFBundleIdentifier"]) == ("Celeste", "gg.celeste.app"))
        check("no question speaks of Discord", not [k for k, v in info.items() if k.endswith("UsageDescription") and "Discord" in v])
        check("links celeste://", info["CFBundleURLTypes"][0]["CFBundleURLSchemes"] == ["celeste"])

        code = {os.path.relpath(p, app): load_commands(p) for p in macho_check.walk_machos(app)}
        check("programs and libraries", len(code) >= 8, len(code))
        check("none is encrypted", not [p for p in code if any(i["cryptid"] for i in macho_check.inspect(os.path.join(app, p)))])
        for path, m in sorted(code.items()):
            lost = []
            for lib in m["load"]:
                if lib.startswith("@"):
                    tail = re.sub(r"^@(?:rpath|executable_path/(?:\.\./\.\./)?Frameworks|loader_path)/", "", lib)
                    if not os.path.exists(os.path.join(app, "Frameworks", tail)):
                        lost.append(lib)
            check(f"{path}: finds its libraries, is signed as it is", not lost and m["sign"] and pages_match(m), lost or f"ios {m['minos']}")
            check(f"{path}: its signature ends the file", sum(m["sign"]) == m["size"] == m["end"])
        main_code = code["Discord"]
        check("the patch is loaded", "@executable_path/Frameworks/CelestePatch.dylib" in main_code["load"])
        check("and in every extension", all(any(d.endswith("/CelestePatch.dylib") for d in m["load"]) for p, m in code.items() if p.startswith("PlugIns/")))
        check("the engine is called where the patch calls it", macho_check.evaluates_at(os.path.join(app, "Discord")) == 8)
        check("the app and the patch agree on the oldest ios", info["MinimumOSVersion"] == code["Frameworks/CelestePatch.dylib"]["minos"] == main_code["minos"],
              info["MinimumOSVersion"])
        check("nothing of Discord's team in what is signed", all(b"53Q6R32WPB." not in m["raw"][m["sign"][0] :] for m in code.values()))
        check("no folder shared with Discord", all(b"group.com.hammerandchisel.discord" not in m["raw"] for m in code.values()))
        for cls in ("RCTHost", "DCDLinkingModule", "RNCClipboard", "RCTClipboard", "AppsFlyerLib"):
            check(f"the class {cls} the patch asks for", b"\0" + cls.encode() + b"\0" in main_code["raw"])
        for name in ("instance:didInitializeRuntime:", "openURLString:options:resolve:reject:", "startWithCompletionHandler:"):
            check(f"the method {name}", b"\0" + name.encode() + b"\0" in main_code["raw"])
        check("Discord's new client is not in it", not os.path.exists(os.path.join(app, "Frameworks", "PhoenixFatClient.framework")))

        with open(os.path.join(app, "main.jsbundle"), "rb") as f:
            bundle = hermes_text.Bundle(f.read())
        changed, _ = hermes_text.names(bundle, False)
        check("no sentence of the bundle still says Discord", not changed, len(bundle.strings))
        check("the names of the bundle have their hashes", all(struct.unpack_from("<I", bundle.data, at)[0] == bundle.hash(s) for s, at in bundle.hashes.items()))
        with open(os.path.join(app, "metro_deflated_assets.pack"), "rb") as f:
            data = f.read()
        said = files = 0
        for i in range(struct.unpack_from("<I", data, 4)[0]):
            _, off, size = struct.unpack_from("<QII", data, 8 + 16 * i)
            raw = resources.unpack(data[off : off + size])
            json.loads(raw)
            files += 1
            said += len(re.findall(rb"Discord|Nitro", raw))
        check("the texts of every language read back, none says Discord or Nitro", not said, files)
        keys = [struct.unpack_from("<Q", data, 8 + 16 * i)[0] for i in range(files)]
        check("the texts are in the order they are searched in", keys == sorted(keys))

        wanted = []
        for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
            for entry in [info[key]["CFBundlePrimaryIcon"], *info[key]["CFBundleAlternateIcons"].values()]:
                check_name = "CFBundleIconName" in entry
                wanted += ["76x76@2x~ipad" in f and f or f for f in entry["CFBundleIconFiles"]]
                if check_name:
                    check("no icon is taken from the catalogue", False, entry)
        there = os.listdir(app)
        check("every icon has its file", all(any(f.startswith(w + "@") for f in there) for w in wanted), len(set(wanted)))
        car = resources.Catalogue(os.path.join(app, "Assets.car"))
        loose = {re.sub(r"(@\dx)?\.png$", "", f) for f in there if f.endswith(".png")}
        check("the first page's fox is found before Discord's logo", "logo" in loose and "logo" not in car)
        check("every picture put in the app is found", not [n for n in loose if n in car], len(loose))
        check("the catalogue is still searched in order", car.order == sorted(car.order), len(car.order))
        lacking = [f for f in info["DCDOnDemandSounds"] + info["DCDOnDemandFonts"] if f not in there]
        check("sounds and fonts", not lacking, lacking or "all")
        with open(os.path.join(app, "celeste.js")) as f:
            check("the script says its number", re.search(r"celeste-script:\d+", f.read()) is not None)
    print("FAILED" if failed else "GREEN", failed)
    return failed != 0


if __name__ == "__main__":
    sys.exit(main())
