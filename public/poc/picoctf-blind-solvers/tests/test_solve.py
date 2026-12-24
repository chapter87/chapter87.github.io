"""Pins down each solver on a synthetic fixture. Red before the solver exists."""
import base64
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mkpcap

HERE = os.path.dirname(os.path.abspath(__file__))
SOLVE = os.path.join(HERE, "..", "solve.py")
RX = r"(?:picoCTF|academy)\{[^}\s]+\}"


def run(cmd, path):
    return subprocess.run([sys.executable, SOLVE, cmd, path], capture_output=True, text=True, timeout=60)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def p(self, name):
        return os.path.join(self.d, name)

    def test_garden(self):
        open(self.p("g.jpg"), "wb").write(b"\xff\xd8\xff\xe0" + b"\x00" * 50 + b"\xff\xd9" + b"picoCTF{after_the_end}\n")
        r = run("garden", self.p("g.jpg"))
        self.assertEqual(r.stdout.strip(), "picoCTF{after_the_end}")

    def test_garden_no_flag_fails(self):
        open(self.p("g.jpg"), "wb").write(b"\xff\xd8" + b"\x00" * 20 + b"\xff\xd9")
        self.assertNotEqual(run("garden", self.p("g.jpg")).returncode, 0)

    def test_dolls(self):
        def z(name, content):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as f:
                f.writestr(name, content)
            return b.getvalue()
        inner = z("flag.txt", "academy{nested_three_deep}".encode("utf-16-le"))
        mid = z("2_c.jpg", inner)
        open(self.p("d.jpg"), "wb").write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20 + b"IEND\xaeB`\x82" + z("1_c.jpg", mid))
        self.assertEqual(run("dolls", self.p("d.jpg")).stdout.strip(), "academy{nested_three_deep}")

    def test_firstfind(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as f:
            f.writestr("books/1.txt", "nothing here")
            f.writestr(".secret/.hidden/deep/flag.txt", "picoCTF{hidden_folder}")
        open(self.p("f.zip"), "wb").write(b.getvalue())
        self.assertEqual(run("firstfind", self.p("f.zip")).stdout.strip(), "picoCTF{hidden_folder}")

    def test_packets_padded_payload(self):
        payload = b"".join(bytes([c, 0x20]) for c in b"academy{stride_two}")[:-1] + b"\x0a"
        mkpcap.pcap(self.p("n.pcap"), [mkpcap.tcp(b"GET / HTTP/1.1\r\n\r\n"), mkpcap.tcp(payload, dport=9000)])
        r = run("packets", self.p("n.pcap"))
        if shutil.which("tshark") is None:
            self.skipTest("tshark not installed")
        self.assertEqual(r.stdout.strip(), "academy{stride_two}")

    def test_udp_one_byte_per_packet_with_decoy(self):
        real, decoy = b"academy{the_real_stream_here}", b"academy{N0t_a_fLag}"
        pk = []
        for i in range(max(len(real), len(decoy))):
            if i < len(real):
                pk.append(mkpcap.udp(payload=real[i:i + 1], ident=1))
            if i < len(decoy):
                pk.append(mkpcap.udp(payload=decoy[i:i + 1], ident=2))
        mkpcap.pcap(self.p("u.pcap"), pk)
        r = run("udp", self.p("u.pcap"))
        if shutil.which("tshark") is None:
            self.skipTest("tshark not installed")
        self.assertEqual(r.stdout.strip(), "academy{the_real_stream_here}")

    def test_dns_labels(self):
        chunks = [base64.b64encode(b"academy{dns_").decode(), base64.b64encode(b"tunnel_ok}").decode()]
        pk = []
        for i, c in enumerate(chunks):
            q = c + ".exfil.example.com"
            name = b"".join(bytes([len(l)]) + l.encode() for l in q.split(".")) + b"\x00"
            pk.append(mkpcap.udp(sport=5353, dport=53, payload=struct.pack("!HHHHHH", i + 1, 0x0100, 1, 0, 0, 0) + name + b"\x00\x01\x00\x01", ident=10 + i))
        mkpcap.pcap(self.p("d.pcap"), pk)
        r = run("dns", self.p("d.pcap"))
        if shutil.which("tshark") is None:
            self.skipTest("tshark not installed")
        self.assertEqual(r.stdout.strip(), "academy{dns_tunnel_ok}")


if __name__ == "__main__":
    r = unittest.main(exit=False).result
    print("SOLVE-TESTS-OK" if r.wasSuccessful() else "SOLVE-TESTS-FAILED")
    sys.exit(0 if r.wasSuccessful() else 1)
