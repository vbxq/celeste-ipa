#!/usr/bin/env python3
"""the name in the sentences of a hermes bundle (main.jsbundle of the iphone, index.android.bundle of android)

Discord and Celeste have the same seven letters, so a sentence is changed where it stands. Only what a person reads is
changed: never the name of a module, a class, an event, a key, a header or a route. What is left is counted by kind."""
import argparse
import bisect
import collections
import hashlib
import json
import re
import struct
import sys

MAGIC = bytes.fromhex("c61fbc03c103191f")
INVITES = [(b"discord.gg/", b"celeste.gg/"), (b"hTKzmak", b"vJApcb3")]
FIELDS = "fileLength globalCode functionCount stringKindCount identifierCount stringCount overflowCount storageSize".split()


class Bundle:
    def __init__(self, data):
        self.data = d = bytearray(data)
        if d[:8] != MAGIC:
            raise SystemExit("[text] no hermes bytecode")
        self.version = struct.unpack_from("<I", d, 8)[0]
        if hashlib.sha1(d[:-20]).digest() != bytes(d[-20:]):
            raise SystemExit("[text] the bundle does not end with its own hash")
        h = dict(zip(FIELDS, struct.unpack_from("<8I", d, 32)))
        if h["fileLength"] != len(d):
            raise SystemExit("[text] the header has another form")
        kinds = 128 + self.function_header() * h["functionCount"]
        hashes = kinds + 4 * h["stringKindCount"]
        table = hashes + 4 * h["identifierCount"]
        over = table + 4 * h["stringCount"]
        self.store = (over + 8 * h["overflowCount"] + 3) & ~3
        self.end = self.store + h["storageSize"]
        # one entry is one run of strings of one kind: the top bit says identifiers
        ident, i = [], 0
        for k in range(h["stringKindCount"]):
            e = struct.unpack_from("<I", d, kinds + 4 * k)[0]
            ident.append((i, i + (e & 0x7FFFFFFF), e >> 31))
            i += e & 0x7FFFFFFF
        if i != h["stringCount"] or sum(b - a for a, b, x in ident if x) != h["identifierCount"]:
            raise SystemExit("[text] the table of strings has another form")
        self.strings = []  # offset, bytes, wide, identifier
        for a, b, x in ident:
            for n in range(a, b):
                e = struct.unpack_from("<I", d, table + 4 * n)[0]
                wide, off, size = e & 1, e >> 1 & 0x7FFFFF, e >> 24
                if size == 255:
                    off, size = struct.unpack_from("<II", d, over + 8 * off)
                self.strings.append((off, size * 2 if wide else size, wide, x))
        self.hashes = {}
        for i, s in enumerate(s for s in self.strings if s[3]):
            self.hashes[s] = hashes + 4 * i

    def function_header(self):
        return {96: 16, 98: 12}.get(self.version) or sys.exit(f"[text] hermes {self.version} is not known")

    def read(self, s):
        off, size, wide, _ = s
        raw = bytes(self.data[self.store + off : self.store + off + size])
        return raw.decode("utf-16le", "replace") if wide else raw.decode("latin1")

    def raw(self, s):
        return bytes(self.data[self.store + s[0] : self.store + s[0] + s[1]])

    def hash(self, s):
        raw, h = self.raw(s), 0
        for c in struct.unpack(f"<{len(raw) // 2}H", raw) if s[2] else raw:
            h = (h + c) * 1025 & 0xFFFFFFFF
            h ^= h >> 6
        return h

    def sign(self):
        self.data[-20:] = hashlib.sha1(self.data[:-20]).digest()


CODE = re.compile(r"=>|\bfunction\b|\breturn\b|\{\{|\}\);|\bconst |</?[a-z]+[ >]|\bvar |__closure|;\s*$")
WORD = re.compile(r"Discord")


