---
title: 'The certificate my CA refused to sign'
description: 'I gave the lab a certificate authority that hands out credentials good for thirty minutes, so nothing has to keep a standing key around. Then I wired up the alert I actually care about — not when it signs something, but when it says no.'
pubDate: 'Dec 7 2026'
heroImage: '../../assets/blog-placeholder-4.jpg'
---

[Last time](/blog/no-network-to-land-on/) I built an access broker I was pleased with and then admitted the embarrassing part: to make it boot, I'd left its root encryption key sitting inline in a file on disk. A standing secret, in the service whose whole job was to get rid of standing secrets. I said the real fix was to stop keeping the key at rest. This is the other half of that thought, aimed at a bigger target than one key.

Most of the credential problems I keep tripping over come down to one thing: lifetime. A secret that lives for a year is something you have to store, rotate, and watch for a year, and every day of that year it's a thing worth stealing. A credential that lives for thirty minutes is barely worth the trouble — by the time anyone misuses it, it's expired, and there was never a long-lived copy lying around to grab in the first place. The trick isn't to guard long-lived credentials better. It's to make short-lived ones so cheap and automatic that nothing needs a long-lived one.

That's what a certificate authority is for, so I put one in the lab: Smallstep's `step-ca`, running as a small internal CA that issues X.509 certificates to workloads. It comes up on rootless Podman, initializes its own root and intermediate on first run, and signs leaf certificates on request. The satisfying moment in the build was issuing a certificate and watching it come back valid from 17:39 to 18:40 — a one-hour life, and I'd asked for shorter. By the time you could do anything untoward with it, it doesn't exist anymore. Multiply that across every service identity and the whole category of "an old key leaked and nobody noticed" starts to shrink.

## The alert I actually wanted

Here's where it got interesting. A CA that issues certificates is going to issue a *lot* of them — that's the point, it's cheap and constant. Alerting on "a certificate was issued" would be alerting on the thing working correctly, thousands of times a day. Useless noise.

The event I care about is the opposite one: **a certificate the CA refused to sign.**

The provisioner I set up caps certificate lifetime at twenty-four hours. So I asked it for a seventy-two-hour certificate — the kind of thing you'd request if you wanted a credential that outlived a shift, a deployment, an incident window. The CA said no. It came back with a plain refusal: the requested duration is more than the authorized maximum. Exactly right. A short-lived PKI should refuse to hand out a long-lived credential, and it did.

That refusal is the signal. Something asking for a credential the policy forbids is either a misconfiguration worth fixing or an actor worth watching, and in both cases I want to know. So the CA's request log goes to a small forwarder that reads each signing request, works out whether it was issued, issued-but-suspiciously-long, or refused, and ships a one-line summary to my SIEM. The refusals raise an alert. No private keys, no tokens, no certificate contents leave the box — just the shape of what happened.

## Why a refusal is an honest thing to alert on

I've been burned before by alerts that fire for the wrong reason — a check that goes green while testing nothing, a rule that matches because of a coincidence rather than the thing it's named for. The refusal alert has a property I like: the only way to make it fire is for the CA to genuinely enforce its own policy. You can't fake it into alerting by sending a well-formed request, because a well-formed request gets a certificate and never reaches the refusal path. To see the alert, something actually has to be denied. The positive control is built into the mechanism. That's rarer than it should be, and it's worth reaching for when you can get it.

## The things that cost me time

Three, quickly, because they'll cost you the same way:

- **The CA only speaks HTTPS.** It's a certificate authority; of course it does. But it means a health check without telling your client to accept the CA's own certificate just fails, and it fails looking exactly like the service is down when it's fine.
- **First-run initialization is driven by environment variables** — the name, the hostnames, the provisioner, the key password. On an already-initialized volume it skips straight to serving, which is what lets the bring-up script be safe to run over and over.
- **The twenty-four-hour cap is a feature, not an obstacle.** The temptation, when a demo won't do what you want, is to raise the limit. Don't. The cap refusing an over-long request is the entire behaviour worth having, and the entire thing worth alerting on.

## What I didn't fix

Same confession as last week, smaller key. The CA's signing-key password is still handed in as an environment variable. It's a much smaller standing secret than a root encryption key in a config file, and for a loopback lab it's a fair trade, but it's the same class of sin and I know it. The next move is to have a secrets engine release that password at start time rather than keep it set. After that: let workloads enrol themselves over ACME instead of being handed certificates, issue SSH certificates from the same root, and wire the CA underneath the access broker and a workload-identity system so that short-lived certs and machine identity are one thing instead of two.

The build — the bring-up, the forwarder, the detection rules, and the six gates I held it to — is on my GitHub: [stepca-workload-pki](https://github.com/chapter87/stepca-workload-pki).
