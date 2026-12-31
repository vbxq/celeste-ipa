#!/usr/bin/env python3
"""python3 -m unittest signed/test_release.py : release.py judges cases.json as the clients do, and refuses to give out what is not right"""
import json, os, pathlib, shutil, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import release

CASES = json.loads(pathlib.Path(__file__).with_name("cases.json").read_text())


def taken(case):
    keys = [bytes.fromhex(k) for k in CASES["keys"]]
    try:
        held, rank = release.opened(case["list"].encode(), case["signature"].encode(), CASES["product"], keys)
        entry = next(f for f in held["files"] if f["name"] == CASES["file"])
    except (release.Wrong, ValueError, KeyError, TypeError, StopIteration):
        return False
    body, before = case["body"].encode(), case["held"]
    if before and (rank, entry["number"]) <= (before["rank"], before["number"]):
        return False
    return len(body) == entry["size"] and release.digest(body) == entry["sha256"]


class Judged(unittest.TestCase):
    def test_every_case(self):
        for case in CASES["cases"]:
            with self.subTest(case["name"]):
                self.assertEqual(taken(case), case["take"])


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

    def publish(self, version="1.0.2", send=True, key=release.MAIN):
        with mock.patch("builtins.print"):
            release.publish("desktop", version, self.folder, self.vault / key, send)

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
