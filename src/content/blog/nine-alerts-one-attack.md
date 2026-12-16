---
title: 'Nine alerts, one attack'
description: 'The last build of my identity detection arsenal does not add a tenth attack. It adds the layer that reads the SIEM''s own alert stream and turns nine scattered detections into one kill-chain alert when an adversary walks from an SSO login to a secret. Rules 100896-100897.'
pubDate: 'Dec 16 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---
I spent this stretch building an identity detection arsenal: ten builds, each one attack and one Wazuh rule set. A cert template that hands out Domain Admin. An API token that quietly owns a hypervisor. A workload that reads a secret it was never authorized to see. Every build ends the same way — the attack fires, the detection catches it, the gate goes green.

By build nine I had a problem that was not a bug in any single detection. I had nine good alerts.

## Nine good alerts is not one good answer

Picture the console during a real intrusion. A credential-stuffing attempt finally lands a login. A few minutes later an over-privileged token reads every guest config on the hypervisor. Then a secret is read at the vault. Three of my builds fire, correctly, independently. On the board they are three rows among hundreds, two of them middling severity, none of them saying the thing that matters: *these are the same attack.*

A config read on its own is forgettable. The same config read ten minutes after a successful stuffing login and just before a secret leaves the vault is an incident. The signal was never in any one alert. It was in their shape — an adversary crossing planes in an order that makes sense, inside a window short enough to be one hand on the keyboard.

So the tenth build is not a tenth attack. It is the layer that watches for the shape.

## Reading the SIEM's own output

The correlator does something slightly recursive: it reads Wazuh's own `alerts.json`. It holds a map from the arsenal's headline rule ids to a stage name — SSO stuffing, Kerberos delegation abuse, ESC1 to Domain Admin, hypervisor recon, token sprawl, guest control, a Separation-of-Duties violation, a brokered secret, a raw vault read. Nine stages across the earlier builds.

It keeps a sliding window of which *distinct* stages it has seen. When the count crosses a threshold it ships a single `killchain`-tagged line back into Wazuh, which fires one of two new rules: level 14 when three or more distinct stages correlate, level 15 when five or more line up into a broad cross-plane chain from SSO to secret. Those two rules sit at the very top of the severity board, above every individual detection that feeds them.

It escalates instead of nagging. A stage it has already counted does not re-fire the alert. The high-water mark follows the window down, so once an old chain ages out a fresh one can arm again. The behaviour I wanted was: go loud once when a chain forms, go louder if it grows, then forget and stay ready.

I proved it the way I prove everything in this arsenal — by driving the real attacks, not synthetic log lines. The build-7 token attacker and the build-9 vault reader run for real; their genuine alerts land in `alerts.json`; the correlator stitches them; the kill-chain rule fires. The negative control matters as much: one isolated stage, driven alone, must leave the kill-chain rule silent, or the whole thing is just an expensive way to alert on everything.

## What it deliberately does not do

The correlation key is time, not identity. The stages arrive from different planes with different source addresses — a Kerberos ticket here, an HTTP token call there, a vault read somewhere else — and tying them to one actor would need cross-plane entity resolution I did not build. The window is the honest stand-in. Things that happen close together, across planes an attacker would actually traverse in order, earn one loud alert. A production SOC would layer real identity correlation on top of this. The value I was after is narrower and, I think, real: turn nine scattered signals into one story a human can act on.

It is also strictly additive. It reads existing alerts and emits a new event type. It changes no existing rule and no existing decoder, so every detection underneath it keeps working exactly as it did. That constraint ran through the whole arsenal — each build had to layer onto the last without breaking it — and the capstone had to honour it most of all.

## The arsenal, closed

Ten builds. Workload PKI, dynamic credentials, MFA push-fatigue, an MCP token gate, GitLab account takeover with CI OIDC theft, SSO spray detection, Kerberos delegation abuse, AD CS ESC1, Proxmox token abuse, Syncope governance, a ReBAC gate in front of a vault — and now a layer that reads all of their alarms and recognises when they are telling one story.

The attacks were the fun part. The thing I actually wanted to be able to say is this: when an identity attack crosses my lab end to end, one alert fires, at the top of the board, and it is right.

Rules 100896 and 100897. The correlator, the stage catalog and the tests are in [iam-kill-chain-range](https://github.com/chapter87/iam-kill-chain-range).
