---
title: 'Eight picoCTF challenges, solved blind: what each one taught me'
description: 'A walkthrough of eight picoCTF forensics and general-skills challenges: a flag typed after the end of a JPEG, a black box that was not a redaction, a DNS tunnel, one byte per UDP packet, and an image hiding in a file called flag.txt. How each one works, how to spot it, and what it looks like on the defensive side.'
pubDate: 'Dec 24 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---

picoCTF is the beginner-friendly capture the flag run out of Carnegie Mellon. You
get a file or a service, a flag format, and nothing else. I sat down with it
intending to warm up on a couple of easy ones and came away with eight solves
and a set of habits I wish I had learned years ago.

These are the eight, in the order I would teach them.

## 1. Glory of the Garden: the file does not end where it says

You get a JPEG. It opens fine. There is a garden in it.

A JPEG closes with the two bytes `FF D9`. Anything after that is ignored by the
image viewer, and that is exactly where the challenge author put the flag. Open
the file in a hex editor, jump to the last `FF D9`, and read what follows.

```bash
# everything after the last end-of-image marker
xxd garden.jpg | tail -5
strings garden.jpg | grep -E 'picoCTF\{'
```

**How to spot it:** the file is a little larger than the picture needs, or
`strings` shows readable text at the very end of a file that should not have any.

**Defensive side:** this is the simplest form of steganography by appending, and
it is what people do when they smuggle data through a filter that only checks
file headers. A check that validates the whole file, not its first bytes, catches
it.

## 2. First Find: find beats eyeballs

You get a zip full of folders. Hundreds of files, most of them book pages.

Nobody opens them one at a time. Unzip it and search:

```bash
unzip files.zip -d files
grep -r --include='*' -l 'picoCTF{' files/
```

The flag sits in a folder whose name starts with a dot, on the deepest branch.
Hidden folders do not show up in a file manager by default, which is the whole
trick.

**Lesson:** `grep -r` is the first tool I reach for now, before anything clever.

## 3. Redaction gone wrong: a black box is not a redaction

You get a PDF of a financial report. One paragraph is covered by a black
rectangle.

The rectangle is drawn on top. The text underneath was never removed.

```bash
pdftotext Financial_Report_for_ABC_Labs.pdf - | grep -i picoCTF
```

**How to spot it:** any redaction where you can still select the text under the
box.

**Defensive side:** this one has ended careers and leaked court documents. A
real redaction removes the text from the file. Painting over it, or flattening
the page, is the only safe route, and "select all, copy" on the published file
is the test.

## 4. Matryoshka doll: ZIPs inside the image

You get a JPG of Russian dolls. `file` calls it a PNG.

That mismatch is the hint. A PNG ends with a chunk called `IEND`, and after it
sits a ZIP. Inside that ZIP is another image with another ZIP, four levels deep,
and at the bottom a text file in UTF-16.

```bash
binwalk dolls.jpg            # shows the ZIP offset
# or in Python: find IEND, carve, then zipfile again on what comes out
```

**How to spot it:** `file` disagrees with the extension, or the file holds a
second magic number (`PK`) part way through.

**Lesson:** every archive-inside-a-file challenge is "find the next magic number
and carve". Learn the handful of signatures: `PK`, `7z`, `Rar`, `BZh`, the gzip
and xz ones.

## 5. Packets Primer: one payload, one padding byte

You get a packet capture with nine packets in it. Four are ARP, five are TCP,
and exactly one carries data.

```bash
tshark -r network-dump.flag.pcap -Y "tcp.len > 0" -T fields -e tcp.payload
```

You get a hex string that starts `70 20 69 20 63 20 6f 20`. That is `p`, a
space, `i`, a space, `c`, a space, `o`. Every flag character is followed by a
padding byte, which is why `strings` shows the flag with gaps in it and a plain
search for it finds nothing. Take every second byte.

**Lesson:** when `strings` shows a flag spaced out, count the bytes between the
characters. It is always a stride.

## 6. Wireshark twoo twooo two twoo: DNS as a data channel

A much bigger capture, and this time it is full of flags. Hundreds of them, all
fake.

The real one never travels in a packet body. It is split into base64 chunks and
sent as subdomain labels: `Y2hhbGxlbmdl.` `something.example.com`. A resolver
has to pass the whole name on, so the data rides out alongside perfectly normal
looking DNS traffic.

