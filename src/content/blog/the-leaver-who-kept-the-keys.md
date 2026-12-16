---
title: 'The leaver who kept the keys'
description: 'Apache Syncope has no Separation-of-Duties feature and its AD was unreachable — so I built the governance detection from its own REST state: SoD toxic pairs, and leavers suspended but never stripped of access. Wazuh rules 100850-100856.'
pubDate: 'Dec 16 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---
Ask an auditor what they want to see from an identity team and you rarely hear about Kerberos. You hear three questions. Who joined, moved and left, and can you prove it? Can anyone both raise a payment and approve it? When someone left, did their access leave with them?

Joiner-mover-leaver, Separation of Duties, orphaned access. Build 8 of my detection arsenal puts a Wazuh alert behind each of them.

## The estate

My homelab runs Apache Syncope 4.0.7 as the authoritative identity source. A second estate, midPoint 4.11.1 with OpenLDAP, is governed separately and stays out of this story. Syncope holds one realm (`/`), a few existing demo users, and four groups that matter here: `Engineering`, `Finance`, `payments-initiator` and `payments-approver`.

Wazuh already watches the rest of the lab. It knew nothing about Syncope.

## Two dead ends

The plan was reconciliation. Syncope has one external resource configured, an Active Directory. Compare what Syncope believes with what the directory holds, alert on the difference.

That died early. The Syncope node cannot resolve the domain controller: `UnknownHostException`. So live reconciliation was out, and I dropped the directory from the design. If the detection only reads Syncope's own state, it works on any Syncope install regardless of what is wired up downstream. Losing the directory made the build smaller and easier to move.

The second dead end was more interesting. I had assumed Syncope would have a Separation-of-Duties feature I could alert on. It doesn't. Syncope has no "incompatible roles" construct, nothing that says these two groups may not sit on the same person. You can assign `payments-initiator` and `payments-approver` to one user and Syncope will accept it without comment.

So SoD here is an external control. A small policy file lists the toxic pairs:

```json
{ "toxic_pairs": [["payments-initiator", "payments-approver"]] }
```

That is not a shortcut. If you run Syncope, that is where the control has to live.

## Reading Syncope's own state

The correlator is one Python daemon, `syncope_recon.py`, on a separate host. Nothing is installed on the Syncope node. Every 10 seconds it pulls every user over REST and records three things for each: the group set, the resource assignments, and whether the account is suspended.

Then it does three checks. It diffs the snapshot against the last one to find joiners, movers and leavers. It tests each group set against the toxic pairs. And it flags any suspended user who still holds a group or a resource.

Each finding leaves as a syslog line tagged `syncope`, and a dedicated Wazuh decoder picks out `sy_event` and `sy_user`.

## The toxic pair

The first scenario creates `g8-sod` in `Engineering`, then moves the account into both payment groups. Within one poll:

```
corr-host syncope: event=mover user=g8-sod added=payments-approver+payments-initiator removed=-
corr-host syncope: event=sod-violation user=g8-sod pair=payments-initiator+payments-approver
```

The mover is rule 100852, level 4. People change teams, and nobody should be paged for that. The SoD violation is rule 100854, level 12. It is the same REST change seen twice, and only the second line says why it matters.

The correlator alerts once per violation episode. It remembers who it has already reported, so a standing violation does not produce 360 alerts an hour.

## Suspended, still entitled

Then `g8-sod` leaves. The vulnerable leaver process does what a lot of real ones do: it suspends the account and stops. The login is dead and the ticket gets closed.

The group memberships are all still there.

```
corr-host syncope: event=leaver user=g8-sod kind=suspend
corr-host syncope: event=orphan user=g8-sod retained=groups:3,resources:0
```

A suspended account cannot log in, so why care? Because suspension is one flag. Someone re-enables the account for a returning contractor, or a downstream system that only syncs group membership never hears about the suspension, and the access is live again in full. An orphan is a standing entitlement with one flag between it and use.

## The rules and the chain

Seven rules, 100850 to 100856. A silent base, three lifecycle rules at levels 3, 4 and 5, the SoD violation at 12, the orphan at 10. The last one is the chain:

```xml
<rule id="100856" level="13" timeframe="300">
  <if_sid>100855</if_sid>
  <if_matched_sid>100853</if_matched_sid>
  <same_field>sy_user</same_field>
  <description>Deprovisioning FAILURE kill-chain: identity $(sy_user) was a leaver and still holds live access</description>
</rule>
```

A leaver, then an orphan for the same user within 300 seconds. That pattern means the offboarding ran and failed, not that some old account was found lying around.

One detail makes it work. Both events come from the same poll cycle, and the chain needs Wazuh to see the leaver first. So the correlator holds orphan findings back by a second and a half. It is crude, and it works.

Wazuh logs one terminal rule per event, so in the alert log the bad leaver appears as 100853 followed by 100856. The chain supersedes the plain orphan. An orphan found with no recent leaver, such as an old account discovered on first run, stays as 100855 at level 10.

## The control that stays silent

A detection that fires on everything is useless, so the benign path ran live as well. `g8-benign` joins with one clean group. Later it leaves properly: memberships revoked first, then suspended.

Only lifecycle events came out, levels 3 to 5. None of 100854, 100855 or 100856 fired. Eleven offline unit tests pin the same behaviour down without a lab: the SoD check, the orphan predicate, and the rule file's regexes and chain wiring.

On ATT&CK: there is no technique for an SoD violation or an orphaned entitlement. I mapped by analogy (T1136, T1098, T1531, T1078) and say so in the README.

## The fix

None of this repairs anything. The repair is in the process and the role model.

Revoke access before you disable the account, or do both in one atomic step. Suspend-then-forget is how the keys stay on the ring. Review role design so that no single identity can both initiate and approve, and write the toxic pairs down somewhere a machine can read them, because Syncope will not hold them for you.

Then leave the net in place. The next time a leaver keeps a live entitlement, or both halves of a toxic pair land on one person, it is a level 12 or 13 alert with a name on it, about ten seconds after it happens.
