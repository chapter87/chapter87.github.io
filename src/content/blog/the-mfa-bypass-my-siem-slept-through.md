---
title: 'I phished past my own MFA. Then I found the alarm was unplugged.'
description: 'A purple-team afternoon in the home lab: proxy a login through an attacker in the middle, steal the session after the second factor, and replay it with no prompt. The attack was the easy part. The detections that were supposed to catch it had quietly stopped working.'
pubDate: 'Dec 7 2026 16:30'
heroImage: '../../assets/blog-placeholder-5.jpg'
---

Multi-factor authentication does not stop a phish. It changes what the phish has to steal.

That sentence gets repeated in security talks until it stops meaning anything, so I spent an
afternoon proving it to myself the only way that sticks: two devices on my own bench, one
playing the person logging in, one playing the attacker, and a real identity provider in the
middle that I control. No customer, no third party, nothing outside a lab I can unplug.

I want to be honest up front about which half was hard. It was not the attack.

## The man in the middle who never touches your password

The old idea of a phishing page is a fake login form that copies your password into a text
file. Second factors were supposed to kill that, and for the copy-the-password version they
did. So the technique moved.

Instead of a fake form, you put a **reverse proxy** between the victim and the real login
page. Every request the victim makes goes through you and on to the genuine identity provider.
Every response comes back through you. The victim sees the real login — because it *is* the
real login — types the real password, and completes the real second factor, push or code or
whatever it is. Everything works. Nothing looks wrong.

And in the middle, you are reading all of it. Not just the password. The thing you actually
want is the **session cookie** the provider hands back once the second factor succeeds. That
cookie is the proof of "this person already logged in." Copy it, load it into your own browser
from somewhere else entirely, and you are inside the account. You are never asked for the
password again. You are never asked for the second factor again, because as far as the server
is concerned the session already exists.

In my lab run the proxy captured exactly that, in the clear, the moment the test user finished
logging in:

```
POST /.../authenticate   status=302
body="username=[REDACTED]&password=[REDACTED]"
set-cookie="[SESSION-IDENTITY COOKIE = REDACTED]; [SESSION COOKIE = REDACTED]"
```

Replaying that cookie from a different machine landed an authenticated session with no second
prompt. That is the whole trick. It is the technique behind most of the "they had MFA and still
got in" stories you read, and the defensive answer is not "better MFA" in general — it is
*phishing-resistant* factors that bind to the real site, plus noticing the replay. Which brings
me to the part that actually taught me something.

## The detection that was not running

My rule for the lab is simple: if I can do an attack, my monitoring has to see it. An exploit
that leaves no alert is just a story I tell myself.

So the real deliverable was never the cookie theft. It was the detection. The signal for this
attack is quiet but clean: **the same user authenticates from two different source addresses
within a few seconds.** A human does not teleport. A stolen session does. I had written a
correlation rule for exactly that — same user, two origins, short window — mapped to the
session-hijack technique in ATT&CK.

I reran the whole chain expecting a green light. The attack half worked perfectly. The alert
never fired.

Not because the rule was wrong. Because the plumbing underneath it had rotted since the last
time I looked, in two separate places, and both failures were invisible until I stopped
trusting my old "it passed once" checkmark and actually ran it again:

- The helper I use to reach the attacker box ran commands through a privileged path that a
  system update had silently removed. The command that was supposed to read the stolen cookie
  back out returned nothing, so the test reported "no cookie" — and if I had only read the
  summary I would have concluded the *attack* failed, when in fact it had succeeded and the
  *tool* was broken.
- Worse, for the second attack I tested — flooding a user with push prompts until they tap
  approve out of sheer annoyance, the "MFA fatigue" technique — the detection feed was dead on
  its feet. The small service that pulls authentication events from the identity provider into
  the SIEM was crash-looping on startup. Its credentials file had gone missing on a reboot and
  never been restored, so it had been failing every single run, pulling nothing, for who knows
  how long. The push flood was landing on the device. The SIEM was receiving none of it. Every
  dashboard I had was a green field over an empty pipe.

I restored the credentials file, the puller woke up and pulled its backlog in one go, and the
fatigue rule fired on the next burst — five-plus push challenges to one user inside two minutes,
flagged as push bombing, mapped to the right ATT&CK technique:

```
rule level 12  —  MFA push fatigue: 5+ push challenges to [USER REDACTED] in 120s
groups: authentication, attack   mitre: T1621
```

The AiTM replay rule fired too, once the tooling was fixed:

```
rule level 12  —  possible session replay: [USER REDACTED] authenticated from
2+ distinct source addresses within 600s   mitre: T1550.004
```

Both green. Both green *for a real reason this time*, which is a different thing from both green.

## Two lessons, one shape

The attacks are worth knowing. The thing I will actually carry is the shape of how my own
defences failed, because it is the same shape twice: **a check that cannot run looks exactly
like a check that passed.** A broken helper returns empty and reads as "nothing found." A dead
log feeder produces no alerts and reads as "nothing happened." Silence is the most dangerous
output a security tool has, because the dashboard renders it as calm.

The only cure I know is to re-prove things on a schedule instead of trusting the last green run,
and to build each test with a *negative control* — a case you know should stay silent — right
next to the positive one, so "no alert" has to earn its meaning against "and here is the alert
when there genuinely is something." I had the negative control. I did not, until this afternoon,
have the habit of distrusting a stale pass. Now I run the detection, the no-op, and the real
thing, every time, and I read the raw output rather than the summary.

While I was in there, the network reminded me of an older lesson I have written about before:
flat segments age badly. A device that should never have been reachable from my workstation was
reachable, speaking a debug protocol with no authentication, on a segment that was wider than it
should have been. Nothing exotic, nothing I will detail here — just the same quiet drift as the
detections. Left alone, everything in a lab slowly relaxes toward open. The work is noticing,
on purpose, before something else does.

*Everything here ran against my own identity provider and my own devices, in an isolated lab.
No real accounts, no third parties, and every identifier, credential, cookie and address has
been stripped. The point of writing it down is the defence.*
