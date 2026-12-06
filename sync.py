#!/usr/bin/env python3
"""Fetch the newest usable TAKR keybox and publish it in Yuri-source format.

Writes:
  key          base64(XML) - same format as Yuri raw source, one line
  catalog.json raw catalog snapshot
  meta.txt     human/machine readable version/serial/expiry/fetch time
"""
import base64
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import urllib.request

BASE = os.environ.get("TAKR_BASE", "https://rawbin.dpejoh.com")
SHUF = "1dgWnocayqxU3r6vA5lCIPYfHmkV08b4tz+KMsp2NQ9LRXihODwSj7BEFJ/ZuGTe"
STD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
TRANS = str.maketrans(SHUF, STD)
UA = {"User-Agent": "Mozilla/5.0 (compatible; kp-keybox-sync/1.0)"}


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


def utcnow():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def validate(xml_bytes):
    text = xml_bytes.decode("utf-8", "replace")
    if "<AndroidAttestation>" not in text or "<NumberOfKeyboxes>" not in text:
        return False
    if text.count("BEGIN CERTIFICATE") < 2:
        return False
    return True


def atomic_write(path, data, binary=True):
    tmp = path + ".tmp"
    if isinstance(data, str):
        data = data.encode("utf-8")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def main():
    catalog = fetch(BASE + "/catalog")
    entries = json.loads(catalog.decode("utf-8")).get("entries", [])
    now = utcnow()
    cands = []
    for e in entries:
        if e.get("source") != "TAKR" or e.get("revoked") or e.get("softbanned"):
            continue
        exp = e.get("expires_at") or ""
        if not exp or exp <= now:
            continue
        try:
            ver = int(e["version"])
        except (TypeError, ValueError):
            continue
        cands.append((ver, e))
    if not cands:
        print("ERROR: no usable TAKR entry", file=sys.stderr)
        return 3
    cands.sort(key=lambda x: x[0], reverse=True)
    ver, entry = cands[0]
    serial = entry.get("serial") or ""

    raw = fetch("%s/key/%s/%d" % (BASE, entry["source"], ver))
    clean = "".join(raw.decode("ascii", "replace").split())
    xml_bytes = base64.b64decode(clean.translate(TRANS))
    if not validate(xml_bytes):
        print("ERROR: decoded content is not a valid keybox", file=sys.stderr)
        return 4
    xml_text = xml_bytes.decode("utf-8", "replace")
    if serial and ('DeviceID="%s"' % serial) not in xml_text:
        print("WARN: DeviceID mismatch with catalog serial", file=sys.stderr)

    b64 = base64.b64encode(xml_bytes).decode("ascii")
    atomic_write("key", b64 + "\n")
    atomic_write("catalog.json", catalog)
    digest = hashlib.sha256(xml_bytes).hexdigest()
    meta = (
        "source=TAKR\n"
        "version=%d\n"
        "serial=%s\n"
        "expires=%s\n"
        "fetched=%s\n"
        "sha256=%s\n"
        "entry_id=%s\n"
    ) % (ver, serial, entry.get("expires_at", ""), now, digest, entry.get("id", ""))
    atomic_write("meta.txt", meta)
    print("OK version=%d serial=%s sha256=%s" % (ver, serial, digest[:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
