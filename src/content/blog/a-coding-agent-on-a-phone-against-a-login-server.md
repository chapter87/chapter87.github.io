---
title: 'I put a coding agent on an old phone and aimed it at a login server'
description: 'An old OnePlus running Kali, a coding agent in the terminal, and a throwaway Keycloak I built to be knocked over. Twenty identity attacks later, the two that actually worked had nothing to do with clever protocol tricks.'
pubDate: 'Dec 19 2026'
heroImage: '../../assets/blog-placeholder-3.jpg'
---

The phone is a OnePlus 6 that was gathering dust in a drawer. It runs Kali NetHunter in a chroot, and I spent an evening getting a coding agent installed and logged in inside that chroot. So now I have a full agent, in a terminal, on a six-year-old handset. I pointed it at a login server I had built for exactly this and told it to go.

The login server is my own Keycloak. Latest release, isolated, and stood up to be broken — not production, not anyone's real identity provider. I keep a second phone next to it as the "victim": a normal Samsung with the normal authenticator apps people actually have on their phones. That detail matters more than any of the attacks did, which I'll get to.

## Twenty attacks, in batteries

I worked through them in rounds. The first was token games: token exchange, refresh-token replay, offline tokens that outlive a password change. Then privilege escalation — a service account with one narrow permission that I could walk up into full realm admin, a low-privilege operator who could add themselves to an admin group. Then the boring-but-deadly category, misconfiguration: a client set to full scope leaking roles it had no business seeing, the old implicit flow dropping a token straight into a URL. Last came a protocol round aimed at the modern defences: DPoP, PAR, token-exchange chains, admin impersonation.

Every one of them was wired into a SIEM. This is the part I care about, honestly, more than the attacks. An exploit that fires and leaves no trace you'd ever notice is only half the story. So for each attack I checked: did a rule trip, and if not, why not. Some tripped loudly. A couple showed me gaps I then had to go and write detections for.

Here's the detection side, not the attack side — a password-spray burst, and the rule firing once for every failed attempt in it:

```
$ ./spray-detect.sh
SPRAY_DETECTED  delta=8  rule=100401     # 8 failed logins, 8 alerts
```

The whole run came out as a scorecard I kept honest against a ledger: every attack had to actually print its success string before I was allowed to tick it off.

```
36 checks met · 5 abandoned (the ones I won't publish) · 8 detections live
```

## The half that didn't work

Here is the thing people leave out of these writeups. A lot of the clever stuff failed.

On the patched build, DPoP did its job — it binds a token to a specific key, and when I tried to downgrade the request to a plain bearer token, or replay a stolen one from the wrong key, it refused. PAR held. Cross-client token introspection refused to hand one client another client's token details. I wrote all of those up as "did not work", because a red-team post that only lists wins is just marketing with a skull on it.

There were also two genuinely serious ones — published Keycloak CVEs this year, one rated 9.6 and one 8.1 — where I reached the vulnerable surface and confirmed the condition, and then stopped. I'm not shipping a working exploit for a 9.6 on my blog. Knowing it's real and reachable was the finding. The proof-of-concept stays in the drawer.

## The two that did work

Neither of them broke any cryptography. Both went through the person holding the second phone.

The first was device-code phishing. I started a login on the attacker side, the kind where you're shown a short code and told to go approve it. The "victim" typed the code and tapped approve on their actual phone — same as they would for a smart TV or a games console.

![The sign-in page on the victim's phone. The address bar is redacted because it points at the lab box.](../../assets/phone-agent/device-code-login.png)

They approve, the confirmation screen says the device is in, and on my side the tokens drop in. A real session, approved by a real human, on a real handset.

![Left to right on the victim phone: the consent screen, then "Device Login Successful".](../../assets/phone-agent/device-code-consent.png)

![And "Device Login Successful" — at which point the attacker side already has a valid access and refresh token.](../../assets/phone-agent/device-code-granted.png)

What the agent saw on its side, once the victim tapped yes:

```
$ python3 live_devicecode.py
[*] polling token endpoint  ... authorization_pending
[*] polling token endpoint  ... authorization_pending
[+] LIVE_DEVICECODE_OK   access_token + refresh_token received
```

The second was MFA push-fatigue, and it's the one that bothers me. The victim's account uses push — the "tap yes to sign in" prompt. So I did what an attacker does once they've got the password: trigger the push. Again. And again. The phone stacked them up.

![Five Okta Verify prompts queued on the victim phone — the little "5" is the fatigue. The location text is redacted.](../../assets/phone-agent/okta-push-fatigue.png)

Five prompts. The bet, which keeps paying off in the real world, is that a tired or distracted person eventually taps yes to make the buzzing stop. They did. The server flipped from waiting to success:

```
push 1 -> WAITING
push 2 -> WAITING
push 3 -> WAITING
push 4 -> WAITING
push 5 -> WAITING
# victim taps "Yes, it's me" on the phone
factorResult: SUCCESS
```

Multi-factor didn't fail — it worked perfectly, asked the question it's designed to ask, and the human gave the wrong answer.

## What I took from it

The protocol-level defences on a current, patched build are genuinely good. DPoP and PAR and proper scoping held up against me, and I didn't expect them to hold as well as they did. If your identity platform is current and configured tightly, the front door is hard.

And then a six-year-old phone in a drawer, running an agent I set up in an evening, walked straight past all of it by asking a human to press a button. That gap isn't going to close with a patch. The barrier to doing this kind of work has basically gone — the tooling fits in a pocket now — and the weakest link is still exactly where it always was.
