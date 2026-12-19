---
title: 'The delete is the alert'
description: 'I went back to exercise my identity detection arsenal and the most interesting rule was not the one that catches an attack. It is the one that catches the attacker erasing the evidence afterwards.'
pubDate: 'Dec 19 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---
A detection lab is only worth the last time you ran it. So I spent an evening firing the whole arsenal again — the Kerberos delegation chain, the Proxmox token that enumerates a cluster then reaches for the hypervisor, the Authelia spray, the Syncope separation-of-duties violation. All of it landed in Wazuh the way it should. Twelve ledgers, every gate green, real attacks and not synthetic log lines.

That part was reassurance, not news. The thing that held my attention was a rule I had half forgotten I wrote: the one that fires when someone deletes a log row.

## Covering your tracks is an event

Think about what a half-competent intruder does after the loud part. They read the auth log, find the line that records what they did, and remove it. In most shops that works, because the log is treated as a passive record. You write to it, you occasionally read it, and nobody is watching the act of a row leaving.

The MFA push-fatigue build does watch for that. The forwarder that ships privacyIDEA's authentication log to the SIEM keeps a small, boring piece of state: a cursor of which rows it has already read and sent. Not the contents — just the fact that row `id=N` existed and was shipped. The row is already safe on the SIEM by then. The cursor is only there to notice absence.

So I ran the attacker's clean-up for real. Fire a push, let the detector report it, then go into the database and `delete from authentication_log where ... returning id`. One row, gone from the source. And Wazuh fired rule 100771:

> privacyIDEA authentication log TAMPERED: a row about X was deleted after it was read

It names the exact row id that vanished. The deletion did not hide the attack. The deletion *was* the attack — a second, louder one, at a higher severity than the thing it was trying to bury.

## Three shapes of erasing

One deleted row is the polite version. I ran the other two as well.

Cut the feed entirely — take away the read path so the forwarder goes dark — and the silence itself trips rule 100770. A feed that stops reporting is not "quiet," it is a blind spot, and a blind spot that appears mid-incident is its own signal.

Bulk-wipe the newest rows, the panic move, and rule 100774 fires: row ids go backwards, the floor of the table jumps, and the detector shouts the ids that are no longer there while confirming it is still reading everything after them. Detection continues through the wipe. That was the line in the check output I liked most — `detection_continues=yes`.

Then one command put the detector back to a clean baseline, because a lab you cannot reset is a lab you only get to use once.

## Why the copy upstream is the whole point

None of this works if the log and the thing watching the log are the same object. The reason deleting a row is detectable is that the row left the host before it was deleted. The SIEM already had it. The attacker is editing their copy; the evidence lives on mine.

That is the unglamorous lesson under all of it. Ship first, store remote, and keep enough state to notice a gap. Every detection I trust in this arsenal survives the source being tampered with, because the source was never where I kept the truth.

## The handler that holds the shell

While I was in there I added a tool I had been meaning to wire in: Penelope, a reverse-shell handler. I kept the whole thing on loopback — a listener on `127.0.0.1`, a local process that connects back, Penelope catching it and upgrading it to a proper session. What I actually wanted was its MCP mode: the handler exposes a small local API, and I drove the caught shell with no terminal at all, listing the session and running commands over HTTP. `exec_in_session` came back with a live `id` and hostname from the far end.

I left it there deliberately. A loopback shell never crosses the wire, so Suricata on that box has nothing to see — which is exactly the honest caveat. The next run is the interesting one: pop the shell from a segment the IDS actually watches, on a host that runs an agent, and let the C2 beacon and every command I send through it show up as detections. The handler was easy. Making the handler loud is the real exercise.

## What the evening was for

I did not add a build. I ran the ones I have, hard, and checked that the parts I am proudest of still behave when someone fights back. The attack detections held. The tamper detections held. And the single rule I would keep if I could keep only one is still 100771 — because the moment an intruder tries to be quiet is the moment they are easiest to hear.
