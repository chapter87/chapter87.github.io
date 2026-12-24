"""Tiny pcap writer for tests: Ethernet + IPv4 + UDP/TCP with a payload."""
import struct


def _ip(src, dst, proto, payload, ident=1):
    total = 20 + len(payload)
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, total, ident, 0, 64, proto, 0, src, dst)
    chk = sum(struct.unpack("!%dH" % (len(hdr) // 2), hdr))
    chk = (chk & 0xFFFF) + (chk >> 16)
    return hdr[:10] + struct.pack("!H", (~chk) & 0xFFFF) + hdr[12:] + payload


def udp(src=b"\x0a\x00\x00\x02", dst=b"\x0a\x00\x00\x04", sport=1234, dport=8888, payload=b"", ident=1):
    u = struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload
    return _ip(src, dst, 17, u, ident)


def tcp(payload=b"", sport=1111, dport=80, seq=1, src=b"\x0a\x00\x00\x02", dst=b"\x0a\x00\x00\x04"):
    t = struct.pack("!HHIIBBHHH", sport, dport, seq, 1, 5 << 4, 0x18, 65535, 0, 0) + payload
    return _ip(src, dst, 6, t)


def pcap(path, packets):
    out = [struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)]
    for p in packets:
        frame = b"\x00" * 6 + b"\x00" * 6 + b"\x08\x00" + p
        out.append(struct.pack("<IIII", 1700000000, 0, len(frame), len(frame)) + frame)
    open(path, "wb").write(b"".join(out))
