---
title: 'A power cut killed my SIEM mid-upgrade. The real faults were already there.'
description: 'The power went out while my identity lab was halfway through a SIEM upgrade. Getting it back took twenty minutes. Checking it properly afterwards turned up three faults that had been hiding behind green lights for weeks, a governance system I had forgotten I owned, and the one script I should have written months ago.'
pubDate: 'Dec 1 2026 20:00'
heroImage: '../../assets/blog-placeholder-2.jpg'
---

At 15:35 the power went out. My workstation and the main hypervisor node dropped together.
The SIEM was in the middle of a version upgrade, unpacking its dashboard package, when the
disk stopped spinning.

This post is about what came back, what did not, and what I found once I stopped trusting
the word "active".

## The easy part: twenty minutes

The manager and the indexer had finished upgrading before the cut. The dashboard had not.
When the node came back, the SIEM container was stopped behind a stale lock from a disk
trim that died with the power, and the package manager described the dashboard as
"half-installed, reinstall required".

The fix was boring, which is how recovery should be. Clear the lock, start the container,
let the package manager finish configuring what it could, reinstall the one broken package,
and wait. The search cluster came up red with every shard unassigned, then went green on its
own once the queue of recoveries drained. Config and certificates survived because the
upgrade had been told to keep existing files.

Every service said `active`. Every agent reconnected. Every console let me log in. If I had
stopped there I would have written "recovered" in my notes and gone to make dinner.

## The part that mattered: a second pass

I keep a written list of checks for this lab. Each one is a command with an expected answer,
and a check only counts when the command is run again, not when I remember it passing. After
the recovery I added a few new ones that asked a harder question than "is it running". They
asked whether the SIEM was doing its job.

Three of them failed, and none of the three had anything to do with the power cut.

**The log feed that never moved forward.** I pull the audit log from my cloud identity
provider into the SIEM with a small poller. It keeps a cursor so each run only fetches what
is new. The cursor had not moved in three weeks. Every two minutes the poller fetched the
same 559 events and appended them again. The file had grown to 1.3 GB, and the SIEM had
written about 4 GB of duplicate alerts.

The cause was one line. The API returns two `Link` headers, one for the current page and one
for the next. My code asked for "the Link header" and the library handed back the first one
only. No next link, no cursor update, no error. The original end-to-end test passed because a
new event did appear in the SIEM. So did every old one, every time.

**The alerts that were raised and then thrown away.** With the feed fixed I sent one failed
login for a made-up user and waited for it in the dashboard. The manager raised the alert.
The dashboard never showed it. The indexer had rejected the document.

The reason is a small mismatch between two tools. The manager turns a JSON `null` into the
string `"null"`. The index had already learned that the same field is an object in other
events. A string where an object is expected gets refused. Which events carry nulls in those
fields? Failed logins for unknown users, among others. So the events I most want to see were
the ones being dropped, quietly, into a log file I had no reason to read.

**The error nobody was reading.** The manager's own log had 2.2 million copies of the same
line, 256 of them every 8 seconds. An agent was sending statistics events with more fields
than the decoder accepts. One setting fixed it. It had been shouting for a week.

None of this showed up as a red light. All of it meant the SIEM was less useful than it
looked.

## Stopped is not the same as missing

Later I asked my AI coding agent, which drives the terminal for a lot of this work, what the
lab should add next. It recommended an identity governance platform as the biggest gap.

I already had one. I built it in September, used it for a full joiner, mover and leaver
exercise, and then turned it off. The agent had read an old wishlist in its notes and
repeated it. It had not looked at the stopped containers. Neither had my start-up routine,
which only ever touched what was running last time.

That is a small failure with a general shape. An inventory built from "what is up right now"
forgets everything that is switched off. The rule I wrote down afterwards: before recommending
anything, list what exists on every host, stopped things included, and say for each item
whether it is running, stopped, tried and failed, or absent.

Bringing the governance system back was its own short lesson. It would not start because its
ports had since been taken by other software. Its directory would not start because four
files in the volume carried a security label from a container that no longer existed. And
one check in its test suite failed because the reconciliation job I had created in September
was gone. The platform's own cleanup task deletes finished one-off jobs. A recurring job is
never finished, so I recreated it as one.

## Filling the real gaps

With the inventory done properly, four things were absent or half there. I added them the
same evening.

- **An attack-path graph for Active Directory.** The collector had been installed for
  months with nothing to send data to. With the server running and the domain loaded, the
  first query was worth the effort: besides the domain controllers, the accounts that can
  replicate every password hash in the domain include the two service accounts that sync
  the directory to the cloud. Nobody thinks of a sync account as a domain admin. The graph
  does.
- **A policy engine next to my relationship-based one.** I wrote the same four permission
  questions in both. The relationship engine walks stored facts as a graph. The policy
  engine evaluates rules, and it refused my first attempt because its language does not
  allow recursion. "Owner implies editor implies viewer" had to become three named rules.
  Same answers, two very different ways of getting there.
- **A dedicated multi-factor server.** The check enrols a one-time-password token, then
  proves a correct code is accepted and a wrong one is refused. A test that only tries the
  right code proves very little.
- **A Linux identity server.** I tried this in June on a small virtual machine and the
  install timed out. On a bigger machine, in a rootless container, it finished in six
  minutes.

I also upgraded the governance platform and the authorization engine to current releases,
with a database dump taken first each time.

## One command

The last piece is the one I should have built first. The lab is now about thirty components
across several machines and a cloud tenant. Starting it used to be a sequence I half
remembered. Helper processes died whenever my terminal session ended.

Now there is one script. It wakes the hypervisors, starts the guests, repairs the search
cluster if it comes up red, starts every stack on the workstation, runs the helpers as proper
user services, opens a browser, and signs into every console. A second mode prints a status
table. A third re-runs every check.

I tested it the only way that counts. I stopped everything on the workstation, confirmed the
status table showed ten components down, and ran the script. Sixty-one seconds later all
thirty-three rows were up again. I have not yet tested it from a real cold boot of every
machine, so that claim stays unmade until I do.

## What I took from it

- **"Active" is a statement about a process.** It says nothing about whether data is
  arriving, being parsed, or reaching the place you look.
- **Test the failure you care about.** One fake failed login found a fault that weeks of
  successful logins never would.
- **A cursor that never moves produces no error.** Check that it changes.
- **Things you switched off still exist.** Inventory them, or you will rebuild what you
  already own.
- **Write the start-up script while you still remember the steps.** A power cut is a bad
  time to find out you do not.