def kind(text, identifier):
    """what a string that holds the name is; only 'sentence' is changed"""
    if identifier:
        return "identifier"
    if CODE.search(text):
        return "code"
    if re.fullmatch(r"Discord (?:iOS|Android|Client|client|Web|Embedded)", text):
        return "client's name on the wire"
    if text[0] in "^(" and text[-1] in "$)":
        return "pattern"
    if re.search(r"https?://|wss?://", text) and not re.search(r"\s", text):
        return "address"
    if re.search(r"\.(?:tsx?|jsx?|js|png|webp|svg|json|lottie\w*|riv|mp3)$", text) or re.match(r"(?:\.\./|\./|@|/|modules/|assets/)", text):
        return "file or module"
    if re.fullmatch(r"[A-Za-z0-9_$.:/#@%+=?&~*-]+", text) and not re.search(r"[a-z][.!?]$", text):
        return "one word"
    if re.match(r"(?:X-|Mozilla|Content-)", text) or re.search(r"User-Agent|/\d+\.\d+", text):
        return "header"
    if re.match(r"\[[A-Za-z]", text) or re.search(r"\b(?:undefined|null|Error:|DEPRECATED|TODO|must be|expected|invariant|not initialized)\b", text):
        return "for developers"
    if re.search(r"\s", text) or re.search(r"[.!?…。！？]$", text) or not text.isascii():
        return "sentence"
    return "one word"


def names(b, write):
    """(changed, left): lists of (kind, text); b.spots gets the places in the file, (offset, 1 or 2 bytes a letter)"""
    spans = sorted((off, off + size, i) for i, (off, size, _, _) in enumerate(b.strings) if size)
    starts = [s[0] for s in spans]
    longest = max(e - o for o, e, _ in spans)
    kinds = {}
    for i, s in enumerate(b.strings):
        text = b.read(s)
        if WORD.search(text):
            kinds[i] = (kind(text, s[3]), text)
    changed, left, edits = [], [], set()
    for i, (k, text) in kinds.items():
        if k != "sentence":
            left.append((k, text))
            continue
        off, _, wide, _ = b.strings[i]
        step = 2 if wide else 1
        spots = [off + m.start() * step for m in WORD.finditer(text)]
        # strings share their letters in the store: a sentence is left when something else reads the same letters
        others = set()
        for spot in spots:
            lo, hi = bisect.bisect_left(starts, spot - longest), bisect.bisect_right(starts, spot + 7 * step - 1)
            others |= {j for o, e, j in spans[lo:hi] if e > spot and j != i}
        bad = [j for j in others if kinds.get(j, ("part", ""))[0] != "sentence"]
        if bad:
            left.append(("sentence whose letters another name reads: " + b.read(b.strings[bad[0]])[:40], text))
            continue
        changed.append((k, text))
        edits |= {(spot, step) for spot in spots}
    b.spots = sorted((b.store + spot, step) for spot, step in edits)
    if write:
        for spot, step in edits:
            for n, c in enumerate(b"Celeste"):
                b.data[b.store + spot + n * step] = c
    return changed, left


def invites(b):
    before = [b.raw(s) for s in b.strings]
    # the whole file: one of them is the pattern that reads invitations in messages, compiled after the strings
    for old, new in INVITES:
        print(f"[text] {old.decode()} -> {new.decode()} x{b.data.count(old)}")
        b.data = b.data.replace(old, new)
    for s, was in zip(b.strings, before):
        if s[3] and b.raw(s) != was:
            # a name that shares letters with an invitation is renamed everywhere at once, its hash follows
            struct.pack_into("<I", b.data, b.hashes[s], b.hash(s))
            print(f"[text] with it the name {was.decode('latin1')} -> {b.read(s)}")


def rename(b):
    count(*names(b, True), True)
    invites(b)
    b.sign()


def count(changed, left, done):
    print(f"[text] {len(changed)} sentences {'now say' if done else 'would say'} Celeste, {len(left)} strings keep Discord:")
    for k, n in collections.Counter(k.split(":")[0] for k, _ in left).most_common():
        print(f"[text]   {n:5} {k}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bundle")
    ap.add_argument("--write", action="store_true", help="change the bundle; without it only count")
    ap.add_argument("--spots", action="store_true", help="print the places as json, for a program that changes this very bundle")
    ap.add_argument("--list", choices=["changed", "left"], help="print every string of that side")
    args = ap.parse_args()
    with open(args.bundle, "rb") as f:
        b = Bundle(f.read())
    if args.write:
        rename(b)
        with open(args.bundle, "wb") as f:
            f.write(b.data)
        return 0
    changed, left = names(b, False)
    if args.spots:
        print(json.dumps({"sha1": bytes(b.data[-20:]).hex(), "size": len(b.data), "spots": b.spots}))
    elif args.list:
        for k, text in sorted(changed if args.list == "changed" else left):
            print(f"{k}\t{text!r}")
    else:
        count(changed, left, False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
