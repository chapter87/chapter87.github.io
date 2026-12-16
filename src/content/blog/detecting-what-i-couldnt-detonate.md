---
title: "Detecting what I couldn't detonate"
description: "I stood up a Keycloak that was one version behind four separate 2026 fixes and went after the lot. Two I reproduced end to end. Two I could only build the alarm for — and rather than fake a proof-of-concept to round out the set, I wrote down exactly why I stopped and shipped the detections anyway."
pubDate: 'Dec 9 2026'
heroImage: '../../assets/blog-placeholder-3.jpg'
---

Back in September I wrote up [a single Keycloak flaw](/blog/the-password-reset-that-never-checked-who-i-was) — the password reset that never checked who you were. This is the sequel, and it is less about one bug than about the gap between finding a bug and being honest about which half of it you actually proved.

The setup was simple. My real identity server runs 26.7.2, which is patched, and I did not touch it. Instead I stood up a throwaway 26.6.3 on its own, let it log everything, and pointed my SIEM at it. 26.6.3 shipped in the middle of the year, which — and this was the first thing that struck me — puts it behind *four* different 2026 fix releases at once.

## The version number is the whole report

Before I ran a single exploit I asked the server one question: what version are you? It answered 26.6.3, and that one string decides almost everything that follows.

| CVE | CVSS | What it does | Fixed in |
|---|---|---|---|
| CVE-2026-18963 | 9.1 | Anonymous reset-credentials bypass → takeover | 26.6.6 / 26.7.2 |
| CVE-2026-117691 | 9.1 | SAML redirect-binding signature bypass | 26.6.9 |
| CVE-2026-11800 | 8.1 | JWT algorithm confusion in the jwt-bearer grant | 26.6.4 |
| CVE-2026-9099 | 7.7 | Group reparent → realm admin | 26.6.4 |
| CVE-2026-103112 | 7.5 | Auth-session race between login and reset | 26.6.8 |

Every fix version in that right-hand column is higher than 26.6.3. So the recon step is not "scan for vulnerable endpoints", it is "read the banner and look up a table". I wrote that comparison as a check that fails loudly if the running version ever climbs past a threshold, which means the same script doubles as a regression test the day someone finally patches.

## The two I could stand behind

18963 I had already proven in the earlier post, so I rebuilt it as the opening move: anonymous request, finish someone else's reset, log in as them. The tell that it worked is blunt — the password I set returns a token, the original password returns a 400. Then I did the part I had skipped last time and minted an `offline_access` refresh token with the stolen credentials. That token keeps working after the session ends, which is the quiet bit people forget: the takeover is a moment, the refresh token is tenancy.

So far, so reproducible. The problem started with the other three.

## The two I could only watch for

Here is where I had to be careful with myself. 9099, 11800, 117691 and 103112 all have a detonation half and a telemetry half, and those halves need very different things.

- **9099** needs a start-time feature flag (`admin-fine-grained-authz`) switched on before the privilege escalation is reachable. My instance did not have it.
- **11800** needs a *federated* identity provider plus a forged algorithm-confusion assertion to actually impersonate anyone.
- **117691** needs a SAML broker and a crafted signed response, and — the deeper problem — its signature bypass rides in a query parameter (`%53AMLResponse`, the uppercase-escaped 'S'), which never reaches the event log at all. It lives at the HTTP layer.
- **103112** is a non-deterministic race with no public proof-of-concept.

I did not have an afternoon's worth of SAML broker and federated-IdP plumbing, and I was not willing to narrate an exploit I had not run. That is the easy trap in security writing: fill the gap with a plausible-sounding PoC and let the reader assume it fired. So I stopped at the honest boundary and built the *detection* for the two whose telemetry I could capture cleanly.

A group reparent leaves a real admin event. The jwt-bearer grant leaves a real token event. Those I captured off the live instance and wrote rules against the actual strings, not against what I imagined the strings would be:

```xml
<!-- CVE-2026-9099: a group gets reparented under another group. The authz bypass
     needs FGAPv2, but the reparent itself is a GROUP admin event either way. -->
<rule id="100429" level="12">
  <if_sid>100400</if_sid>
  <regex type="pcre2">operationType="(UPDATE|CREATE)".*?resourceType="GROUP".*?resourcePath="groups/[^"]*/children</regex>
  <description>Keycloak: group reparented (addChild) - CVE-2026-9099 privileged-group takeover surface</description>
  <mitre><id>T1098</id><id>T1484</id></mitre>
</rule>

<!-- CVE-2026-11800: any use of the jwt-bearer grant in an estate that doesn't
     expect it is the attack surface for the algorithm-confusion impersonation. -->
<rule id="100431" level="10">
  <if_sid>100400</if_sid>
  <regex type="pcre2">(type="JWT_AUTHORIZATION_GRANT|grant_type="urn:ietf:params:oauth:grant-type:jwt-bearer")</regex>
  <description>Keycloak: JWT bearer authorization grant used - CVE-2026-11800 algorithm-confusion surface</description>
  <mitre><id>T1550.001</id><id>T1606</id></mitre>
</rule>
```

Both fired on the real events. Both carry the MITRE technique IDs so they land somewhere useful in a dashboard rather than as orphan alerts.

## The two-hour detour I did not expect

The rules above look obvious in hindsight. They were not. I lost a good while on a third rule — "a password was reset, then the same source logged in" — that simply refused to fire, while these two fired first time.

The cause is a detail about how this SIEM's rule engine walks its tree. Every Keycloak event first matches one base rule, and child rules hang off it. But for any single event, only *one* child wins. The password-change event was already being claimed by an existing rule from the September work, so my new sibling never got a look in. It was not a regex problem. It was a precedence problem, and no amount of staring at the pattern would have shown it — I only found it by dumping which rule ID actually fired on the event and seeing someone else's number. I dropped the correlation rule rather than bolt it onto a chain I had already proven was flaky; a detection you cannot trust to fire is worse than no detection, because it tells you you are covered when you are not.

## Proving a rule can stay quiet

A detection rule that fires is half the evidence. The other half is proving it *doesn't* fire on ordinary traffic, or it is just a tripwire across the whole hallway. So I ran a negative control: an everyday group creation with no reparent, and an everyday login. Neither moved the counters on 100429 or 100431. The rules are specific to the shapes I care about, not to "something happened in Keycloak".

## Keeping myself honest

I ran the whole thing behind a gate ledger — every claim pinned to a command that has to exit zero and print an agreed success token, and each pass stamped with a signed receipt so I cannot later hand-wave a green tick I never earned. The tally at the end was nine passed, one abandoned.

That one is 117691, 103112, and the exploit halves of 9099 and 11800 — the detonations I listed above and chose not to fake. It is not marked done and it is not quietly deleted. It is written up as a handoff: enable the fine-grained-authz flag, stand up a SAML broker and a federated IdP, and the exploit side becomes reachable. Until someone does that, the detection is real and the PoC is not, and the ledger says so in those words.

I think that is the part worth keeping. Anyone can list five CVEs and imply they ran them. The useful muscle — the one I am actually trying to build — is knowing precisely where the thing you proved ends and the thing you assumed begins, and being willing to leave the second one visibly unfinished. When I tore the lab down, the patched server was exactly as I had left it, which is the only other claim in the whole exercise I care about being able to back up.
