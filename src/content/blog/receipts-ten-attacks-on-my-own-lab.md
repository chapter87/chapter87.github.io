---
title: 'Receipts: ten attacks on my own lab, with the output'
description: 'The last two posts told the story. This one shows the evidence. Ten exercises against my own identity provider, two of my own phones and my own SIEM, each with the terminal output that proves it, a control that shows the check can fail, and the alert that fired, or an honest note that none did.'
pubDate: 'Dec 7 2026 20:30'
heroImage: '../../assets/blog-placeholder-3.jpg'
---

A write-up without output is a claim. So this post is mostly output.

Everything here ran on my own home lab: my identity provider, two phones I own, my SIEM. The output is copied from the terminal. I changed one thing only: addresses, hardware addresses, account names, package names and rule numbers are replaced with `<placeholders>`. Nothing else is edited.

Two rules I held myself to. Every exercise has a **control**, a step that shows the same check failing when the attack is absent, because a test that cannot fail proves nothing. And every exercise ends with either the alert that fired or a plain statement that nothing saw it.

## Part one: after the attacker has admin on the identity provider

Stealing a session is the start. What a competent attacker does next is make the access permanent and make the next break-in easier. Four exercises, four detections.

### 1. Quiet privilege escalation

A low-privilege user tries to create an account through the admin API and is refused. Then one role mapping is added, and the same user, with a fresh token, does it.

```
before_grant_create=403 grant=204 after_grant_create=201 proof_user_existed=yes
```

The `403` is the control. The `201` is the escalation. The alert:

```
2026-12-07T19:07:54 level 13 | IdP: client admin-role mapping created -
  possible privilege escalation / backdoor | T1098 Persistence
```

I already had a rule for suspicious role grants. It did not fire here, and that was the finding: it watched one kind of role mapping and this grant was the other kind.

### 2. A rogue identity provider

Register an external sign-in provider the attacker controls, mark its email claims as trusted, and the lab's login page now accepts identities minted somewhere else.

```
create=201 readback=[<rogue-idp> True True] cleanup=204
```

`True True` is "enabled" and "trust email", read back from the server, not from my own request.

```
2026-12-07T19:08:06 level 13 | IdP: external identity provider registered -
  verify broker trust is intentional | T1556 Credential Access, Defense Evasion, Persistence
```

### 3. Turning the locks off

Switch off brute-force protection and drop the TLS requirement. Read the settings before, during and after.

```
hardened=[True external] downgrade_put=204 weakened=[False none] restore=204 final=[False external]
```

```
2026-12-07T19:08:28 level 12 | IdP: realm security configuration changed -
  review for control weakening | T1562.001 Defense Evasion
```

An honest limit: the log line for a settings change does not say *what* changed. This alert fires on every edit to the realm's settings, harmless ones included. In a lab that is fine. In production it would need the change detail, or it becomes noise.

### 4. The lock that works

With brute-force protection on, the correct password logs in. Four wrong guesses later, the same correct password is refused.

```
good_pw_before=200 good_pw_after_failures=400 brute_force_disabled=True restore=204
```

```
2026-12-07T19:08:28 level 10 | IdP: account locked by brute-force protection
  for <throwaway-user> from <lab-host> | T1110 Credential Access
```

This is the only one of the ten where the defence won. I wanted it in the list for that reason.

## Part two: a training app on a phone

The target is a deliberately vulnerable Android training app. Nobody's real app was touched.

### 5. Replacing the PIN check while the app runs

Instrument the running app, ask its own PIN verifier about a random wrong PIN, swap the verifier out, ask again.

```
M1 wrong_pin_accepted_before=false after=true
```

Same PIN, same app, same process. Only the code answering the question changed.

I had planned to bypass the app's root detection instead. On my rooted phone the app's root check already answered "not rooted" with no help from me, so there was nothing to bypass. I dropped it and say so here instead of dressing it up.

### 6. SQL injection through a component left open

The app exposes a data component to every other app on the device. An honest filter returns one row. A crafted filter returns the database's own table definitions.

```
honest_filter_rows=1 schema_rows_leaked=3 create_table_leaked=1
```

```
Row: 2 id=99, username=<table>, pin=CREATE TABLE <table> (id INTEGER PRIMARY KEY
  AUTOINCREMENT, username TEXT NOT NULL, pin TEXT NOT NULL)
```

### 7 and 8. Writing and deleting without logging in

Through the same open component, with no credentials, plant a row and read it back, then delete a row and confirm it is gone.

```
rows_before=3 planted_present_before=0 planted_present_after=1 rows_mid=4 rows_end=3
target_present_before=1 target_present_after=0 rows_before=4 rows_after=3
```

The deleted row was one I planted for the purpose. The app's own data was left as I found it.

### 9. Walking around the PIN screen

The PIN entry screen refuses to be opened from outside the app. The page it protects does not.

```
pin_screen_refused=1 protected_page_started=1 on_top=1 protected_text_visible=1
```

The developer locked the door and left the room behind it reachable from the corridor.

**Detection for 5 to 9: none.** These happen on the device. My SIEM has no view of them, and I am not going to pretend otherwise.

## Part three: the wire

### 10. One poisoned entry

From one phone, tell the other phone that the identity provider's address belongs to me. Forward the traffic so nothing breaks. Have the victim phone send a login with a random marker as the password, and look for the marker in my capture.

```
victim_arp: real=<idp-mac>.. during=<attacker-mac>.. attacker=<attacker-mac>..
  after=<idp-mac>..  victim_http=400 captured_marker_lines=2
```

Read it left to right. The victim's table held the real hardware address, then mine, then the real one again after I stopped. The victim's request still got an answer from the server (`400`, wrong password), so it noticed nothing. The marker appeared in my capture.

I poisoned one table entry on one phone for about thirty seconds and checked it was restored.

**Detection: none.** Two wireless clients talking past each other never cross a sensor in my network. That is a gap, it is now written down, and it is the next thing to fix.

## The score

| | Attack worked | Defence held | Alert fired |
|---|---|---|---|
| Identity provider (1 to 4) | 3 | 1 | 4 of 4 |
| Phone app (5 to 9) | 5 | 0 | 0 of 5 |
| Network (10) | 1 | 0 | 0 of 1 |

Four of ten were seen. All four are on the one system that sends its logs somewhere. The other six happened in places nothing is watching.

## The part where I broke my own SIEM

While adding the four detections I took the SIEM down for about thirty seconds. One rule used the wrong syntax for a field. The validator would have told me, but an earlier warning about a duplicate rule number came first, I read the warning, and I restarted on a broken ruleset.

It belongs in a post about evidence. The fix was to stop reading the validator's text and gate the restart on its exit code. A detection engineer who knocks over the detector is a good argument for the same discipline as everything above: do not trust the summary, check the thing that can fail.
