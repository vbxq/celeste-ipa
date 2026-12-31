#!/usr/bin/env python3
"""on a mac: starts of the app one after the other, while the newest release changes (python3 tests/script_test.py)"""
import functools
import http.server
import json
import os
import pathlib
import plistlib
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "signed"))
import make_cases
import release

PORT = 8737


def build(work, keys):
    app = work / "Test.app/Contents"
    (app / "MacOS").mkdir(parents=True)
    (app / "Resources").mkdir()
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "test", "CFBundleIdentifier": "gg.celeste.test"}))
    (app / "Resources/celeste.js").write_text("shipped // celeste-script:9\n")
    (work / "keys.h").write_text("#define CELESTE_KEYS " + ", ".join(f'"{k.hex()}"' for k in keys) + "\n")
    patch = ROOT / "CelestePatch"
    flags = ["-Wall", "-Werror", f"-I{work}", f"-I{patch}", "-fsanitize=address"]
    for source, extra in (("signed.c", []), ("Site.m", ["-fobjc-arc"])):
        subprocess.run(["clang", *flags, *extra, "-c", patch / source, "-o", work / (source + ".o")], check=True)
    subprocess.run(["clang++", *flags, "-std=c++20", "-fobjc-arc", f'-DCELESTE_RELEASES=@"http://127.0.0.1:{PORT}/"', ROOT / "tests/script_test.mm",
                    work / "signed.c.o", work / "Site.m.o", "-framework", "Foundation", "-o", app / "MacOS/test"], check=True)
    return app / "MacOS/test"


class Site:
    def __init__(self, folder):
        self.folder = folder
        (folder / "latest/download").mkdir(parents=True)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=folder))
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def out(self, version, number, by, given=None, sign=None):
        """the newest release is now this one; given: what the address of the script answers instead of the signed one"""
        body = f"release {version} // celeste-script:{number}\n"
        entry = {"name": "celeste.js", "size": len(body), "sha256": release.digest(body.encode()), "number": number}
        data = (json.dumps({"product": "android", "version": version, "date": "2026-12-31", "files": [entry]}, indent=1) + "\n").encode()
        (self.folder / "latest/download/celeste.json").write_bytes(data)
        (self.folder / "latest/download/celeste.json.sig").write_text(sign if sign is not None else release.signature(by, data).hex() + "\n")
        (self.folder / f"download/v{version}").mkdir(parents=True, exist_ok=True)
        (self.folder / f"download/v{version}/celeste.js").write_text(body if given is None else given)


def main():
    work = pathlib.Path(tempfile.mkdtemp())
    (first, a), (spare, b), (other, _) = (make_cases.key(w, work) for w in ("first", "spare", "other"))
    program, site = build(work, [a, b]), Site(work / "site")
    wrong = []

    def start(what, runs, keeps, starts=0):
        done = subprocess.run([program], capture_output=True, text=True, env=os.environ | {"HOME": str(work), "CFFIXED_USER_HOME": str(work), "STARTS": str(starts)})
        said = done.stdout.split("\n")[:2]
        good = len(said) == 2 and said[0].startswith(runs) and said[1] == keeps
        if not good:
            wrong.append(what)
        print("ok  " if good else "FAIL", what, said, "" if good else done.stderr[-1500:], flush=True)

    start("no release at all", "shipped", "none")
    site.out("1.2.0", 9, first)
    start("a release with the script the app has", "shipped", "none")
    site.out("1.2.1", 10, first)
    start("a newer script comes behind", "shipped", "10")
    start("and runs at the next start", "release 1.2.1", "10")
    for what, how in {
        "another script": {"given": "release 1.2.2 // celeste-script:11!"},
        "another key": {"by": other},
        "no signature": {"sign": ""},
        "a script that was cut": {"given": "release"},
        "an answer that is too long": {"given": "x" * 5_000_000},
    }.items():
        site.out("1.2.2", 11, **{"by": first} | how)
        start(what, "release 1.2.1", "10")
    site.out("1.2.0", 9, first)
    start("an old release again", "release 1.2.1", "10")
    site.out("1.2.2", 11, first)
    start("the right one", "release 1.2.1", "11")
    kept = next(p for p in work.rglob("*-celeste.js"))
    kept.write_text(kept.read_text().replace("release", "changed"))
    start("what is kept was changed", "shipped", "11")
    site.out("1.2.3", 8, spare)
    start("the spare key, with a lower number", "release 1.2.2", "8")
    site.out("9.9.9", 900, first)
    start("the first key after it", "release 1.2.3", "8")
    start("the same, after three starts that did not last", "shipped", "none", starts=3)
    start("and at the start after", "shipped", "none")
    (program.parent.parent / "Resources/celeste.js").write_text("newer app // celeste-script:20\n")
    start("the same, in a newer app", "newer app", "none")
    site.out("9.9.10", 21, spare)
    start("the spare key again", "newer app", "21")
    print("wrong:", len(wrong))
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
