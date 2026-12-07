---
title: 'Two minutes late, and holding a master key'
description: 'My SIEM watched the identity provider by parking a super-admin token on disk and polling every two minutes. Both halves of that sentence were the problem. Here is how I got to real-time events with no standing credential at all.'
pubDate: 'Dec 7 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---

For a while, the way my security monitoring watched my identity provider was this: a small script on the SIEM box held a super-admin API token and, every two minutes, asked the identity service "anything happen?" It worked. It also bothered me, and it took me a bit to articulate why. Both halves of that sentence are a liability.

The two-minute part is a blind window. If someone resets an MFA factor, grants themselves an admin role, and deletes the evidence inside the same two minutes, my detection sees the aftermath, not the act. Two minutes is a long time in an account takeover.

The master-key part is worse. A long-lived super-admin token, sitting on disk, on the one box an attacker most wants to own. The SIEM is supposed to be where you watch everything from; it should hold the *least* interesting credentials in the building, not the most. I'd written before about [secrets that stay valid long after you know they've leaked](/blog/secrets-that-stay-valid-after-you-know/), and here I was, voluntarily keeping a god token warm on my most sensitive host so a cron job could poll with it. I'd built my own little hostage situation.

## Push beats poll

Most identity providers will push events to you the instant they happen, instead of making you ask. You stand up a URL, they POST a batch of events to it the moment something occurs, and they authenticate themselves with a shared secret in a header. Crucially, that path needs no admin token — the provider is calling *you*, proving who it is with the secret, not the other way round.

So I built the receiver first. A tiny stdlib HTTP server, bound to localhost, that checks the shared secret, strips the events out of the payload, and appends each one as a line of JSON to a log file. In front of it, a tunnel that gives it a public HTTPS address with an automatic certificate, so the provider on the public internet can reach a service that is otherwise only listening on loopback. The provider verified the endpoint, I subscribed to the event types I cared about — sign-ins, MFA changes, account lockouts, user and group lifecycle, privilege grants — and events started landing in real time. First half done.

## The last mile, and an inversion

Then the annoying part. My SIEM doesn't live on the same machine as that receiver. It runs on-prem, in a container on my home server, and that container isn't on the overlay network the receiver sits behind. It simply has no route to the receiver's private address. The events were arriving at the edge; they couldn't get the last hop home.

Three ways to fix that, and the one you pick says something about how you think:

1. Put the SIEM on the overlay network too, and let it reach in privately. Cleanest data path, but it adds network reach to the box that should have the least.
2. Relay through an always-on workstation that can see both sides. Works, until the day that workstation is asleep and you've got a silent gap.
3. Turn it around. Let the SIEM *pull* from the tunnel's public side, over the internet, behind its own separate secret.

I went with the inversion, and I think it's the right call for a monitoring box. The SIEM already had outbound internet. The tunnel already presented a valid certificate, so the pull is TLS-verified with no special trust. I added a second endpoint to the receiver — a read side, gated by a *different* secret from the ingest side — that hands back the log from a byte offset you give it, and tells you the new offset in a header. The puller on the SIEM stores that offset, so each run only moves bytes it hasn't seen. No admin token anywhere in this. The security box holds one narrow pull secret and nothing else.

## The null that fired but never landed

One sharp little bug on the way, the kind you only find by staring at why an alert exists but can't be found later. The log shipper turns a JSON `null` into the literal string `"null"`. The indexer, meanwhile, has already seen that same field as an object in other events. A field that's an object here and the string "null" there is a type clash, and the indexer quietly rejects the record. The alert *fires* — the rule matches — but it never lands in storage, so it's invisible when you go looking. The fix is boring and essential: strip null-valued keys at the point of ingest, before they ever reach the pipeline. I'd solved it once already for the old poller and had to remember to carry the same guard into the new path.

## Eight seconds, and the part nobody enjoys

The test was the satisfying bit. I created a throwaway group and deleted it. The create and the delete both rode the push, got pulled down, and raised alerts in my SIEM in about eight seconds, end to end. Down from a two-minute poll to roughly real time, and the detection is the same rules I already trusted.

Then the unglamorous payoff, which is really the whole point. With the new path proven, I could finally disable the poller and shred the super-admin token off the SIEM box. Standing credential gone from the host.

Except — and this is the exact lesson from last time, now biting me in the mirror — pulling the token file off the disk is not the same as revoking it. A removed secret is not a revoked secret. The token no longer sits on my security box, which is good, but it is not *dead* until the identity provider says it's dead, and that's a revoke in the admin console, not a `shred` on a file. I'd half-forgotten my own rule in the moment, destroyed the on-disk copy a beat before I'd killed it upstream, and left myself a token that's homeless but still valid. It's a throwaway dev tenant with made-up users, so the stakes are small, but the shape of the mistake is the one that matters at real scale: I deleted the easy copy and told myself the hard part was done.

The real win here wasn't the real-time alerting, nice as the eight seconds feels. It was removing a standing admin credential from the box that can least afford to hold one. Detection is cheap and mostly solved. Standing access is the liability you actually carry. Every poller that holds a token is a small hostage situation you set up yourself — and the last step of taking it apart is the one it's easiest to skip.
