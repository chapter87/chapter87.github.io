---
title: "The admin never logged in"
description: "On a FreeIPA realm I minted a Kerberos ticket as the domain admin without the admin's password, without a prompt, without the admin being anywhere near a keyboard. The feature that let me do it is one web apps use on purpose, which is exactly why the detection was hard: the server does the same move on every click."
pubDate: 'Dec 9 2026'
heroImage: '../../assets/blog-placeholder-5.jpg'
---

I had a keytab for a web service account. Not admin's password — a service's key, the kind an app uses to talk Kerberos. From that, and nothing else, I asked the KDC for a ticket that said I was `admin`, then handed that ticket to the directory and read it back as `admin`. The real admin was not involved. No login, no MFA, no notification. The account just got borrowed.

This is S4U — "service for user" — and it is not a bug. It is a feature called constrained delegation, and plenty of legitimate setups depend on it.

## Why this exists at all

Picture a web app that needs to call a backend database *as the person using it*, so the database's own permissions apply. The user authenticated to the web app, not the database. So Kerberos has two extensions. **S4U2Self** lets the service get a ticket to itself on behalf of a user — even a user who authenticated some other way, say a client certificate. That is "protocol transition." **S4U2Proxy** then lets the service carry that identity forward to a named backend. Together: the user logs into the website with a smartcard, the website turns around and talks to the database as them. Useful. Common.

The catch is the trust you grant. A service configured for protocol transition can mint a ticket as *anyone*, because the whole point is that the user never had to prove anything to it. If you then let it delegate to a backend, it can present *anyone* to that backend. Including admin. The keytab becomes a skeleton key for every account the service is allowed to impersonate.

On my lab realm I set up exactly that — a `HTTP/web.ipa.lab` service with a delegation rule to the directory — and drove it from a script. `chain admin` does the two steps back to back. It worked on the first honest try, which is the part that should bother you. One file on disk, and I was admin at the backend.

## The detection problem is the opposite of rare

Here is where it got interesting. The KDC logs all of this. So I thought: easy, alert on S4U. Then I actually read the log.

FreeIPA's own management framework uses S4U2Proxy on **every single action in the web console**. Open a page, it delegates. List users, it delegates. The baseline isn't quiet with the occasional suspicious spike — it's a constant hum of exactly the thing I wanted to catch. "A delegation happened" is not a signal here. It is the weather.

The source address didn't help either. Every request reaches the KDC from the same host, so the attacker and the framework share an IP. The thing I'd normally lean on — group by source, find the odd one out — was dead on arrival.

What's actually different is the *shape*. The framework already holds a real ticket for the user (it got one through the browser's SPNEGO handshake), so it only ever does the second step, S4U2Proxy. It never needs S4U2Self, because it isn't inventing an identity — it was handed one. My attack had no such ticket. I had to fabricate the identity first with S4U2Self, then forward it. So the tell is the **pair**: a protocol-transition S4U2Self immediately chained into an S4U2Proxy, from the same service, for a privileged account. The framework never produces that pair. The attack can't avoid it.

## Stitching the log back together

Getting that pair out of the log was fiddlier than I expected. MIT's KDC writes an S4U request as two lines. The first is the normal `TGS_REQ` with the client address and the service principal. The second, same process id, is a short continuation: `... PROTOCOL-TRANSITION s4u-client=admin@IPA.LAB`. The impersonated name is on the second line; the service and the address are on the first. Neither line is complete on its own.

So the forwarder keeps the last `TGS_REQ` it saw per process id and joins the continuation to it. That also let me drop the framework's noise cleanly — if the service doing the delegating is the IPA server's own principal, I don't forward it at all. Everything that survives is somebody else's delegation.

## The rule that quietly didn't fire

I wrote the correlation rule, ran the chain against admin, and got nothing. No alert.

The mistake was a good one to make once. My chain rule said "fire on an S4U2Proxy for admin, if there was a matching S4U2Self just before it." I pointed the lookback at the plain S4U2Self rule. But a S4U2Self *targeting admin* had already climbed to a more specific, higher-severity rule — the one that says "protocol transition against a privileged account." The SIEM records the most specific match, so the id I was waiting for never appeared in the history. For an ordinary user it would have worked, because that one doesn't escalate. For admin — the only case I care about — it silently didn't.

Fixed by looking back for the escalated rule instead. Then the level-12 lit up every time.

I made it prove the other direction too. A benign S4U2Self for `alice` — a normal user — has to stay quiet on the privileged rules, or the whole thing is theatre. It does: `alice` raises the informational S4U2Self and nothing more; `admin` raises the privileged one and the chain. Ran both, every run, before I called it done.

## What I'd tell a defender

If you run FreeIPA — or any Kerberos realm with delegation — find every service principal that's trusted for protocol transition and write them down, because each one's keytab is worth exactly as much as the most privileged account it can impersonate. Then don't try to alert on delegation happening. Alert on the shape that your legitimate services don't have: identity invented and immediately forwarded, aimed at someone who matters. Build the alarm around what's normal, not around what's rare, because here the attack *is* the normal thing, done by the wrong principal.

The code — attack harness, the log forwarder, and the Wazuh decoder and rules — is on [GitHub](https://github.com/chapter87/freeipa-kerberos-detection). As always it's a lab, the thresholds want tuning, and the point is the method, not the numbers.
