---
title: 'Five chains, one evening: what linked attacks look like from the SIEM'
description: 'Single attacks are easy to demo. This time I linked them: a guessable service password became the whole domain, a stolen workload token became a secret, a cookie off the wire became a session. Output included, controls included, and an honest list of what failed, what I could not run, and what nothing detected.'
pubDate: 'Dec 7 2026 22:15'
heroImage: '../../assets/blog-placeholder-2.jpg'
---

The previous post was ten separate attacks with their output. Separate attacks flatter the defender. Real intrusions are chains, where each step is small and the damage is in the links.

So this evening I ran chains. Same rules as before: my own lab, my own accounts, my own phones. Output is copied from the terminal with addresses, names, hostnames and rule numbers replaced by `<placeholders>`, and alert text trimmed to one line. Every step has a control that shows the check can fail.

I also set out to run three things I could not run. They are at the bottom, with the reasons. Leaving them out would make the evening look tidier than it was.

## Chain 1: one seasonal password to the whole domain

The setup is two ordinary mistakes, staged on purpose in a lab directory: a service account whose password is a season and a year, and replication rights granted to that account because "the sync tool needed it".

**Step one.** As a plain domain user, ask the directory for a service ticket for that account. Any user may. The ticket is encrypted with the service account's password, so it can be attacked offline.

```
ticket_etype=23 wordlist_size=1820 cracked_len=11 logon_with_wrong_pw=0 logon_with_cracked_pw=1
```

1,820 candidates: ten words, thirteen years, a few suffixes. It fell in seconds. The control is the wrong password failing to log on; the proof is the cracked one succeeding.

**Step two.** Use that account's replication rights to ask the domain controller for other accounts' secrets, the way a second domain controller would.

```
low_priv_secrets=0 krbtgt_hash_lines=1 administrator_hash_lines=1
```

The plain user got nothing. The service account got the two that matter most.

**Step three.** From a phone on the Wi-Fi, log on to a member server using only the administrator's stolen hash. No password was ever known.

```
zero_hash_admin=0 stolen_hash_whoami_is_domain_admin=1 ran_on_member_server=1 smb_exec_output_blocked_by_av=1
```

That last field is the defence scoring a point. The server's built-in antivirus killed the two noisiest remote-execution methods. The quieter remote-management channel went straight through.

What the SIEM saw:

```
20:53:28 level 12 | Kerberoast suspected: RC4 service ticket for <svc-account>
                    requested by <plain-user> | T1558.003
20:53:40 level 15 | DCSync: directory replication requested by <svc-account>
                    (possible credential theft) | T1003.006
20:57:35 level  6 | Successful Remote Logon - User: Administrator - NTLM
                    authentication, possible pass-the-hash | T1550.002
```

The middle one was already in place and fired at the highest level. The first did not exist at the start of the evening: the roast was silent until I wrote the rule, then I ran the attack again to prove it fires. The third is a stock rule at level 6, which in practice means nobody looks. A domain administrator logging on with NTLM from a phone deserves better than a 6.

## Chain 2: a workload's identity, used from the wrong workload

In the lab cluster, workloads have no passwords. Each gets a short-lived signed identity token and trades it for secrets. An earlier round found that a stolen token replayed from outside the cluster was accepted, and I fixed that by only accepting logins from cluster addresses.

That fix has a hole the size of the cluster.

```
rogue_pod_own_identity=0 stolen_identity=<ns>/sa/<workload> replay_from_outside_cluster_accepted=0
  replay_from_rogue_pod_login=1 secret_read=1 different_pod_ips=yes
```

A second pod, which the identity system correctly refuses to give any identity, presents the first pod's stolen token and reads its secret. From outside the cluster the same token is still refused. "Inside the cluster" was never the same thing as "the right workload".

```
20:58:58 level 10 | workload logins from different pod addresses within 5 min -
                    possible in-cluster token replay | T1528
```

New rule, tested with a control: the same pod logging in twice does not fire it. Its known cost is written into the rule: two honest workloads logging in close together will also match.

One more thing I found here, by accident. The log forwarder for this stack had silently stopped. Every detection for it was dead until I restarted the forwarder, and nothing had told me. It is the second time.

