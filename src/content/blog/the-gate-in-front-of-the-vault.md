---
title: 'The gate in front of the vault'
description: 'A workload with a valid SPIFFE identity could read a secret straight from OpenBao — authentication was enforced, authorization was not. Build 9 puts an OpenFGA relationship check in front of the vault, and ships the Wazuh rules that make both the decision and the raw read auditable. Rules 100892-100894.'
pubDate: 'Dec 16 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---
A SPIFFE identity tells you who a workload is. It tells you nothing about what that workload is allowed to read. For a while my lab quietly confused the two, and build 9 of my detection arsenal is about closing that gap and then watching it.

## The chain, and the hole in it

The setup is a small non-human identity stack. SPIRE issues short-lived JWT-SVIDs to workloads in the cluster. OpenFGA holds the authorization model — who is a `viewer` of what. OpenBao holds the secrets. A broker already sat in the middle, checking SVIDs and then proxying authorization queries to OpenFGA. On paper, a clean separation.

The hole was the last leg. The secret in OpenBao lived at `secret/data/nhi/demo`, behind a JWT auth role that trusted SPIRE. A workload fetched an SVID with the `openbao` audience, called OpenBao's `auth/jwt/login` directly, got a token, and read the secret. OpenBao checked that the SVID was real and correctly signed. It never asked OpenFGA whether this particular identity was supposed to read this particular secret, because nothing told it to.

So the authorization model was real, and the secret ignored it. Any workload holding a valid SVID with the right audience got the secret, in scope or not. That is the difference between authentication and authorization stated as a bug: the vault authenticated everyone and authorized no one.

## Putting the decision in front

The fix is a new route on the broker, `/secret`, and a rule about ordering: the authorization check happens before OpenBao is ever contacted.

A request to `/secret` carries the workload's SVID. The broker verifies it the way it already verifies SVIDs for the other routes — signature against the SPIRE OIDC JWKS, expiry, audience, and a SPIFFE-id allowlist — with the audience requirement parameterized so this route can demand the `openbao` audience specifically. Then it asks OpenFGA one question: is this identity a `viewer` of `document:nhi-demo`?

Only if OpenFGA says yes does the broker log into OpenBao with the workload's own SVID and return the secret. If OpenFGA says no, the broker returns `403` and never opens a connection to the vault. The deny costs nothing at OpenBao because it never gets there.

One wrinkle worth noting. OpenFGA will not accept a SPIFFE URI as a user id — the `:` and `/` that fill a `spiffe://` string are not legal in an OpenFGA identifier. So the broker maps the subject down to something OpenFGA will store, deterministically:

```
spiffe://iam.lab/ns/nhi/sa/demo  ->  user:iam_lab_ns_nhi_sa_demo
```

The tuple that grants access is written against that mapped id. Flip the tuple off and the same workload, with the same valid SVID, gets a `403`. That is the whole point: the identity did not change, the entitlement did, and the vault now respects the difference.

## Watching it

A gate you cannot see is a gate you cannot trust. Three Wazuh rules make this one legible.

When the broker issues a secret after an allow, that is rule 100892, informational — authorized access, logged. When it refuses on a deny, that is rule 100893 at level 10 — a workload asked for a secret the model says it may not have, which is exactly the probe you want to know about.

The third rule is the interesting one. A forwarder tails OpenBao's own audit log and ships every read of the protected path as rule 100894. This is deliberately independent of the broker. The broker's own authorized read shows up here too, which is fine — the signal is any read that has *no* matching broker issuance beside it. Before build 9 the direct path to the vault was simply invisible: a workload could skip the broker, log into OpenBao itself, and read the secret with nothing recording it. Now the vault read is always on the wire, so a read with no gate decision in front of it stands out instead of disappearing.

The negative control matters for the same reason. An authorized, broker-mediated read raises 100892 and must *not* raise the deny rule. A detection that fires on everything tells you nothing, so the test proves the allow path stays quiet on 100893 while the deny path lights it up.

## Why this is the capstone

The non-human identity story usually gets told as authentication: give every workload a cryptographic identity, rotate it, kill long-lived credentials. That is the easy and necessary half. The harder half is that an identity is not a permission. A perfectly attested workload can still be asking for something it has no business reading, and if the secret store trusts attestation alone, it will hand that something over.

Build 9 is the leg where the chain finally refuses. Identity, then authorization, then the secret — in that order, with a `403` available at the second step, and three rules so that both the refusals and the reads leave a trace.

Rules 100892-100894. The repo, with the broker route, the forwarder and the offline tests, is [nhi-secret-broker](https://github.com/chapter87/nhi-secret-broker).
