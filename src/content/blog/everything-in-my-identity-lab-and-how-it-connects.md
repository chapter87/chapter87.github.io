---
title: 'Everything in my identity lab, and how it connects'
description: 'A full tour of the identity and access management lab I run at home: every tool, what each one is for, how they hand identity data to each other, and screenshots and check output as proof that it is real and running. No addresses, no secrets, nothing an attacker could use.'
pubDate: 'Dec 1 2026 21:00'
heroImage: '../../assets/blog-placeholder-3.jpg'
---

I have written about pieces of this lab for six months. A domain controller here, a SIEM
there, a post about why my tests lied to me. Nobody reading those could see the whole thing,
and for a while neither could I.

This is the whole thing. Every tool, what it is for, and how the tools pass identity to each
other. Then the proof that it exists and runs.

## The map

<a href="/iam-lab/map.svg"><img src="/iam-lab/map.svg" alt="Map of the identity lab in six layers: sign-in, directories, governance and privilege, workload identity and authorization, the attacker's view, and monitoring, on top of a platform of two hypervisor nodes, a workstation and a cloud server." style="width:100%;height:auto;border:1px solid #e5e7eb;border-radius:8px" /></a>

*Open the map full size by clicking it.*

An identity system answers four questions, in this order:

1. **Who are you?** Sign-in.
2. **Where is that written down?** Directories.
3. **What should you have, and who agreed?** Governance, privilege and multi-factor.
4. **Did anything suspicious happen?** Monitoring.

Most home labs stop at the first one. A login page appears, the job feels done. The other
three are where identity teams spend their days, so that is where most of this lab's effort
went.

## Layer by layer

### 1. Sign-in

| Tool | Why it is here |
|---|---|
| **Okta** (cloud tenant) | The commercial identity provider most job adverts name. Phishing-resistant MFA is required for the admin console, and a break-glass admin exists for the day I lose my device. |
| **Keycloak** (three instances) | Two current ones for realms, clients, OIDC and SAML. One deliberately old version kept as a target for studying a known vulnerability. |
| **Authentik** (two instances) | A second identity provider, so I can compare how two products model the same flow. |
| **Zitadel** | A third, newer design. Useful mostly for seeing what the others chose not to do. |
| **OpenAM** (old and new) | A pair of versions on either side of a deserialization bug, for studying how one fix left a second path open. |

### 2. Directories

| Tool | Why it is here |
|---|---|
| **Active Directory** | A domain controller and a member server. Still the centre of most corporate identity. |
| **OpenLDAP** | A plain directory that the governance platform writes to. Nobody edits it by hand any more. That rule is the point. |
| **FreeIPA** | Linux identity: LDAP, Kerberos and a certificate authority in one. The Linux answer to Active Directory. |

### 3. Governance, privilege and multi-factor

| Tool | Why it is here |
|---|---|
| **midPoint** | Identity governance. It reads an HR file, decides what each person should have, and writes accounts and group membership into the directory. Joiner, mover, leaver, reconciliation, access reviews. |
| **Apache Syncope** | A second governance product, for comparison. |
| **Teleport** | Privileged access. Short-lived access to servers and databases, with the session recorded. |
| **privacyIDEA** | A dedicated MFA server. Token enrolment and validation without relying on the cloud tenant. |

### 4. Workloads

People are the minority of identities in a real company. Service accounts, containers and
scripts outnumber them, and they are the ones attackers steal.

| Tool | Why it is here |
|---|---|
| **SPIRE** | Gives each workload a short-lived, verifiable identity instead of a password in a config file. |
| **OpenBao** | Hands out secrets only to a workload that has proved who it is. |
| **OpenFGA** | Authorization by relationships. "Sam is in the platform team. The platform team can edit the roadmap. So Sam can edit the roadmap." |
| **Token broker** (my own, small) | Sits between SPIRE and OpenFGA. It checks the workload's identity, then asks the permission question on its behalf, so the workload never holds a static key. |
| **Open Policy Agent** | Authorization by rules. I wrote the same example in both engines to see how the two approaches differ. |

### 5. The attacker's view

| Tool | Why it is here |
|---|---|
| **BloodHound CE** and **Certipy** | Turn the Active Directory into a graph of who can reach what. Defenders read lists. Attackers read graphs. |
| **A phishing-proxy container and the old Keycloak and OpenAM** | Targets and tooling for studying specific attacks, kept inside the lab. |

### 6. Watching

**Wazuh** is the SIEM: a manager, an indexer and a dashboard, with agents on the lab
machines. Everything else in the lab is expected to report to it. If an event is not in the
SIEM, I treat it as not having happened.

## How identity moves through it

A list of tools proves little. The connections are the lab. These are the paths that run
end to end today.

**A new starter.** I add a row to the HR file. midPoint picks it up, creates the person,
works out their department role, and writes the account and group membership into OpenLDAP.
Move them to another department and the old group is removed as the new one is granted.
Mark them as a leaver and the account is disabled and stripped, not deleted, so the audit
trail survives. Every one of those changes is shipped to Wazuh, and a rule fires if someone
gains a privilege outside that pipeline.

