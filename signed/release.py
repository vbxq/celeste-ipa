#!/usr/bin/env python3
"""The signed list of a release. The same file in celeste-patcher, celeste-ipa and the desktop's sources.
release.py keys                                      makes the two keys, once, and writes their public halves in keys.txt
release.py script CELESTE.JS FOLDER [spare]          the script and a list of its own, for the inside of CelesteXposed.apk
release.py sign PRODUCT VERSION FOLDER [spare]       writes celeste.json and celeste.json.sig in FOLDER
release.py verify PRODUCT FOLDER                     reads FOLDER as an installed Celeste would
release.py publish PRODUCT VERSION FOLDER [spare] [nomac] [send]   everything above, then GitHub when the last word is send
release.py get PRODUCT NAME FILE                     one file of the newest release, once it is seen to be ours
release.py served PRODUCT                            the same reading, of what GitHub gives everybody now
"""
import datetime, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, time, urllib.error, urllib.request, zipfile

HERE = pathlib.Path(__file__).resolve().parent
# a trial has keys of its own, beside the ones of our releases
KEYS = pathlib.Path(os.environ.get("CELESTE_TRIAL_KEYS", HERE / "keys.txt"))
VAULT = pathlib.Path(os.environ.get("CELESTE_KEYS", pathlib.Path.home() / "celeste-cles"))
# keys that no client takes any more, one a line, the oldest first: a release that still bears one can be followed
FORMER = HERE / "former.txt"
GITHUB = "https://github.com"
MAIN, SPARE = "release.key", "release-spare.key"
LIST, SIGNATURE = "celeste.json", "celeste.json.sig"
# what openssl puts before the 32 bytes of a public key
SPKI = bytes.fromhex("302a300506032b6570032100")
CERTIFICATE = "196a2ee1bc3694466b63a69deb8b4c51dadb675aeee8d6969ebeec496a07b937"
SETUPS = {"win": "CelesteSetup.exe", "mac": "celeste-mac", "linux": "Celeste.AppImage"}
PRODUCTS = {
    "android": ("vbxq/celeste-patcher", "v{0}", ["celeste.js", "CelesteManager.apk", "CelesteXposed.apk"]),
    "ios": ("vbxq/celeste-ipa", "v{0}", ["Celeste.ipa", "celeste-ios-{0}.zip", "source.json"]),
    "desktop": ("vbxq/celeste-desktop", "Celeste {0}", [*SETUPS.values(), "Celeste.dmg", "celeste.deb", "install.sh", "uninstall.sh"]),
}
# only GitHub has a Mac: without two builds that agree these are those of an earlier release, given beside the list and not named in it
MAC = ["celeste-mac", "Celeste.dmg"]


class Wrong(Exception):
    pass


def need(yes, why):
    if not yes:
        raise Wrong(why)


def openssl(*words, data=None):
    return subprocess.run(["openssl", *map(str, words)], input=data, capture_output=True, check=True).stdout


def names_of(product, version, mac=True):
    return [n.format(version) for n in PRODUCTS[product][2] if mac or n not in MAC]


def public_keys():
    return [bytes.fromhex(line) for line in KEYS.read_text().split()]


def public_half(private):
    der = openssl("pkey", "-in", private, "-pubout", "-outform", "DER")
    need(len(der) == 44 and der.startswith(SPKI), "this is no Ed25519 key")
    return der[12:]


