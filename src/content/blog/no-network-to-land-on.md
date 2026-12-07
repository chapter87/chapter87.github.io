---
title: 'No network to land on'
description: 'A VPN drops you onto the network and then trusts you. I wanted the opposite: prove who you are, get the one connection you are allowed, and leave no route behind. Here is the access broker I put in front of my lab, the error that lied to me about a base64 key, and the session it caught in my SIEM a minute later.'
pubDate: 'Dec 7 2026'
heroImage: '../../assets/blog-placeholder-3.jpg'
---

The usual way to reach a machine inside a private network is a VPN and then SSH. The VPN puts you *on* the network, and from there you can see and reach whatever the firewall rules let you. You authenticate once, at the edge, and then you are a trusted thing roaming inside. It works, and it has bothered me for a while, for the same reason the two-minute poller I [wrote about last week](/blog/two-minutes-late-and-holding-a-master-key/) bothered me: the credential and the blast radius are both bigger than the job needs.

So I wanted to try the inverted model in my own lab. Not "let me onto the network and trust me," but "tell me which one host you are allowed to reach, give me exactly that connection, and when I hang up, the path is gone." No network to land on. That is roughly what people mean by zero-trust network access, and the open-source tool I reached for is HashiCorp Boundary.

## What the broker actually does

Boundary sits between you and the thing you want to reach. You authenticate to a *controller*. The controller knows which *targets* your role is allowed to open — a target is a named thing like "that console's web port," not an IP you type. When you ask for one, a *worker* proxies the single connection on your behalf. You never learn the host's address, you never get a route to its network, and the session is a discrete event with a beginning and an end that the controller recorded.

The line in the whole build I most wanted to see was `authorize-session` coming back with a session id. That is the moment the broker says "yes, you may reach this target," and hands over a brokered path to a host the client never addressed. When that returned an `s_...` id against a real console in my lab, the idea was no longer a diagram. The client had access to a machine it had no route to.

## The error that lied to me

Getting there was not clean, and the part that cost me the most time is almost funny. Boundary encrypts its own secrets with keys you give it in the config file. I did the sensible thing and put the keys in an environment variable, referenced as `env://BOUNDARY_KMS_ROOT`, the same way the database connection string is wired. Boundary refused to start: *illegal base64 data at input byte 3*.

Byte 3 of my key was fine. I regenerated it, checked the length, checked the padding, decoded it by hand. Still byte 3. What was actually happening is that Boundary resolves `env://` for the database URL but *not* for the encryption key field — so it took the literal text `env://BOUNDARY_KMS_ROOT`, tried to base64-decode *that string*, and choked on the `:` at, yes, byte 3. The fix is to inline the key bytes directly in the config. The error was true and completely misleading at the same time, which is the most expensive kind.

The second trap was quieter. The container image drops from root to an unprivileged user as it starts, which is the right thing for it to do. But it means the config file has to be world-readable and the directory it writes its audit log into has to be writable by that dropped user, or the process dies on a permission error that looks like a config problem. A chunk of an evening went into realising the server wasn't rejecting my settings, it just couldn't open its own files.

## The half that matters to me: it watches itself

A broker that gives out access is only half an identity story. The other half is whether anyone can *see* it happen. Boundary writes an audit event for every request, so I turned that on and pointed a small forwarder at it.

The forwarder reads the audit stream and ships a one-line summary of each interesting event to my SIEM — the kind of event (an authentication, a brokered session), the endpoint, and the client address. Deliberately nothing else: no tokens, no request bodies, no secrets cross that wire. It drops the noise too, the read-only polls and the chatter the controller and worker exchange to coordinate, so what lands in the SIEM is signal rather than a heartbeat every second.

On the SIEM side, two rules: one that fires on any Boundary event at a low level, and a louder one that fires specifically when a target session is brokered. The reason I care about the loud one is that a brokered session is exactly the thing an attacker would want to abuse if they got a foothold on the broker. I want that on a dashboard, not buried.

The test was the satisfying bit. I authorized a session from the client, watched the `s_...` id come back, and about a minute later the alert for a brokered session was sitting in my SIEM. The broker had narrated its own most sensitive action to the thing that watches it. That is the whole point: access and the record of access, arriving together.

## The standing key I left behind

I should be honest about what I did *not* solve, because it is the irony of the whole exercise. I built a system whose entire pitch is "no standing access, no credential lying around" — and to make it boot, I left its root encryption key inlined in a file on disk. A standing secret at rest, in the service designed to abolish standing secrets. For a lab that only listens on loopback this is a fine trade, but it is the first thing I would fix before this was anything more than a lab. The keys belong in a secrets engine that hands them over at start time, or in a container secret, not in a config file I have to remember to keep out of version control.

## Where it goes

Two next steps are already on the list. First, authentication through the identity provider over OIDC, so people log in as themselves through the IdP instead of a local password the broker owns. Second — and this is the one I actually want — dynamic credentials: the broker asks a secrets engine for a short-lived credential *at the moment you connect*, injects it into the session, and lets it expire. At that point there is no standing credential to the target at all, and no network to land on either. The access exists for the length of the call and then it does not.

The build, with the config, the bring-up script, the forwarder, the detection rules, and the seven acceptance gates I held it to, is on my GitHub: [boundary-ztna-lab](https://github.com/chapter87/boundary-ztna-lab). Keys are placeholders there, for reasons this post should make obvious.
