#!/usr/bin/env python3
"""plays signed/cases.json, that every reader of a signed list judges the same, through CelestePatch/signed.c built for this computer"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Entry(ctypes.Structure):
    _fields_ = [("version", ctypes.c_char * 36), ("rank", ctypes.c_int), ("size", ctypes.c_int64), ("number", ctypes.c_int64), ("sha256", ctypes.c_uint8 * 32)]


def main():
    with open(os.path.join(ROOT, "signed", "cases.json")) as f:
        all_ = json.load(f)
    with tempfile.TemporaryDirectory() as work:
        out = os.path.join(work, "signed.so")
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g", "-fsanitize=undefined", "-fno-sanitize-recover", "-shared", "-fPIC",
                        os.path.join(ROOT, "CelestePatch", "signed.c"), "-lcrypto", "-o", out], check=True)
        lib = ctypes.CDLL(out)
        lib.CelesteReadList.restype = ctypes.c_char_p
        for name in ("CelesteSigned", "CelesteIsAbove", "CelesteIsWhole"):
            getattr(lib, name).restype = ctypes.c_bool
        keys = (ctypes.c_char_p * len(all_["keys"]))(*[k.encode() for k in all_["keys"]])

        def read(case):
            entry, text = Entry(), case["list"].encode()
            why = lib.CelesteReadList(text, ctypes.c_size_t(len(text)), case["signature"].encode(), all_["product"].encode(), all_["file"].encode(), keys, len(keys), ctypes.byref(entry))
            return None if why else entry

        def whole(entry, case):
            body = case["body"].encode()
            return lib.CelesteIsWhole(ctypes.byref(entry), body, ctypes.c_size_t(len(body)))

        def taken(case):
            entry, held = read(case), case["held"]
            if not entry:
                return False
            if held:
                before = read(held)
                assert before and whole(before, held), case["name"]
                if not lib.CelesteIsAbove(ctypes.byref(entry), before.rank, ctypes.c_int64(before.number)):
                    return False
            return whole(entry, case)

        wrong = [c["name"] for c in all_["cases"] if taken(c) != c["take"]]
        for v in all_["rfc8032"]:
            key, message, signature = (bytes.fromhex(v[k]) for k in ("key", "message", "signature"))
            if not lib.CelesteSigned(key, message, ctypes.c_size_t(len(message)), signature) or lib.CelesteSigned(key, message + b"x", ctypes.c_size_t(len(message) + 1), signature):
                wrong.append("rfc8032 " + v["message"])
        # no cut of a list that is signed makes the reader look past its end
        good = all_["cases"][0]["list"].encode()
        for end in range(len(good)):
            lib.CelesteReadList(good[:end], ctypes.c_size_t(end), all_["cases"][0]["signature"].encode(), b"android", b"celeste.js", keys, len(keys), ctypes.byref(Entry()))
    for name in wrong:
        print("FAIL", name)
    print(f"{len(all_['cases']) + len(all_['rfc8032']) - len(wrong)} right, {len(wrong)} wrong")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
