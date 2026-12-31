#!/usr/bin/env python3
"""python3 -m unittest signed/test_release.py : release.py judges cases.json as the clients do, and refuses to give out what is not right"""
import http.server, json, os, pathlib, shutil, sys, tempfile, threading, unittest, urllib.error
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import release

CASES = json.loads(pathlib.Path(__file__).with_name("cases.json").read_text())


def taken(case):
    """what publish itself says of a release that would follow the one that is held"""
    keys = [bytes.fromhex(k) for k in CASES["keys"]]
    try:
        held, rank = release.opened(case["list"].encode(), case["signature"].encode(), CASES["product"], keys)
        before = case["held"] and release.opened(case["held"]["list"].encode(), case["held"]["signature"].encode(), CASES["product"], keys)
        release.follows(held, rank, before)
        entry = next(f for f in held["files"] if f["name"] == CASES["file"])
    except (release.Wrong, ValueError, KeyError, TypeError, StopIteration):
        return False
    return release.is_whole(entry, case["body"].encode())


class Judged(unittest.TestCase):
    def test_every_case(self):
        for case in CASES["cases"]:
            with self.subTest(case["name"]):
                self.assertEqual(taken(case), case["take_by_version"])


class GitHub(unittest.TestCase):
    """what the addresses of GitHub may answer, asked of a server of this computer"""

    def setUp(self):
        self.answers = {}
        answers = self.answers

        class Hand(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code, body = answers.get(self.path.rsplit("/", 1)[-1], (404, b"Not Found"))
                self.send_response(code)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hand)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.enterContext(mock.patch.object(release, "GITHUB", f"http://127.0.0.1:{server.server_port}"))
        self.enterContext(mock.patch.object(release, "public_keys", lambda: [bytes.fromhex(k) for k in CASES["keys"]]))
        good = CASES["cases"][0]
        self.answers |= {"celeste.json": (200, good["list"].encode()), "celeste.json.sig": (200, good["signature"].encode())}

    def test_a_list_that_is_there(self):
        self.assertEqual(release.served_list("android")[0]["version"], "1.2.3")

    def test_no_list_yet(self):
        del self.answers["celeste.json"]
        self.assertIsNone(release.served_list("android"))

    def test_another_error_is_not_no_list(self):
        self.answers["celeste.json"] = (403, b"rate limit")
        with self.assertRaises(urllib.error.HTTPError):
            release.served_list("android")

    def test_a_page_instead_of_a_list(self):
        self.answers |= {"celeste.json": (200, b"<html>"), "celeste.json.sig": (200, b"<html>")}
        with self.assertRaises(release.Wrong):
            release.served_list("android")

    def test_a_file_that_is_not_the_signed_one(self):
        self.answers |= {"celeste.js": (200, b"other"), "Other.apk": (200, b"o")}
        with self.assertRaisesRegex(release.Wrong, "is not the one that was signed"):
            release.served("android")

    def test_a_release_of_a_key_that_was_retired_can_be_followed(self):
        first, spare = CASES["keys"]
        with tempfile.TemporaryDirectory() as work, mock.patch.object(release, "public_keys", lambda: [bytes.fromhex(spare)]):
            with self.assertRaises(release.Wrong):
                release.served_list("android")
            (pathlib.Path(work) / "former").write_text(first)
            with mock.patch.object(release, "FORMER", pathlib.Path(work) / "former"):
                self.assertEqual(release.served_list("android")[1], -1)