def make_keys():
    os.makedirs(VAULT, mode=0o700, exist_ok=True)
    need(os.stat(VAULT).st_mode & 0o077 == 0, f"{VAULT} is open to others")
    halves = []
    for name in (MAIN, SPARE):
        # never over a key that is there
        out = os.open(VAULT / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(out, "wb") as file:
            subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519"], stdout=file, stderr=subprocess.DEVNULL, check=True)
        halves.append(public_half(VAULT / name).hex())
    KEYS.write_text("\n".join(halves) + "\n")
    print(KEYS.read_text(), end="")


def signature(private, data):
    with tempfile.TemporaryDirectory() as work:
        path = pathlib.Path(work) / "list"
        path.write_bytes(data)
        return openssl("pkeyutl", "-sign", "-inkey", private, "-rawin", "-in", path)


def is_signed(key, data, sign):
    with tempfile.TemporaryDirectory() as work:
        work = pathlib.Path(work)
        for name, held in (("key", SPKI + key), ("list", data), ("sig", sign)):
            (work / name).write_bytes(held)
        done = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", work / "key", "-keyform", "DER", "-rawin", "-in", work / "list", "-sigfile", work / "sig"], capture_output=True)
        return done.returncode == 0


def opened(data, sign, product, keys=None):
    """the list, and the place of the key that signed it"""
    sign = sign.decode("ascii", "replace").strip()
    need(re.fullmatch("[0-9a-f]{128}", sign), "the signature is not 64 bytes")
    rank = next((n for n, key in enumerate(keys or public_keys()) if is_signed(key, data, bytes.fromhex(sign))), None)
    need(rank is not None, "no key of ours signed this list")
    held = json.loads(data)
    need(held["product"] == product, f"this list is for {held['product']}")
    need(re.fullmatch(r"\d+\.\d+\.\d+", held["version"]), "the version is not three numbers")
    return held, rank


def order(version):
    return tuple(map(int, version.split(".")))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tool(name):
    found = sorted(pathlib.Path(os.environ.get("ANDROID_HOME", pathlib.Path.home() / "Android/Sdk")).glob(f"build-tools/*/{name}"))
    need(found, f"{name} of the Android tools is not here")
    return found[-1]


def number(path):
    """the file's own number: the script's, or the one Android compares"""
    if path.name == "celeste.js":
        found = re.findall(rb"celeste-script:(\d+)", path.read_bytes())
        need(len(set(found)) == 1, "the script does not say its number")
        return int(found[0])
    if path.suffix == ".apk":
        said = subprocess.run([tool("aapt2"), "dump", "badging", path], capture_output=True, text=True, check=True).stdout
        return int(re.search(r"versionCode='(\d+)'", said)[1])
    return None


def inside(path):
    """the bytes in which a program keeps the public keys"""
    if path.suffix == ".apk":
        with zipfile.ZipFile(path) as apk:
            return b"".join(apk.read(n) for n in apk.namelist() if n.endswith(".dex"))
    if path.suffix == ".ipa":
        with zipfile.ZipFile(path) as ipa:
            return b"".join(ipa.read(n) for n in ipa.namelist() if n.endswith("/CelestePatch.dylib"))
    return path.read_bytes()


def look_at_files(product, version, folder, mac):
    """what is wrong with these files whatever signs them"""
    names = names_of(product, version)
    found = sorted(p.name for p in folder.iterdir() if p.name not in (LIST, SIGNATURE))
    need(found == sorted(names), f"the folder holds {found}, a release is {sorted(names)}")
    programs = {"android": ["CelesteManager.apk", "CelesteXposed.apk"], "ios": ["Celeste.ipa"], "desktop": [n for n in SETUPS.values() if mac or n not in MAC]}[product]
    for name in programs:
        held = inside(folder / name)
        need(all(key.hex().encode() in held for key in public_keys()), f"{name} was built without the keys of keys.txt")
    if product == "android":
        for name in programs:
            said = subprocess.run([tool("apksigner"), "verify", "--print-certs", folder / name], capture_output=True, text=True, check=True).stdout
            need(re.findall(r"certificate SHA-256 digest: (\w+)", said) == [CERTIFICATE], f"{name} has not our certificate")
        with zipfile.ZipFile(folder / "CelesteXposed.apk") as apk:
            held = {n: apk.read(f"assets/script/{n}") for n in ("celeste.js", LIST, SIGNATURE)}
        need(held["celeste.js"] == (folder / "celeste.js").read_bytes(), "the module carries another script")
        inner, _ = opened(held[LIST], held[SIGNATURE], "android-script")
        need(inner["files"][0]["sha256"] == digest(held["celeste.js"]), "the script inside the module is not the one that was signed")
    if product == "ios":
        entry = json.loads((folder / "source.json").read_text())["apps"][0]["versions"][0]
        need(entry["sha256"] == digest((folder / "Celeste.ipa").read_bytes()), "source.json speaks of another Celeste.ipa")
    if product == "desktop":
        for name in programs:
            need(version.encode() in inside(folder / name), f"{name} does not say {version}")
        text = (folder / "install.sh").read_text()
        for name in ("celeste-mac", "Celeste.AppImage"):
            need(digest((folder / name).read_bytes()) in text, f"install.sh does not hold the sum of {name}")
    # nothing of the machine that built it, and nothing that opens a door
    for path in folder.iterdir():
        if product == "desktop" and re.search(rb"(?i)/home/|/Users/|[a-z]:\\(users|a)\\|runneradmin|vbxq@|gh[pousr]_[A-Za-z0-9]{20}|BEGIN [A-Z ]*PRIVATE KEY", path.read_bytes().replace(b"\0", b"")):
            raise Wrong(f"{path.name} says too much")


def entry_of(path):
    data = path.read_bytes()
    own = number(path)
    return {"name": path.name, "size": len(data), "sha256": digest(data)} | ({"number": own} if own is not None else {})


def give_list(held, folder, private):
    data = (json.dumps(held, indent=1) + "\n").encode()
    (folder / LIST).write_bytes(data)
    (folder / SIGNATURE).write_text(signature(private, data).hex() + "\n")


def write_script(script, folder, private):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "celeste.js").write_bytes(script.read_bytes())
    entry = entry_of(folder / "celeste.js")
    give_list({"product": "android-script", "version": f"0.0.{entry['number']}", "date": datetime.date.today().isoformat(), "files": [entry]}, folder, private)