**A workload asking for something.** A container starts and receives its identity from
SPIRE. It presents that identity to the broker. The broker verifies the signature, checks
the workload is on its allowlist, and asks OpenFGA whether this caller may do this action.
A second path lets the same identity fetch a secret from OpenBao. A valid identity that is
not allowed is refused, and that refusal lands in Wazuh as an alert.

**A cloud sign-in.** Okta syncs people from Active Directory and signs them into an
application over both OIDC and SAML. A poller pulls Okta's audit log into Wazuh. I test it
with a failed login for a user that does not exist, and wait for the alert.

**An attack path.** BloodHound collects from the domain controller and draws who can reach
the top-tier groups. The first surprise it gave me: the service accounts that sync the
directory to the cloud can replicate every password hash in the domain. On a list they look
like plumbing. On the graph they sit next to the domain admins.

## Proof

Screenshots first, each taken from the running lab today. I cropped and blurred where a
picture showed something that should not be public. I explain what at the end.

**The machines underneath.** Two hypervisor nodes and the guests on them.

![The Proxmox cluster view listing the lab's virtual machines and containers, including the domain controller, member server, Keycloak, Wazuh and Syncope.](/iam-lab/proxmox.png)

**Governance.** midPoint after the upgrade to the current release, with its users, roles,
resources and tasks.

![midPoint info dashboard showing 12 users, 9 roles, 2 resources up and 4 active tasks.](/iam-lab/midpoint.png)

**Authorization by relationships.** The model, the stored facts, and a live answer. Nobody
wrote "Sam can edit the roadmap". It follows from two facts.

![OpenFGA explorer page showing the authorization model, three stored relationship tuples, and a check that returns ALLOWED for sam editing the roadmap through group membership.](/iam-lab/openfga.png)

**The attacker's graph.** Who ends up in the built-in Administrators group, and through
which groups.

![BloodHound graph showing the Administrator user as a member of Domain Admins and Enterprise Admins, both of which are members of the Administrators group.](/iam-lab/bloodhound.png)

**Multi-factor.** The privacyIDEA dashboard after my test enrolled a token, accepted the
right code and refused a wrong one. The failures on the chart are that test doing its job.

![privacyIDEA dashboard showing authentication activity with successful and failed attempts, and failure reasons split between MFA and password failures.](/iam-lab/privacyidea.png)

**Monitoring.** Agents and a day of alerts.

![Wazuh overview showing active agents and the last 24 hours of alerts by severity.](/iam-lab/wazuh.png)

**The cloud tenant.** Okta's admin console, with my name and the tenant name blurred.

![Okta admin console dashboard showing user, group and SSO application counts, with the service and integration agents operational.](/iam-lab/okta.png)

**Okta's log, inside the SIEM.** This is the dashboard I built for the Okta feed. The big
humps are a bug, and I am leaving them in. Whenever the lab was switched on, a poller re-sent
the same events every two minutes, until I fixed it on the afternoon of the capture. The flat
line after that is what the feed should look like: a handful of real events.

![Wazuh dashboard for Okta events showing total alerts, outcomes, severity and events over time, with large bursts that stop in the afternoon.](/iam-lab/wazuh-okta.png)

**Linux identity.** A fresh FreeIPA server. Empty for now, which is honest.

![FreeIPA web interface showing the active users list with the admin account.](/iam-lab/freeipa.png)

Screenshots can be staged, so the second kind of proof is behaviour. One command reports on
every component:

![Terminal output of the lab status command listing every component as ok, ending with an all-up line.](/iam-lab/status.png)

And one command re-runs every check I have written for the lab. A check is a command with an
expected answer. It only counts when it is run again, never because it passed last week.

![Terminal output showing six groups of checks totalling 68, all met, followed by the policy engine answering four permission questions with two true and two false.](/iam-lab/checks.png)

Sixty-eight checks is a small number. What matters more is what kind they are. Several try
the wrong thing on purpose and require a refusal: a wrong password, a wrong one-time code, a
request with no token, a user with no relationship to the document. A lab where every test
expects "yes" has only shown that it is switched on.

## What I am deliberately not showing

A public write-up of a security lab should not be a map for attacking it. So:

- No network addresses, hostnames, ports or domain names. The pictures were cropped to the
  page content and I checked each one before publishing.
- No passwords, tokens or keys. The lab's secrets live in owner-only files and a secrets
  manager, and none of them appear in the screenshots or the text.
- Three guest names are blurred in the hypervisor picture because they belong to other
  projects.
- In the cloud tenant's console my name and the tenant's name are blurred, and the SIEM
  dashboard is cropped above the table that lists account names.
- The lab sits on a private network. Nothing in it is reachable from the internet, and the
  deliberately vulnerable versions exist only there.

## What it is still missing

It is a lab, and it has gaps I know about.

- **FreeIPA is empty.** It is installed and answering, but no Linux host is enrolled yet.
- **privacyIDEA is not wired into a sign-in flow.** It validates tokens for two test users.
  The useful step is putting it in front of a real login.
- **The broker still holds one shared key** for its upstream. Mutual TLS would remove it.
- **Privileged access management for the cloud side is paused.** The piece that needs a paid
  licence is switched off.
- **I have not started the whole lab from a cold boot of every machine with the new start
  command.** I tested it by stopping everything on one machine. That is a smaller claim and
  I will not stretch it.

The next post will be about one of those, probably the first one that breaks.
