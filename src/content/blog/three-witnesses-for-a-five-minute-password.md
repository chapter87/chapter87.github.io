---
title: 'Three witnesses for a five-minute password'
description: 'My access broker now hands out database logins that live for five minutes and belong to one session. Then I tried to get around it, and one of my own checks caught the detector lying: it called a credential revoked while the password still worked.'
pubDate: 'Dec 7 2026'
heroImage: '../../assets/blog-placeholder-5.jpg'
---

When I [put an access broker in front of the lab](/blog/no-network-to-land-on/), I finished by saying what I actually wanted from it: a credential that is created at the moment you connect and is gone when you leave. That now works. I ask the broker for a session on the lab database and it comes back with a username and password that did not exist a second earlier. The login can read one schema and can't write to it, and the database itself refuses it after five minutes. Two sessions get two different logins. Within five minutes of a session ending the account is dropped, and anything still connected with it is cut off.

The secrets engine behind it is OpenBao. The broker holds a token that can read exactly one path (and look after its own leases), and each read makes the engine run a `CREATE ROLE … VALID UNTIL` on the database. Nobody has the database password now, me included, because there isn't a standing one to have.

Here is what the check for it printed:

```
BROKER_OK read=ok wrong_password=rejected write=denied validity=304s unique_per_session=yes after_revoke=rejected
```

`wrong_password=rejected` is in there because my first version of that test passed with a password I had made up. Connecting to the database from inside its own container is trusted without one, so everything "logged in". The test now connects from a separate container over the network, and tries a wrong password on purpose.

## The question after the build

That was the afternoon. The evening went on a different question: if somebody went around this, how would I know?

There are a few ways around it and none of them is exotic. You can skip the broker and ask the engine for a credential yourself, with a stolen token. You can skip the engine and create your own login on the database, named exactly like the brokered ones so it hides in the crowd. Or you can take a real five-minute credential and quietly make it a permanent one.

Each of these leaves a trace, but in a different place each time. So the detector I ended up with watches three places and reports when they disagree.

The engine's audit log knows who asked for a credential and from which address. It has no idea what is actually in the database. The database's statement log knows which commands were run and by whom, but it is written by the thing being watched: a database superuser can type `SET log_statement = 'none'` and their session vanishes from it. The role catalogue, the table of accounts that exist right now, has no history and can't say who did anything. But no logging setting can hide an account from it.

So a login only counts as brokered if the audit log says the broker's token asked for it, from the broker's address. The name proves nothing. Anything else that can log in is somebody's standing account, and gets reported as one.

## Doing it for real

I don't trust an alert I haven't seen fire. Every rule has a check that does the bad thing, against my own throwaway database, and then waits for the alert.

I minted a credential with a token carrying the same display name as the broker's, from the wrong address. Caught. I created a login by hand in exactly the brokered naming format, random suffix and timestamp included. Caught within seconds, along with the account that made it:

```
event=role-unbrokered  path=v-token-boundary-app-ncIf4yG9glzt7weqBwt4-1796672038  from=vaultadmin@[local]
```

Then I did it again after silencing my own session's logging. The statement log showed nothing at all, and the catalogue sweep found the account anyway:

```
event=role-unbrokered  path=v-token-boundary-app-7zkqKaSUQCXSXFhRlISA-1796672229  from=sweep
```

Tampering follows the same pattern. Setting a credential's expiry to "never" with logging on is caught from the log. Giving one the right to create other accounts, with logging off, is caught from the catalogue. And if somebody switches statement logging off for the whole database, the next credential the engine issues has no matching entry in the database log, which raises its own alert: one witness has gone blind.

## Two bugs the checks found in my detector

The first was a race. The check that extends a credential's lifetime ran 153 milliseconds after the credential was issued, and the alert came from the wrong witness. The audit log is read by polling a file, so it trails the database log by up to a second. When the detector saw the tampering statement it didn't yet know the account was one of its own, and threw the statement away. I had 36 unit tests and they all passed, because every one of them fed the events in the polite order. Statements about an account that is still waiting for its audit record are now kept, and judged when the record turns up.

The second one is the reason for this post.

The detector reported a credential as revoked when it saw the engine's `DROP ROLE` in the database log. That seemed beyond argument. Then I wrote a check that gives a live credential one extra privilege, on a schema the engine's clean-up doesn't know about, with logging silenced. Nothing notices that. The grant isn't in the log, and it doesn't show in the role catalogue either. I ended the session, and this is what the database wrote:

```
LOG:  statement: DROP ROLE IF EXISTS "v-token-boundary-app-1NGruWV0h8JvrMCZ2Fzi-1796673078"
ERROR:  role "v-token-boundary-app-1NGruWV0h8JvrMCZ2Fzi-1796673078" cannot be dropped because some objects depend on it
DETAIL:  privileges for schema public
```

A statement is logged before it runs. The drop failed, and because the engine's clean-up runs as one transaction, the failure undid the revokes in front of it as well. The account kept every privilege it had. I tried the password after the "revocation", and it worked.

A detector that believes the log says "revoked" at exactly that moment. Mine would have.

So the rule changed. The statement log is believed for speed, and for telling me who did something. It is never allowed to close a case. A credential is reported as revoked only once a sweep confirms the account has gone, and if the log claimed a drop and the account is still there a few seconds later, that is what gets reported, at the same severity as a backdoor account:

```
19:51:18  event=dyncred-created   from=token-boundary
19:51:33  event=dyncred-tampered  remote=sweep  from=survived-revocation
19:51:43  event=dyncred-revoked   from=token-boundary
```

The last line only exists because the check then removes the obstacle and lets the engine finish its job. In the first version, a line saying "revoked" would have been sitting at 19:51:18.

I think this is the general lesson, and I'd been half-avoiding it: a log tells you what was attempted. If the question is whether access still exists, you have to go and look at whether access still exists.

## What I didn't fix

Same confession as the broker post and the certificate one, in a new place. The engine's unseal key and root token are in a file on disk, readable only by me, so the lab can restart without me typing anything. It's the right trade for a lab and the wrong one for anything else.

There are smaller ones. The sweep logs in as the database superuser, when a login with no privileges at all could read the same table. An extra privilege granted in a silenced session isn't seen when it happens, only when it makes the clean-up fail, and one inside the application schema never does. The alert for a blinded log fires on the next credential issued, not at the moment logging is switched off, which on a quiet database could be a while.

The bring-up script, the detector and its 53 tests, the rules, and the 24 gates I held it to are on my GitHub: [boundary-dynamic-creds](https://github.com/chapter87/boundary-dynamic-creds). Every check above is a single command in there, including the one that shows a revoked password still working.