def write_list(product, version, folder, private, mac=True):
    need(re.fullmatch(r"\d+\.\d+\.\d+", version), "the version is not three numbers")
    files = [entry_of(folder / name) for name in names_of(product, version, mac)]
    held = {"product": product, "version": version, "date": datetime.date.today().isoformat(), "files": files}
    if product == "desktop":
        # what 1.0.0 and 1.0.1 read
        base = f"https://github.com/{PRODUCTS[product][0]}/releases/download/v{version}/"
        by_name = {f["name"]: f for f in files}
        held["setup"] = {system: {"name": n, "url": base + n, "sha256": by_name[n]["sha256"], "size": by_name[n]["size"]} for system, n in SETUPS.items() if n in by_name}
    give_list(held, folder, private)


def is_whole(entry, data):
    return len(data) == entry["size"] and digest(data) == entry["sha256"]


def verify(product, folder, version=None):
    held, rank = opened((folder / LIST).read_bytes(), (folder / SIGNATURE).read_bytes(), product)
    need(version in (None, held["version"]), f"the list is for {held['version']}")
    for entry in held["files"]:
        data = (folder / entry["name"]).read_bytes()
        need(is_whole(entry, data), f"{entry['name']} is not the one that was signed")
    names = {entry["name"] for entry in held["files"]} | {LIST, SIGNATURE}
    beside = {p.name for p in folder.iterdir()} - names
    need(not beside or product == "desktop" and beside == set(MAC), f"the list does not name {sorted(beside)}")
    return held, rank


