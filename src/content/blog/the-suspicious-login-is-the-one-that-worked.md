---
title: 'The suspicious login is the one that worked'
description: 'A password spray throws off hundreds of failed logins, and that is exactly what everyone alerts on. But the failures are the noise. The event that matters is the single success buried in the middle of them, and catching it is a correlation problem, not a counting one.'
pubDate: 'Dec 09 2026'
heroImage: '../../assets/blog-placeholder-4.jpg'
---

If you watch an authentication log during a password spray, the thing that grabs you is volume. Hundreds of failures, one user after another, all from the same place. It is loud and it is obvious, and most detections stop there: count the failures, cross a threshold, raise an alert. Fine. But the failures are not the breach. The breach is the one login in the middle that came back with a 200, and that one does not look loud at all. It looks exactly like a person signing in.

I wanted to build the detection that tells those two apart, so I put Authelia in front of my lab directory and attacked it.

## One factor is one password

Authelia is a single sign-on and 2FA gateway. You point it at an LDAP directory, you write access rules per domain, and it decides who gets to reach what. The rule I care about here is the weak one: `one_factor`. When an app sits behind a one-factor policy, a valid directory password is the whole test. No second factor, no push to approve. If you know the password, you are in.

That changes what a successful login during a spray means. It is not a near miss or a user fumbling their way in. It is access. So the detection cannot treat success as the all-clear. Success is the part you most need to notice, as long as it arrives in the wrong company.

## The attack

The spray itself is dull on purpose. Take one plausible password, try it against a list of directory users, all from one source. Most of them fail. Authelia has a regulation engine, so if you lean on a single account it locks that account out for a while, which is good hygiene and also a lovely thing to detect. Somewhere in the list is a user whose password you actually guessed, and that attempt succeeds while everything around it is failing.

I drove this from a small script that tags each request with a source address, so I could keep the whole burst attributable to one attacker and then land a genuine login from that same source. That last step is the credential-stuffing success, the event the whole exercise exists to catch.

## Read the database, not the log

Here is the first thing that bit me. Authelia's text log records the failures at error level, clear as day. It does not record a *successful* first-factor login at info. So if you tail the log looking for who got in, you will not find them. The successes are invisible exactly where you need them.

What Authelia does keep is a SQLite table its regulation engine relies on, and that table is honest: a row per attempt, with whether it succeeded, whether it was banned, the username, and the client address. That is the source of truth for "who got in," not the log file. So the forwarder reads the table, not the text, polling by row id and shipping each new attempt to the SIEM as syslog. Only the username, the address, and the verdict leave the box. No passwords, no cookies, no tokens, because none of that belongs in a detection pipeline.

## The rule that matters

With the events flowing, the detection is a small ladder. A failed login is a level-3 note. Five failures from one source inside two minutes is a spray, level 10, keyed on the source address so one noisy client does not merge with another. A regulation ban is its own level-10 event, because Authelia telling you it locked someone out is a signal worth keeping on its own.

Then the one I built the rest for. A successful login, on its own, is level 3, because most successful logins are just people. The same successful login from a source that was failing repeatedly moments ago is level 12, because that is credential stuffing landing. The correlation on the source address is the entire trick. It is what separates a user who fat-fingered their password twice and then got it right from an attacker who sprayed five accounts and hit one.

I checked the boring direction too, which is the part people skip. A clean login from an address with no recent failures has to stay at level 3 and raise nothing. If your "stuffing success" rule fires on every normal login, you have built an alarm that goes off when someone opens the door with their own key. So the negative control is a real gate, not an afterthought: benign login, no correlation, no alert, every time.

## The gotcha

The first time I ran the full spray, the correlation rule stayed silent even though the individual failures were clearly arriving. The cause was mundane and worth writing down. The forwarder was shipping the whole burst of rows in one go, a dozen UDP datagrams back to back to a remote collector, and most of them were being dropped before they ever reached the rule engine. A single event always made it; a burst did not. The frequency rule never saw its five. Pacing the sends a tenth of a second apart fixed it completely. UDP will quietly eat your evidence if you let it, and a detection you never load-tested is a detection you do not have.

The whole thing, deploy script, attack harness, forwarder, decoder and rules, is on my GitHub. The lesson I am keeping is smaller than the code: when you watch authentication, do not only count the noise. Watch for the quiet success standing in the middle of it.
