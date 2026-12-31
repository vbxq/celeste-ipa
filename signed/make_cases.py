#!/usr/bin/env python3
"""Writes cases.json: what every reader of a signed list (Kotlin, C, Rust, release.py) has to judge the same. Its keys are made of public words."""
import hashlib, json, pathlib, subprocess, tempfile
import release

L = 2**252 + 27742317777372353535851937790883648493
OUT = pathlib.Path(__file__).with_name("cases.json")


def key(word, folder):
    path = pathlib.Path(folder) / word
    path.write_bytes(bytes.fromhex("302e020100300506032b657004220420") + hashlib.sha256(word.encode()).digest())
    pem = path.with_suffix(".pem")
    pem.write_bytes(release.openssl("pkey", "-inform", "DER", "-in", path))
    return pem, release.public_half(pem)


def main():
    cases = []
    with tempfile.TemporaryDirectory() as work:
        (first, first_half), (spare, spare_half), (other, _) = (key(w, work) for w in ("first", "spare", "other"))
        keys = [first_half.hex(), spare_half.hex()]
        body = "globalThis.fox = 1; // celeste-script:12\n"

        def words(version="1.2.3", number=12, product="android", body=body, name="celeste.js"):
            entry = {"name": name, "size": len(body), "sha256": hashlib.sha256(body.encode()).hexdigest(), "number": number}
            return json.dumps({"product": product, "version": version, "date": "2026-12-31", "files": [{"name": "Other.apk", "size": 1, "sha256": "0" * 64, "number": 99}, entry]}, indent=1) + "\n"

        def case(name, take, text=None, sign=None, by=first, given=body, held=None, spoiled=None):
            text = words() if text is None else text
            sign = release.signature(by, text.encode()).hex() if sign is None else sign
            # a computer never goes back to an older program, whoever signs it
            higher = held is None or release.order(json.loads(words() if text is None else text)["version"]) > release.order(held["version"]) if take else False
            cases.append({"name": name, "take": take, "take_by_version": higher, "list": spoiled if spoiled is not None else text, "signature": sign, "body": given, "held": held})

        def held(version, number, rank=0):
            """what the client took before, whole: each reader makes itself hold it by its own means"""
            text = words(version, number)
            return {"version": version, "list": text, "signature": release.signature([first, spare][rank], text.encode()).hex(), "body": body}

        good = release.signature(first, words().encode())
        case("the first one", True)
        case("a newer one", True, held=held("1.2.2", 11))
        case("a line after the signature", True, sign=good.hex() + "\n")
        case("signed by the spare key", True, by=spare)
        case("the spare key outranks a high number of the first", True, by=spare, held=held("9.9.9", 1000000))
        case("the first key after the spare one", False, held=held("1.0.0", 3, rank=1))
        case("the file was changed", False, given=body.replace("1;", "2;"))
        case("the file was cut", False, given=body[:20])
        case("the file is longer", False, given=body + " ")
        case("the file is empty", False, given="")
        case("the list was changed", False, spoiled=words(number=13))
        case("the list was cut", False, spoiled=words()[:-40])
        case("the list is empty", False, spoiled="")
        case("the same version again", False, held=held("1.2.3", 12))
        case("an old version again", False, held=held("1.3.0", 14))
        case("ten is more than nine", True, text=words("1.10.0"), held=held("1.9.0", 11))
        case("no signature", False, sign="")
        case("half a signature", False, sign=good.hex()[:64])
        case("a page instead of a signature", False, sign="<html>404</html>")
        case("a signature of zeros", False, sign="00" * 64)
        case("one bit of the signature", False, sign=(good[:40] + bytes([good[40] ^ 1]) + good[41:]).hex())
        case("the same signature written another way", False, sign=(good[:32] + (int.from_bytes(good[32:], "little") + L).to_bytes(32, "little")).hex())
        case("another key", False, by=other)
        case("the list of another product", False, text=words(product="desktop"))
        case("the list does not name the file", False, text=words(name="celeste2.js"))
        case("signed, but no list", False, text="[]\n")
        case("signed, but not JSON", False, text="celeste\n")
    vectors = []
    for seed, message in (("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60", ""), ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb", "72"), ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7", "af82")):
        with tempfile.TemporaryDirectory() as work:
            path, pem = pathlib.Path(work) / "k", pathlib.Path(work) / "k.pem"
            path.write_bytes(bytes.fromhex("302e020100300506032b657004220420" + seed))
            pem.write_bytes(release.openssl("pkey", "-inform", "DER", "-in", path))
            vectors.append({"key": release.public_half(pem).hex(), "message": message, "signature": release.signature(pem, bytes.fromhex(message)).hex()})
    OUT.write_text(json.dumps({"product": "android", "file": "celeste.js", "keys": keys, "cases": cases, "rfc8032": vectors}, indent=1) + "\n")
    print(len(cases), "cases")


if __name__ == "__main__":
    main()