def fetch(address):
    request = urllib.request.Request(address, headers={"User-Agent": "Celeste", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read()


def served_list(product):
    """the list everybody gets now, or None before the first signed release"""
    base = f"{GITHUB}/{PRODUCTS[product][0]}/releases/latest/download/"
    former = [bytes.fromhex(line) for line in FORMER.read_text().split()] if FORMER.exists() else []
    try:
        held, rank = opened(fetch(base + LIST), fetch(base + SIGNATURE), product, former + public_keys())
        return held, rank - len(former)
    except urllib.error.HTTPError as answer:
        if answer.code == 404:
            return None
        raise


def served(product):
    now = served_list(product)
    need(now, "the newest release on GitHub is not signed")
    base = f"{GITHUB}/{PRODUCTS[product][0]}/releases/"
    for entry in now[0]["files"]:
        for place in (f"download/v{now[0]['version']}/", "latest/download/"):
            data = fetch(base + place + entry["name"])
            need(is_whole(entry, data), f"{place}{entry['name']} is not the one that was signed")
    return now


def get(product, name, to):
    now = served_list(product)
    need(now, "the newest release on GitHub is not signed")
    entry = next(f for f in now[0]["files"] if f["name"] == name)
    data = fetch(f"{GITHUB}/{PRODUCTS[product][0]}/releases/download/v{now[0]['version']}/{name}")
    need(is_whole(entry, data), f"{name} is not the one that was signed")
    pathlib.Path(to).write_bytes(data)


def github(*words):
    return subprocess.run(["gh", *map(str, words)], capture_output=True, text=True, check=True).stdout.strip()


def follows(held, rank, before):
    """a client that holds the release of before takes this one"""
    if before is None:
        return
    old, old_rank = before
    need(rank >= old_rank, "the last release was signed by the spare key: the first one is not taken any more")
    need(order(held["version"]) > order(old["version"]), f"{old['version']} is out already")
    numbers = {f["name"]: f for f in old["files"] if "number" in f}
    for entry in held["files"]:
        was = numbers.get(entry["name"])
        if was and was["sha256"] != entry["sha256"] and rank == old_rank:
            need(entry["number"] > was["number"], f"{entry['name']} changed and still says {was['number']}: nobody would take it")


def publish(product, version, folder, private, send, mac=True):
    need("CELESTE_TRIAL_KEYS" not in os.environ, "the keys of a trial sign no release")
    repository, title, _ = PRODUCTS[product]
    look_at_files(product, version, folder, mac)
    write_list(product, version, folder, private, mac)
    held, rank = verify(product, folder, version)
    follows(held, rank, served_list(product))
    last = json.loads(github("release", "view", "-R", repository, "--json", "tagName"))["tagName"].lstrip("v")
    need(order(version) > order(last), f"{last} is out already")
    if not send:
        return print(f"{product} {version} is signed and right, nothing was sent")
    # the commit these files are of; the desktop's sources are in another repository
    target = "main" if product == "desktop" else subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    tag, files = f"v{version}", sorted(folder.iterdir())
    github("release", "create", tag, "-R", repository, "--title", title.format(version), "--target", target, "--notes", "", "--draft", *files)
    # what GitHub kept is read back before anybody sees it
    with tempfile.TemporaryDirectory() as work:
        github("release", "download", tag, "-R", repository, "-D", work)
        verify(product, pathlib.Path(work), version)
    github("release", "edit", tag, "-R", repository, "--draft=false", "--latest")
    end = time.monotonic() + 120
    while True:
        try:
            now, _ = served(product)
            need(now["version"] == version, f"GitHub still gives {now['version']}")
            return print(f"{product} {version} is out, and is what GitHub gives")
        except (Wrong, urllib.error.URLError):
            if time.monotonic() > end:
                raise
            time.sleep(5)


def main(words):
    send = words[-1:] == ["send"]
    words = words[:-1] if send else words
    mac = words[-1:] != ["nomac"]
    words = words if mac else words[:-1]
    private = VAULT / (SPARE if words[-1:] == ["spare"] else MAIN)
    words = words[:-1] if words[-1:] == ["spare"] else words
    match words:
        case ["keys"]:
            make_keys()
        case ["script", script, folder]:
            write_script(pathlib.Path(script), pathlib.Path(folder), private)
        case ["sign", product, version, folder]:
            write_list(product, version, pathlib.Path(folder), private)
            verify(product, pathlib.Path(folder), version)
        case ["verify", product, folder]:
            held, rank = verify(product, pathlib.Path(folder))
            print(f"{product} {held['version']}, signed by key {rank + 1}")
        case ["publish", product, version, folder]:
            publish(product, version, pathlib.Path(folder), private, send, mac)
        case ["get", product, name, to]:
            get(product, name, to)
        case ["served", product]:
            held, rank = served(product)
            print(f"{product} {held['version']} of {held['date']}, signed by key {rank + 1}, {len(held['files'])} files")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Wrong as why:
        sys.exit(f"REFUSED: {why}")
