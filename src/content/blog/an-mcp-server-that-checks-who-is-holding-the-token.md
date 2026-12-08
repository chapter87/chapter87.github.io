---
title: 'An MCP server that checks who is holding the token'
description: 'I put an MCP server behind a cloud identity provider and gave each agent its own identity and a five-minute token tied to a key. Then I stole the token. The official SDK, on its own, ran the tool for the thief.'
pubDate: 'Dec 8 2026'
heroImage: '../../assets/blog-placeholder-4.jpg'
---

MCP is how AI agents get tools. A server offers "look this up" or "change that", and an agent calls it. Most of the MCP servers I have looked at are protected by an API key in a config file, or by an OAuth token that works for anyone who has it.

Agents are bad at keeping tokens to themselves. Tokens end up in logs, in traces, in a prompt somebody pasted into a ticket. So I wanted to know what an MCP server looks like when a stolen token is worth nothing, and whether I would notice somebody trying one.

The server in this lab has three tools, and they sit on top of [the previous build](/blog/mfa-push-fatigue-is-not-a-rate-problem/): one tells you who you are, one reports how many MFA push prompts a person has been sent and how they answered, and one disables a push token. The callers are two agents, a reader and a responder. Nobody logs in. There is no human in this flow at all.

## The cloud side

Each agent is a service identity in my Okta developer tenant with its own key pair. It proves who it is by signing a short assertion with that key. There is no client secret to leak.

What it gets back is an access token that lives five minutes, is issued for this one MCP server, and carries a scope: `mfa.pressure.read` for looking, `mfa.token.disable` for acting. The reader may only be given the first. I asked for more with the reader's key five different ways and was refused five times.

The part that matters is that the token is bound to a second key, one the agent makes in memory and never writes down. This is DPoP. The token carries a fingerprint of that key, and every request has to come with a small proof signed by it: this method, this URL, this token, right now, and never used before. A token without its key is a string. Okta will not even issue an unbound token to these clients:

```
IDP_POLICY_OK reader_scopes=1 reader_asked_for_more=refused_5_of_5 responder_scopes=2 token_lifetime=300s key_bound=yes token_without_key=400:invalid_dpop_proof
```

## What the SDK does with that

I built the server on the official Python SDK. It handles the protocol and it has OAuth support: you hand it a verifier, it hands your verifier the token.

A string is all the verifier gets. The SDK's authentication reads `Authorization: Bearer`, and a bearer token is by definition good for whoever bears it. There is nowhere for a proof to go.

Before writing anything I measured what that means. Three servers with the same tool, a local key playing the identity provider, and two requests an attacker would send:

```
SDK_ALONE_MEASURED sdk_default_other_audience=ran sdk_resource_check_other_audience=refused
                   sdk_resource_check_stolen_bound_token=ran with_gate_stolen_bound_token=refused with_gate_owner=ran
```

The first server is the SDK with a verifier that checks the signature, the issuer and the expiry, and the settings otherwise as they come. I gave it a perfectly valid token that had been issued for a different service. The tool ran. Whether a token was meant for you is something the verifier has to check, unless you turn on a setting that is off by default.

The second server has that setting on, and refuses the foreign token. Then I gave it a key-bound token for the right server, sent by somebody without the key. The tool ran. The binding was in the token and nothing read it.

I don't think either of these is a bug. The SDK does bearer tokens and says so. But "our tokens are sender-constrained" is a sentence that is easy to say while running the second server.

The third server is the second one with a layer in front. The layer makes every decision itself, then passes the request on with a note attached, and the SDK-side verifier accepts only a token carrying that note for this request. The thief is refused and the owner gets in.

## Stealing it for real

Then the same thing against the real server, with real tokens from the real tenant, and Wazuh watching.

The thief has the reader's token. It sends it as a plain bearer token. It sends it with no proof. It makes a key of its own and signs a perfectly well-formed proof with that. Three refusals, and each raises an alert that names whose token it is. The victim, in other words, since the thief has no name:

```
WZ_STOLEN_OK as_bearer=401 without_proof=401 thiefs_own_key=401 rule=100785 names_victim_client=yes owner_still_works=yes
```

Suppose the thief was sitting on the wire and has a whole request, token and proof together. Sending it again fails, because the server remembers every proof for as long as it could still be valid. A proof the agent made for a different server fails. A proof from ten minutes ago fails.