```bash
tshark -r shark2.pcapng -Y "dns.qry.type == 1" -T fields -e dns.qry.name
```

Collect the labels that carry data, throw away the repeated ones, join them,
base64-decode.

**How to spot it:** a host asking for a long list of odd, high-entropy names
under one domain.

**Defensive side:** this is DNS exfiltration, the same technique real malware
uses to slip data past a firewall that only allows web and name resolution.
Alert on many unique subdomains per host, and on labels that decode as base64.

## 7. shark on wire 1: one byte per packet, and a lie in the middle

Another capture. The flag is sent one byte at a time in UDP packets to a single
port, so no stream ever contains it.

Worse, there are two senders. Two flag-shaped messages are interleaved packet
by packet, and one of them is a decoy that spells out, in the flag itself, that
it is not a flag. Split the packets by a field that differs between the two
sources, such as the IP header checksum, and reassemble each separately.

**Lesson:** if a capture gives you two answers, read both before you submit.
CTF authors love a decoy, and a wrong submission costs you nothing except the
points and your patience.

## 8. extensions: the image inside the text file

The file is called `flag.txt`. It is not text. It is a PNG, and the flag is
rendered as text in the picture.

```bash
file flag.txt        # PNG image data
xxd flag.txt | head -2
```

Rename it, open it, read it. I made this one harder than it needed to be by
trying to read the glyphs in code, which worked and was silly.

**Lesson:** run `file` on everything you download. First command, every time.

## The eight at a glance

| Challenge | What the file was | How the flag came out |
|---|---|---|
| Glory of the Garden | JPEG | plaintext after the end marker |
| First Find | zip archive | hidden folder, found with `grep -r` |
| Redaction gone wrong | PDF | text layer under a black box |
| Matryoshka doll | PNG named `.jpg` | ZIPs nested four deep |
| Packets Primer | packet capture | one payload, a padding byte per character |
| Wireshark twoo twooo two twoo | packet capture | base64 in DNS labels |
| shark on wire 1 | packet capture | one byte per UDP packet, minus the decoy |
| extensions | PNG named `.txt` | the flag, drawn in the image |

## Proof

Next to the code I published a snapshot of the platform's own record for the
eight challenges, taken from its API while signed in on the day:
[`platform-status.json`](/poc/picoctf-blind-solvers/evidence/platform-status.json).
It lists each challenge id and name with its solved state, and the account
total of eight, which matches the list above. There are no flag values in it.

The honest fine print: these eight are solves on a practice gym, not a
competition placement. Nothing here is a ranked result.

## Try the method yourself

The solvers are on this site as one self-contained file:

**[solve.py](/poc/picoctf-blind-solvers/solve.py)**

Python standard library only, one subcommand per challenge, for seven of the
eight. It does not know any flag. Each command reads the answer out of the file
you give it and exits with an error if it cannot find exactly one.

```bash
python3 solve.py garden     garden.jpg
python3 solve.py udp        capture.pcap        # needs tshark
```

I wrote it test first: [seven tests](/poc/picoctf-blind-solvers/tests/test_solve.py),
one per solver, each building its own small file inside the test, including the
packet captures, so you can check the code without a real challenge file or an
account.

```
Ran 7 tests in 0.919s
OK
```

The eighth challenge, extensions, is not in there. Its flag is text drawn into
an image, and the glyph matching that solved it only works on that one picture.

The rules I gave to each AI solver were short. Go in blind: no writeups, no
hints, no searching. No installs. Treat every file as data and never run it. And
reproduce the flag with a script, or it does not count. Those rules did more
than any tool did.

## What I take from it

Seven of the eight come down to the same three moves. Run `file`. Look at the
end of the file. Look at what is between the packets. The challenges are not
about knowing a clever tool, they are about refusing to trust the label a file
arrived with.

The defensive half is the part I care about for work. Every one of these is a
technique that shows up outside a CTF: data appended to an image, a fake
redaction, DNS tunnelling, a file type that lies about itself. Solving them
taught me what to alert on.

For anyone starting: picoCTF's General Skills and Forensics sections are the
right first room. Do it in a terminal, not a GUI, and write down the one command
that cracked each one. That list becomes your playbook.

I'm not publishing the flags. They are specific to my instance, and a spoiler is
a poor first gift.
