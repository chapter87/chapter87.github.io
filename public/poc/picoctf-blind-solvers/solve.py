#!/usr/bin/env python3
"""picoCTF blind solvers: one subcommand per challenge, Python standard library only.

  python3 solve.py garden     <image.jpg>      text appended after the JPEG end marker
  python3 solve.py dolls      <image.jpg>      ZIPs nested after the PNG IEND chunk
  python3 solve.py firstfind  <archive.zip>    flag inside a hidden folder in the archive
  python3 solve.py redaction  <report.pdf>     text layer under a painted-over box (needs pdftotext)
  python3 solve.py packets    <capture.pcap>   one TCP payload, flag characters padded (needs tshark)
  python3 solve.py udp        <capture.pcap>   one byte per UDP packet, decoy stream (needs tshark)
  python3 solve.py dns        <capture.pcap>   base64 chunks in DNS query labels (needs tshark)

Each command prints exactly one flag and exits 0, or prints nothing and exits 1.
Nothing here knows a flag: every answer is read from the file you pass in.
"""
import base64
import io
import re
import subprocess
import sys
import zipfile

RX = re.compile(r"picoCTF\{[^}\s]{3,}\}|academy\{[^}\s]{3,}\}")


def one(candidates):
    """Exactly one distinct flag, else fail."""
    found = sorted(set(candidates))
    return found[0] if len(found) == 1 else None


def tshark(path, *args):
    r = subprocess.run(["tshark", "-r", path, *args], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise SystemExit("tshark failed: " + r.stderr.strip()[:200])
    return r.stdout


def garden(data):
    i = data.rfind(b"\xff\xd9")
    return one(RX.findall(data[i + 2:].decode("latin-1"))) if i >= 0 else None


def zmembers(data, depth=0):
    """Every member of a zip found at the first PK header, recursively."""
    start = data.find(b"PK\x03\x04")
    if start < 0 or depth > 10:
        return
    try:
        z = zipfile.ZipFile(io.BytesIO(data[start:]))
    except Exception:
        return
    for name in z.namelist():
        try:
            blob = z.read(name)
        except Exception:
            continue
        yield blob
        yield from zmembers(blob, depth + 1)


def as_text(blob):
    yield blob.decode("latin-1")
    yield blob.replace(b"\x00", b"").decode("latin-1")


def dolls(data):
    found = []
    for blob in zmembers(data):
        if blob[:2] == b"PK":
            continue
        for text in as_text(blob):
            found += RX.findall(text)
    return one(found)


def firstfind(path):
    found = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.endswith("/"):
                continue
            try:
                blob = z.read(name)
            except Exception:
                continue
            for text in as_text(blob):
                found += RX.findall(text)
    return one(found)


def redaction(path):
    text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True, timeout=120).stdout
    return one(RX.findall(text))


def packets(path):
    hexes = tshark(path, "-Y", "tcp.len > 0", "-T", "fields", "-e", "tcp.payload").replace(":", "").split()
    raw = b"".join(bytes.fromhex(h) for h in hexes)
    found = []
    for stride in (1, 2, 3, 4):  # flag characters interleaved with padding bytes
        for offset in range(stride):
            found += RX.findall(raw[offset::stride].decode("latin-1"))
    return one(found)


def udp(path):
    """One byte per UDP packet. Packets of one stream share source, destination, port
    and IP header checksum; two complete flag-shaped streams means one is a decoy."""
    rows = tshark(path, "-Y", "udp", "-T", "fields", "-e", "ip.src", "-e", "ip.dst", "-e", "udp.dstport",
                  "-e", "ip.checksum", "-e", "udp.payload")
    streams = {}
    for row in rows.splitlines():
        parts = row.split("\t")
        if len(parts) == 5 and parts[4]:
            streams.setdefault(tuple(parts[:4]), []).append(bytes.fromhex(parts[4].replace(":", ""))[:1])
    complete = []
    for chunks in streams.values():
        m = RX.fullmatch(b"".join(chunks).decode("latin-1").strip())
        if m:
            complete.append(m.group(0))
    return max(complete, key=len) if complete else None  # the decoy is the shorter "not a flag" stream


def dns(path):
    """Base64 chunks carried in the first label of DNS query names."""
    rows = tshark(path, "-Y", "dns.flags.response == 0", "-T", "fields", "-e", "ip.dst", "-e", "dns.qry.name")
    groups = {}
    for row in rows.splitlines():
        parts = row.split("\t")
        if len(parts) != 2 or not parts[1]:
            continue
        for key in (parts[0], "all"):
            first = parts[1].split(",")[0].split(".")[0]
            if re.fullmatch(r"[A-Za-z0-9+/=_-]{4,}", first):
                groups.setdefault(key, [])
                if first not in groups[key]:
                    groups[key].append(first)
    found = []
    for labels in groups.values():
        joined = "".join(labels)
        for text in (joined, joined.replace("_", "/").replace("-", "+")):
            try:
                decoded = base64.b64decode(text + "=" * (-len(text) % 4))
            except Exception:
                continue
            found += RX.findall(decoded.decode("latin-1"))
    return one(found)


SOLVERS = {
    "garden": lambda p: garden(open(p, "rb").read()),
    "dolls": lambda p: dolls(open(p, "rb").read()),
    "firstfind": firstfind,
    "redaction": redaction,
    "packets": packets,
    "udp": udp,
    "dns": dns,
}

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in SOLVERS:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    flag = SOLVERS[sys.argv[1]](sys.argv[2])
    if flag:
        print(flag)
        sys.exit(0)
    print("no single flag found", file=sys.stderr)
    sys.exit(1)
