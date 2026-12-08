---
title: 'MFA push fatigue is not a rate problem'
description: 'I push-bombed my own lab users seven different ways. The usual detection, a rate rule, caught two of them. Then five reviewers took my replacement apart, and one found that anybody on the network could make my "wrong number tapped" alert fire for any user.'
pubDate: 'Dec 8 2026'
heroImage: '../../assets/blog-placeholder-2.jpg'
---

Push fatigue is the attack where somebody who already has your password keeps sending login prompts to your phone until you tap "approve" to make it stop. The standard detection is a rate rule: so many push challenges for one account inside so many minutes. I had one of those in my SIEM for Okta. It wants five pushes in two minutes.

So I asked the obvious question. What if the attacker sends four?

This post is about what I built instead, how I tested it, and what a review found wrong with it. The lab is privacyIDEA with push tokens, an Okta developer tenant, and Wazuh. The phone is a piece of Python: privacyIDEA has a mode where the phone polls for challenges instead of waiting for a push message, so a script holding the right key can play a phone, signatures included. That gave me a user who can do everything a real one does. Approve, decline, say "this was not me", ignore it, dismiss it, tap the wrong number.

## Counting people, not requests

A rate rule counts requests from somewhere. It resets when the sender changes address, it can't tell a declined prompt from an approved one, and it knows nothing about a second identity provider.

What I wrote instead is a small forwarder that reads both providers' logs and keeps a short history per person. It sends its conclusions to Wazuh as events. The interesting ones:

- **burst**: five unapproved pushes for one person in two minutes, whatever addresses they came from
- **drip**: pushes paced to stay under the burst rule
- **spray**: one address sending a single push each to several people
- **cross-provider**: unapproved pushes for the same person on privacyIDEA and Okta
- **reported**: the user answered "this was not me"
- **approved under pressure**: somebody finally tapped approve, after prompts that nobody approved

The last one is the alert I actually wanted. Everything before it is noise somebody might look at tomorrow. An approval after four ignored prompts is an account that is probably gone now.

## Doing it for real

Every rule has a check that does the thing to a throwaway user and then waits for the alert. Six pushes in eight seconds: caught, as it would be anywhere. The same six paced 31 seconds apart, which my old rate rule never saw:

```
WZ_DRIP_OK rate_rule_100763=silent drip_rule=100764 detail=n=6;span=155s;win=1800s;idps=pi;sources=1
```

The same pressure from three source addresses: still one person, still caught. One address pushing once to each of three people, where no single person saw more than one prompt: caught as a spray.

And the one that matters. Four pushes ignored, the fifth approved, and the login completing from the address that had been pressing. This is the SIEM's own record of it, with lab addresses renumbered:

```
12:27:22  100760  lvl 3   push-sent                 10.0.0.201
12:27:22  100760  lvl 3   push-sent                 10.0.0.201
12:27:22  100760  lvl 3   push-sent                 10.0.0.201
12:27:23  100760  lvl 3   push-sent                 10.0.0.201
12:27:23  100763  lvl 10  push-burst                n=5;win=120s;idps=pi;sources=1
12:27:23  100760  lvl 3   push-sent                 10.0.0.201
12:27:23  100767  lvl 12  approved-under-pressure   pressure;unanswered=4;declined=0;reported=0;cancelled=0
12:27:25  100769  lvl 13  login-after-pressure      pressure;idp=pi
```

For Okta I sent real pushes to my own lab phone through the admin API and left them unanswered. The old Okta rule fired again, the per-person burst fired, and with three privacyIDEA pushes for the same person on top, so did the cross-provider rule. The forwarder reads Okta's log with a credential that holds one scope and nothing else. The admin token that sends the test pushes never leaves my workstation.

## Number matching, measured

Number matching is the usual fix for fatigue: the login screen shows a number and the phone has to tap the same one. I switched it on with three options and measured it over 75 real logins.

```
NM_MEASURED options=3 one_tap=6/30 within_bounds=yes retry=15/15 plain_push=15/15 retries_that_needed_more_than_one_tap=13
```

One blind tap got in 6 times out of 30, which is about what one in three should give. Without number matching one tap got in 15 times out of 15. So far it does its job.

The middle figure is the uncomfortable one. A refused tap does not use up the challenge. The phone can answer again. A user who taps through all three numbers gets in every time, and in 13 of those 15 runs the first tap was wrong.

I want to be careful about what that is. It is not a bypass. Only the phone that holds the enrolled key can answer at all, and the server is behaving as designed. What it means is that number matching stops the reflex tap and does not stop a person who has decided to make the prompt go away. So the forwarder treats an approval that needed refused answers first as an approval under pressure.

## Five readers

When it all passed I gave it to five reviewers, each with one job: get past it, find checks that can't fail, abuse what it has access to, break it at three in the morning, and check my claims about the protocol. They were AI agents with separate instructions and no view of each other. Between them they found things I am glad did not go out under my name.