A token that my tenant really issued, to one of my real agents, with a real proof, but for a different resource: refused. Three forged tokens, one of them the genuine one with the scope edited: refused. A genuine token one second after its five minutes: refused.

And the quiet one. The reader agent, with its own valid token and its own key, calls the tool that disables things. Nothing is stolen here. An agent is simply doing more than it was given. The tool refuses, the push token it aimed at stays active, and the alert names the agent and the tool.

## A bug in my own alerting

I had a ninth rule: eight refusals from one address in a minute means somebody is working through the door. The check for replayed proofs failed with "no alert" for one of its three requests.

The alert was missing because my own rule had eaten it. In Wazuh, a frequency rule fires in place of the event that completes the count. The eighth refusal in that minute happened to be the proof made for another server, a level 12 alert, and what the SIEM stored instead was a level 10 "repeated refusals". An attacker who wanted the stolen-token alert to go missing would only have had to send seven junk requests first.

The counting rule now counts only the two cheap refusals, no token and junk token. The ones that mean something are never part of a count.

## The chain

The reason the tools exist is this sequence, which one check runs end to end. Six unanswered MFA prompts hit a throwaway user, and the previous build's detector raises its burst alert. The reader agent asks the MCP server about that person and is told six. The responder agent disables the token. The next login attempt for that user sends no prompt.

```
WZ_CHAIN_OK pressure=100763 reader_saw_pushes=6 audit_read=100781 responder_disabled=1 audit_write=100782 push_after_response=not_sent alerts_name_each_agent=yes
```

The SIEM has one line for the lookup and one for the action, each naming a different agent.

## What the server itself can reach

A server that guards its door this carefully and then holds an admin password behind it has moved the problem one step along.

So the two things the tools reach are narrow too. The lookup uses a database login that can read four columns of one table. The action uses an MFA admin account that can disable a token. I tried ten other things with that account against a real token, among them delete, enable, set a PIN, enrol a new token and read the policies. All refused. It can't list tokens either.

Getting there had a trap. privacyIDEA gives every admin every right until the first admin policy is written. After that, admins have only what policies grant. Writing "this account may disable" as the first policy would have taken everything from the real administrator in the same moment. The setup script writes two policies together, the administrator's full list first, and removes both if the administrator turns out to have lost anything.

The container the server runs in is read-only, has no capabilities, and holds one file from the host. A check dumps everything readable inside it and looks for seven secrets that live on the same workstation. It finds none of them:

```
MCPGATE_ISOLATED container=read-only,no_capabilities,not_root,1_mount,loopback_port foreign_secrets=0_of_7 db_role=4_columns_read_only mfa_admin=disable_only(10_other_actions_refused,0_tokens_listable)
```

If somebody takes the server over completely, they get counts of MFA events per user and the ability to switch push tokens off. That would be loud, and it can be undone.

## The receipts

The decisions are tested offline, 31 tests, and a second script plants 33 bugs in the gate one at a time to see that a test fails for each:

```
GATE_TESTS_OK ran=31 planted_bugs_caught=33/33
```

The build is held to 22 gates, each a command that has to exit clean and print a line only a passing run prints. The checker's last lines, just before publishing:

```
MCPGATE-GATES.md: 22 gates
UNMET: 1 (met: 21)
```

The unmet one checks that this post is live.

Code, rules and the ledger are in [mcp-gate-lab](https://github.com/chapter87/mcp-gate-lab).

## What I didn't fix

The memory of used proofs lives in one process. With two copies of the server behind a load balancer, a captured proof could be replayed against the other copy for up to a minute. One copy, as here, is fine. More than one needs a shared store, or server-issued nonces, which the standard allows and I have not built.

Binding a token to a key protects the token. It does not protect the agent. Whoever can run code as the agent can ask it to sign things. Keys held in hardware are the usual answer and are not in this lab.

The scope check lives in each tool. If I add a fourth tool and forget the line, it has no scope check. I would rather the framework did this per tool.

In Okta, each authorization server has its own issuer and one audience, so my "token for another resource" from the real tenant is caught by the issuer check before the audience check is reached. The pure audience case is covered by the offline tests only.

Everything ran against my own lab and my own developer tenant.
