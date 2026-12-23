---
title: 'The alert that names the attacker'
description: 'My kill-chain correlator could say an identity attack was happening but not who was doing it, because it joined alerts on time alone. This is the layer that resolves the actor behind each alert with union-find over the identifiers the alerts already carry. Tonight an autonomous agent gets to test it blind.'
pubDate: 'Dec 23 2026'
heroImage: '../../assets/blog-placeholder-2.jpg'
---
A week ago I closed out a ten-build identity detection arsenal. The last build was a correlator that reads the SIEM's own alert stream and raises one kill-chain alarm when several of the individual detections fire inside a short window. Nine scattered alerts become one story a human can act on. I was pleased with it, and in the same post I wrote down the one thing it could not do: it correlates on time, not on identity. It could tell me an identity attack was crossing the lab end to end. It could not tell me who was doing it.

That bothered me enough to come back to it.

## Why "when" is not "who"

The capstone kept a 900-second window and counted distinct stages. Three or more arsenal detections firing close together, across planes an attacker would actually walk through in order, earned one loud alert at the top of the board. In a lab with one hand on the keyboard that is usually right. It is also easy to break.

Run two unrelated things at once — a noisy credential-stuffing script against the SSO portal and, separately, a misbehaving service account reading configs it shouldn't — and the window sees four stages inside 900 seconds and declares a kill-chain. There isn't one. There are two small events that happened to overlap. A window has no way to tell "one attacker touched four planes" from "four things happened this minute". It only knows the clock.

The fix is the thing I'd deliberately left out of the capstone and flagged as future work: cross-plane entity resolution. Figure out the actor behind each alert, then correlate per-actor instead of per-window.

## The identifiers are already in the alerts

The useful part is that I did not need to collect anything new. Every detection in the arsenal already ships the thing that identifies whoever acted. The SSO plane logs a source address. The Proxmox token abuse logs the service account and the token id. The AD CS build logs the certificate principal in the enrollee's SAN. The Kerberos build logs the account the ticket was minted for. The NHI broker logs a SPIFFE id. They were all sitting in the alerts; nothing was reading them as *identity*.

So the first piece just pulls them out. For each alert I extract whatever identifiers are present and namespace them — `ip:`, `user:`, `token:`, `cert:`, `spiffe:` — so a username that happens to look like an address can never be mistaken for one, and two planes' numeric ids can't collide into a fake match.

## Union-find, in plain terms

Here is the whole idea. Two identifiers that show up in the *same* alert belong to the same actor, by construction. The token and the source address that presented it are one actor. The certificate SAN and the account that enrolled it are one actor. You don't have to guess that; the alert put them side by side.

Union-find is the data structure for exactly this. Think of it as a pile of name tags where every tag points at another tag, and following the arrows always lands you on one "representative" per group. When a new alert arrives, I take the identifiers in it and point them all at the same representative. Do that across a whole session and the groups grow on their own.

The payoff is the transitive case, which is what real intrusions look like. An attacker comes in from one address and seizes a service account — those two land in one alert, so they're now one group. Later the same account acts from a *different* address and mints a token. The new address and the token join the account's group, because the account is the shared link. No single alert ever named the address, the account and the token together. The structure stitched them anyway. The cluster ends up being "this attacker and everything they touched", which is what you actually want to put a name to.

A stage is then credited to whichever cluster its identifiers resolve to, and the kill-chain fires only when *one cluster* collects enough distinct stages. When it fires, it names the actor:

```
event=killchain_detected  stages=3
actor=<cluster root>
ids=ip:<addr> | user:<service account> | token:<id>
stages seen: sso_stuffing, delegation_abuse, hypervisor_control
```

That last block is the whole point. The time-only correlator could emit everything but the `ids` line. This one leads with it.

## Proving it without the lab

The resolver is pure and side-effect free — alerts in, an emission or nothing out — so I could test it as plain logic with no services running. Seventeen tests, all green.

The two that matter most are opposites. One feeds three stages that all trace back to a single actor through the transitive chain above and checks the alert fires and names that actor. The other feeds two stages from one attacker and two from another, overlapping in time: a window would see four and cry kill-chain, and the per-actor layer has to stay silent because neither actor reached the threshold. It does. There's also the ugly-but-necessary case — alerts that carry no usable identifier at all must not get swept into one phantom actor, so they're kept but never linked.

```
$ python3 test_attribution.py
...
Ran 17 tests in 0.001s
OK
```

It supplements the capstone, it doesn't replace it. The honest "we correlate on time" layer still runs. This sits on top and adds "and here's who", when the alerts carry enough to say so. When they don't, it says nothing rather than guessing — which is the behaviour I want from anything that's going to put a name next to the word "attacker".

## Tonight

I'm going to let something else decide whether any of this holds up. Tonight I point an autonomous pentest agent at the range — a local, self-hosted brain, no cloud — and turn it loose as a blind red-team test. It gets no map and no hints. It attacks across whatever planes it can reach, in whatever order it chooses, and the lab has to do the rest on its own: detect each stage, resolve the identifiers, and decide whether one actor is walking a chain or whether it's just a noisy evening.

The question is narrow and I either get to tick it or I don't: when a machine attacks the way a machine attacks, does the lab catch the chain, and does it name the hand on the keyboard?

## The result

I turned the agent loose and it ran blind for thirty-seven minutes — six workers, no map, 1,580 requests across every plane it could reach. Here is the honest outcome, and it isn't the one the section above was fishing for.

It never authenticated. It enumerated hard — the SSO realm, the hypervisor, a file-sync box, the SIEM's own dashboard — and filed five findings, all low-severity information disclosure: version banners, a couple of 500s leaking paths, one unauthenticated job trigger. It never obtained a credential, a token, a cookie or a certificate. The identity-brokering bug it was pointed at was enumerated and never exploited.

So the attribution layer got exactly the degenerate input I'd warned it might: one source address and nothing else. No account to seize, no token to mint, no second identifier to stitch to a first. It did the thing I built it to do in that case — it resolved everything to a single actor and it did not fire the kill-chain, because no cluster ever gathered the distinct escalation stages that would earn the word. It stayed quiet instead of inventing a story.

That is a smaller result than "it named the attacker," and I would rather report it straight than dress it up. What got tested tonight was the engine's restraint, not its naming. An unauthenticated scanner is precisely the case where a time-only window might still cry kill-chain off four overlapping probes; the per-actor layer had one honest answer — one actor, no chain, nothing escalated. The naming power — union-find stitching an address to an account to a token — is still carried by the seventeen offline tests, because tonight's attacker never handed over the second identifier that would exercise it live.

The lab held. The detection and attribution behaved correctly for what happened. And the headline I wanted — the alert that names the attacker — is still waiting for an attacker that actually logs in.

The code — the resolver and its tests — is in the kill-chain range repo under `chapter87/`.
