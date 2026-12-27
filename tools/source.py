#!/usr/bin/env python3
"""write the version, the size and the hash of a built ipa into source.json, the list altstore and sidestore read"""
import datetime
import hashlib
import json
import os
import plistlib
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ipa = sys.argv[1]
    with zipfile.ZipFile(ipa) as z:
        name = next(n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
        info = plistlib.loads(z.read(name))
    with open(ipa, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    path = os.path.join(ROOT, "source.json")
    with open(path) as f:
        source = json.load(f)
    app = source["apps"][0]
    app["appPermissions"] = {
        "entitlements": ["com.apple.security.application-groups"],
        "privacy": {k: v for k, v in sorted(info.items()) if k.endswith("UsageDescription")},
    }
    app["versions"][0].update(
        version=info["CFBundleShortVersionString"],
        buildVersion=info["CFBundleVersion"],
        date=datetime.date.today().isoformat(),
        size=os.path.getsize(ipa),
        sha256=digest,
        minOSVersion=info["MinimumOSVersion"],
        localizedDescription=f"Celeste {info['CelesteVersion']}",
    )
    with open(path, "w") as f:
        f.write(json.dumps(source, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