**The patient attacker.** Three pushes a minute apart, then an approval. Under every threshold I had, and the approval was judged against a window of a few minutes, so by the time the fourth prompt was approved the first had been forgotten. Nothing fired. The window is now a day.

**Dismissing washed the trail.** I had decided that a prompt the user dismisses is their own business. So a tired person swiping three prompts away and approving the fourth looked like a clean login. Dismissed prompts still don't count as an attack by themselves, but they count when an approval is judged.

**My "wrong number" alert could be fired by anybody.** This was the best find. The endpoint the phone answers on has no login in front of it, by design: the signature is the authentication. A request there with a valid token serial and garbage for a signature is refused, and privacyIDEA logs the refusal against the token's owner. It is the same log row a wrong number tap produces. And the serial is handed to the login client in every reply. So anyone who could reach the server could make my alert say that a particular user had tapped a wrong number.

I confirmed it from an address that had never talked to the server before. The check now does exactly that, and proves the two things that matter: a stranger can cause a "failed answer" row, and a stranger cannot forge a "not me" report or an approval, because those need the key.

```
FORGED_ANSWER_OK unsigned_request=logged_like_a_wrong_tap forged_report=no forged_approval=no alert=100762 names_sender=yes signed_report_still_works=yes
```

The event is no longer called "wrong answer". It is called "answer failed", it is level 5, and its description says it is a hint.

**The read-only role wasn't a boundary.** The forwarder read the database through a role that could only see the log. But it reached the database through the container runtime's socket, and through that socket you can be any database user you like. The role was a label. The forwarder now runs in its own container with a network login and a password, no runtime, and none of the workstation's other secrets. A check dumps everything readable inside that container and searches it for six of them.

**A feed that hung was never reported.** My "feed is down" logic started its clock at the first error. A reader that answered once and then went quiet never produced an error, so the clock never started. It now measures from the last good answer. And because the events go to the SIEM over UDP, where the sender can't know it is being heard, there is a numbered heartbeat once a minute.

**Checks that passed for the wrong reason.** The search for an Okta token on the SIEM host had no positive control. When I added a planted canary, the search failed to find it: one stage of the pipeline was silently dropping binary input. It had been reporting "absent" without really looking.

## The receipts

This is one stored alert, as the SIEM keeps it, addresses renumbered:

```json
{
 "rule": {
  "id": "100767",
  "level": 12,
  "description": "MFA push APPROVED UNDER PRESSURE by pf-give-4aa243: the approved push was requested from 10.0.0.201 (pressure;unanswered=4;declined=0;reported=0;cancelled=0;failed=0;idp=pi)",
  "mitre": { "id": ["T1621", "T1078"] },
  "groups": ["pushwatch", "mfa", "iam_lab", "push_pressure", "account_compromise"]
 },
 "data": {
  "srcip": "10.0.0.201",
  "nhi_event": "approved-under-pressure",
  "nhi_path": "pf-give-4aa243",
  "nhi_from": "pressure;unanswered=4;declined=0;reported=0;cancelled=0;failed=0;idp=pi"
 },
 "decoder": { "name": "nhilab" }
}
```

The decision logic has 113 offline tests. I don't trust a test suite I haven't tried to fool either, so a second script plants 74 bugs in the forwarder one at a time and checks that some test fails for each:

```
TESTS_OK ran=113 planted_bugs_caught=74/74
```

The build is held to 33 gates. Each is a command that has to exit clean and print a line only a passing run prints, and the checker signs what it ran so I can't tick a box by hand. Its last lines, just before publishing:

```
PUSHWATCH-GATES.md: 33 gates
UNMET: 1 (met: 32)
```

The unmet one checks that this post is live, which it wasn't yet.

The code, the rules and the ledger are in [mfa-push-fatigue-lab](https://github.com/chapter87/mfa-push-fatigue-lab).

## What I didn't fix

Every threshold has an edge. An attacker who sends two prompts a day, forever, is under mine. I don't think a counter can fix that. The honest control is on the other side: a phone-bound passkey has no prompt to get tired of.

The spray rule can't tell an attacker from an office NAT. Shared addresses have to be listed by hand.

Okta's log doesn't say which number was shown or tapped, so the number-matching events are privacyIDEA only. And I could not get my lab phone to produce Okta's "user reported suspicious activity" event on demand, so that mapping is untested.

A row deleted from the log within a second of being written, before the forwarder has read it, goes unnoticed. The forwarder notices rows that vanish after it saw them, and it notices when the newest rows are removed, but it can't miss what it never had.

The feed to the SIEM is clear-text UDP. On a lab segment I can live with that.

All of this ran against my own lab and my own developer tenant, with users created for it and removed afterwards.