## Chain 3: racing the owner for a brokered session

The lab's access broker hands a client a one-off authorization token for a session. I copied one.

```
corrupted_token=refused | owner_first: owner_connections=1 copy=refused
                        | thief_first: thief_connections=1 owner=refused
```

The broker binds the session to whoever connects first. If the owner gets there first, the copy is useless. Good design. If the thief gets there first, the thief is in and the owner is locked out of their own session, which looks to the owner like a glitch.

My first version of this test said the copy worked while the owner was connected. It was wrong. The "owner" in that test had opened a session but never sent a byte, so the thief was in fact first. I only caught it when a hardening step that should have changed the result did not. **Detection: none.** The broker's audit trail records the session being authorized, not who used it.

## Chain 4: an access-proxy session, replayed from another host

Log in to the lab's access proxy with password and one-time code. Copy the session cookie and bearer token to a different machine.

```
login_host_differs_from_replay_host=yes no_credentials=403 replay_from_other_host=200
  owner_logout=200 replay_after_logout=403
```

No password, no code, different address: accepted. It stops when the owner logs out. **Detection: none.** That host does not ship logs to the SIEM at all.

## Chain 5: a session lifted off the wire

The last post captured a password in transit. A password still has to get past a second factor. A session cookie does not.

One phone logs in to the identity provider over plain HTTP. The other phone, on-path through a single poisoned neighbour entry, reads the cookie out of the victim's next request and replays it from its own address.

```
victim: second_request=302 1 | cookie_bytes_captured=596 code_without_cookie=0
  token_issued_to_attacker_as_victim=1 victim_arp_restored=yes
```

Without the cookie the attacker gets a login page. With it, the identity provider issues tokens in the victim's name.

```
21:01:25 level 12 | possible session replay - <victim> authenticated from 2+
                    distinct source addresses within 600s | T1550.004
```

This one I am pleased about. The rule was written two posts ago for a phishing proxy. It caught a completely different theft technique because it describes the consequence, one user in two places, not the method.

The phone taught me something too. The first three runs hung, and left the victim phone's traffic pointing at an attacker that had stopped forwarding. The attacker phone had gone to sleep mid-attack, timers and all. A wake lock fixed it. An attack tool that dozes off while holding someone's traffic is its own kind of outage.

## What I could not run

- **Enterprise Wi-Fi evil twin.** The injection-capable adapter was not plugged into this machine and the work needs root. Not attempted.
- **Passkey against the phishing proxy.** Browsers only allow passkeys on HTTPS origins. The lab identity provider is on plain HTTP. It needs TLS first, which chain 5 argues for anyway.
- **Removing TLS pinning from a real app.** The training app does not pin, and I had not chosen an app of my own to target.
- **The autonomous agent.** I pointed an AI attack agent at the same lab to compare its findings with mine, on a small local model only, because nothing about my lab leaves the building. The first launch never started: the model took longer to load than the agent was willing to wait. The second ran for its full 25 minutes, got through four turns, and reported nothing. That is a hardware result, not a verdict on agents. On this machine the model runs mostly on the CPU, and a hunter that thinks for six minutes per step is not a hunter.

## The score

| Chain | Worked | Alert |
|---|---|---|
| 1. Roast, replicate, pass the hash | yes, antivirus blocked two of three exec methods | 3 of 3 steps (one rule written tonight, one too quiet) |
| 2. Workload token from the wrong pod | yes | yes (rule written tonight) |
| 3. Broker session race | yes, only if the thief is first | no |
| 4. Access-proxy session replay | yes | no |
| 5. Cookie off the wire | yes | yes (existing rule) |
| Autonomous agent | no: 4 turns in 25 minutes, nothing found | n/a |

Three of five chains were seen. Two of the rules that saw them are hours old, which is the uncomfortable part: before tonight only chain 5 and the middle of chain 1 would have raised anything worth reading.

The pattern across all five is the same. A token, a hash, a cookie, a ticket: each is a thing that proves identity and can be copied. Every defence that held tonight bound the proof to something the thief did not have, the first connection, the cluster, the logout. Every defence that failed trusted the proof on its own.