class Published(unittest.TestCase):
    """a release of the desktop made of small files, with keys made for this test"""

    def setUp(self):
        work = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.multiple(release, VAULT=work / "vault", KEYS=work / "keys.txt"))
        with mock.patch("builtins.print"):
            release.make_keys()
        self.vault, self.folder = work / "vault", work / "out"
        self.folder.mkdir()
        words = release.KEYS.read_bytes()
        for name in release.PRODUCTS["desktop"][2]:
            (self.folder / name).write_bytes(name.encode() + b" 1.0.2 " + words)
        self.pin()
        self.sent = []
        self.now = None
        self.enterContext(mock.patch.object(release, "github", self.github))
        self.enterContext(mock.patch.object(release, "served_list", lambda product: self.now))
        self.enterContext(mock.patch.object(release, "served", lambda product: release.verify(product, self.folder)))

    def pin(self):
        sums = [release.digest((self.folder / n).read_bytes()) for n in ("celeste-mac", "Celeste.AppImage")]
        (self.folder / "install.sh").write_text("\n".join(sums))

    def github(self, *words):
        if words[:2] == ("release", "view"):
            return '{"tagName": "v1.0.1"}'
        if words[:2] == ("release", "download"):
            for path in self.folder.iterdir():
                shutil.copy(path, words[-1])
            if self.spoils:
                (pathlib.Path(words[-1]) / "celeste.deb").write_bytes(b"cut")
        self.sent.append(words[1] + (" open" if "--draft=false" in words else ""))
        return ""

    spoils = False

    def publish(self, version="1.0.2", send=True, key=release.MAIN, mac=True):
        with mock.patch("builtins.print"):
            release.publish("desktop", version, self.folder, self.vault / key, send, mac)

    def refused(self, why, **how):
        with self.assertRaisesRegex(release.Wrong, why):
            self.publish(**how)
        self.assertNotIn("edit open", self.sent)

    def test_a_right_one_goes_out_once_read_back(self):
        self.publish()
        self.assertEqual(self.sent, ["create", "download", "edit open"])

    def test_nothing_is_sent_without_the_word(self):
        self.publish(send=False)
        self.assertEqual(self.sent, [])

    def test_a_mac_file_that_is_not_ours_to_sign_is_not_in_the_list(self):
        (self.folder / "celeste-mac").write_bytes(b"1.0.1")
        self.pin()
        self.publish(mac=False)
        held = json.loads((self.folder / release.LIST).read_text())
        self.assertEqual(sorted(held["setup"]), ["linux", "win"])
        self.assertFalse(set(release.MAC) & {f["name"] for f in held["files"]})
        self.assertEqual(self.sent, ["create", "download", "edit open"])

    def test_a_mac_file_of_before_is_not_signed_as_new(self):
        (self.folder / "celeste-mac").write_bytes(b"1.0.1")
        self.pin()
        self.refused("without the keys")

    def test_a_missing_file(self):
        (self.folder / "celeste.deb").unlink()
        self.refused("the folder holds")

    def test_a_program_that_does_not_check(self):
        (self.folder / "CelesteSetup.exe").write_bytes(b"1.0.2")
        self.refused("without the keys")

    def test_an_install_line_for_other_files(self):
        (self.folder / "celeste-mac").write_bytes((self.folder / "celeste-mac").read_bytes() + b"!")
        self.refused("install.sh does not hold")

    def test_a_program_that_says_too_much(self):
        (self.folder / "celeste.deb").write_bytes(b"/home/somebody/x")
        self.refused("says too much")

    def test_a_version_that_is_out(self):
        self.now = ({"version": "1.0.2", "files": []}, 0)
        self.refused("is out already")

    def test_the_first_key_after_the_spare_one(self):
        self.now = ({"version": "1.0.1", "files": []}, 1)
        self.refused("spare key")
        self.publish(key=release.SPARE)

    def test_a_key_the_clients_do_not_know(self):
        release.KEYS.write_text("\n".join("11" * 32 for _ in range(2)))
        self.refused("without the keys")

    def test_what_github_kept_is_read_before_it_is_opened(self):
        self.spoils = True
        self.refused("is not the one that was signed")

    def test_a_changed_file_that_keeps_its_number(self):
        new = {"version": "1.2.3", "files": [{"name": "celeste.js", "sha256": "b", "number": 9}]}
        old = {"version": "1.2.2", "files": [{"name": "celeste.js", "sha256": "a", "number": 9}]}
        with self.assertRaisesRegex(release.Wrong, "nobody would take it"):
            release.follows(new, 0, (old, 0))

    def test_a_key_is_never_written_over(self):
        with self.assertRaises(FileExistsError):
            release.make_keys()

    def test_the_keys_are_for_their_owner_alone(self):
        for name in (release.MAIN, release.SPARE):
            self.assertEqual(os.stat(self.vault / name).st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
