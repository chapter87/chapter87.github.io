---
title: 'I tuned a detector. The attacker tuned around it.'
description: 'A second purple-team session in the home lab. Every detection I had written encoded an assumption about how an attacker would move. So I spent an afternoon moving the other way — slower, quieter, from one address instead of two — and watched my own alarms stay silent. Here is what the quiet taught me, and the stateful detector that finally broke it.'
pubDate: 'Dec 7 2026 19:30'
heroImage: '../../assets/blog-placeholder-1.jpg'
---

A detection rule is a sentence about the future. It says: *when the attack comes, it will look like this.* Write enough of them and you stop reading them as predictions. They become furniture. Green dashboard, boxes ticked, move on.

I spent an afternoon trying to walk past my own furniture, on my own lab, against identity and endpoint detections I had written myself and was quietly proud of. Three of them had a hole in exactly the shape of their own assumption. None of the holes were bugs. The rules did precisely what they said. The problem was what they said.

This is the write-up. No customer anything — a home lab, my own accounts, my own phones, my own SIEM. Identifiers, addresses and rule numbers are stripped; the shapes are the point, not the coordinates.

## The alarm that only trips when the burglar hurries

Start with credential spraying, because it is the cleanest example of the trap.

The textbook detection is a frequency rule. Something like: *six failed logins across distinct usernames from one source inside two minutes.* It is a good rule. It catches the tool that fires a password list as fast as the endpoint will answer, which is most of them, because most of them are in a hurry.

Here is the rule, in the shape every SIEM writes it:

```
# burst spray: many users, one source, short window
if event == LOGIN_ERROR
  group by: source_ip
  condition: distinct(username) >= 6 within 120s
  -> alert
```

Read it as the attacker, not the author. The rule is not detecting a spray. It is detecting *six attempts in two minutes*. Those are different claims, and the gap between them is a parameter I handed the attacker for free.

So I sprayed slowly. One attempt every forty seconds, a different user each time, from a single host. Ten real failed logins, ten events the SIEM happily recorded and decoded. The burst rule never moved, because at forty-second spacing there are never six inside any two-minute window. The attack was not hidden. It was *logged in full* and still silent, because the thing that was logged never matched the thing the rule was watching for.

My first instinct was the obvious one: add a second frequency rule with a wider window. Eight failures in fifteen minutes. I wrote it, fired the slow spray again, and it also stayed silent — and chasing *why* is where the afternoon actually earned its keep.

To stay under "six in two minutes" you have to spread attempts out. To trip "eight in fifteen minutes" they have to sit close enough together that the correlator still holds the early ones when the late ones arrive. Those two constraints fight each other. A frequency rule only remembers events for so long, and a spray paced to dodge the first rule is paced, by construction, to fall out of the second rule's memory before it fills. **A second frequency rule shares the first one's blind spot.** It is the same sentence about the future with a bigger number, and the attacker already knows how to make the number irrelevant: go slower.

The fix is not a bigger window. It is a different kind of memory — one that counts *state* instead of *events in a sliding buffer*:

```
# stateful low-and-slow detector (runs on a timer, not per-event)
every 2 minutes:
    window   = failed logins in the last 15 minutes
    per source_ip:
        n = count(distinct usernames in window)
        if n >= 8:
            raise("low-and-slow spray", source_ip, n)
```

Nothing clever. It just refuses to forget on the attacker's schedule. It reads the whole window every couple of minutes and asks a question the sliding buffer could not hold long enough to ask: *how many different people has this one address failed to log in as lately?* Paced spraying makes that number climb regardless of spacing, because slowing down was always a trade against time, and this detector is the one control that was not spending time the way the attacker assumed it would. It fired on the first run, on the same slow spray that the two frequency rules sat through.

## The replay that comes back through the same door

The second hole was in a rule I was *more* proud of, which is usually how this goes.

When a session cookie gets stolen — proxied login, adversary in the middle, the whole modern phishing-kit routine — the stolen cookie is replayed from somewhere else to ride the already-authenticated session. So the detection writes itself: *the same user logging in successfully from two different source addresses inside a short window.* Two addresses, one user, seconds apart, no second factor in between. That rule is correct. I have watched it fire on a real cookie replay and name the user.

Then I replayed a stolen cookie from the *same* address the proxy had used. One user, one address, two logins. The two-address rule has nothing to compare, because there is only one address. The careful version of the attack — replay from the box that already did the phishing, instead of wandering off to a new one — walks straight through a rule written for the careless version.

The complement is almost embarrassingly small:

```
# the two-address rule everyone writes:
#   same user, DIFFERENT source addresses, >=2 logins / short window -> alert
#
# the blind spot it leaves, as its own rule:
if event == LOGIN_SUCCESS
  group by: username
  condition: SAME source_ip, >=2 successful logins within 120s
  -> alert ("possible single-source session replay / lateral SSO")
```

One rule assumes the attacker moves to a new address. Its complement assumes they stay put. You need both, because "did the attacker change addresses?" was never a security question — it was a convenience question, and I had accidentally made the answer decide whether the alarm worked. The same pair of logins, by the way, is what single sign-on lateral movement looks like: one stolen session, several applications, one host, all in a few seconds. The two-address rule misses that too, for the same reason, and the complement catches it for free.

## The app that assumed its own back door was private

The endpoint half of the afternoon rhymed with the identity half, which is why it belongs in the same post.

A deliberately-vulnerable training app on a phone stores a little table of users and PINs. It reaches that table through a component that is supposed to be an internal plumbing detail — the kind of thing a developer never pictures anyone calling from outside the app. On a stock device you can call it from the outside in one line, no login, and it hands back the table. The assumption was not written in a rule this time; it was written in a manifest, the flag that quietly says *anyone on the device may knock here.* Same species of mistake: a boundary that exists in the developer's mental model and nowhere in the actual system. The same app keeps a "secret" promo string compiled straight into the code, which a decompiler reads back in seconds, and writes its credentials to local storage in plain text that a debuggable build hands to anyone with a cable. Three different features, one belief underneath all of them — *no one will come at this from that direction.*

That is the whole afternoon in one sentence, identity and endpoint alike. Every control I tripped over was guarding a direction, and the attack simply arrived from a different one.

## What I actually changed

I did not delete the frequency rules or the two-address rule. They are good at catching the common, hurried, sloppy version of each attack, and most real attacks are common, hurried and sloppy. I added their complements — the stateful counter that does not forget on cue, the single-source rule that assumes the attacker stayed home — and I wrote the assumption down next to each one, in the rule comment, where the next tired version of me will read it:

> This fires when the attacker is in a hurry / uses a second address / comes through the front. It does **not** fire when they are patient / stay on one address / come through the side. That case is rule _____.

The lesson is not "write more rules." It is that a detection is only ever as good as the assumption buried inside it, and the assumption is invisible until someone attacks the gap it leaves — so it had better be me, on a Tuesday, on my own lab, and not someone else, later, on something that matters. Go read your favourite detection and finish this sentence out loud: *this does not fire when the attacker ______.* If you can't fill the blank, that's not confidence. That's the furniture.
