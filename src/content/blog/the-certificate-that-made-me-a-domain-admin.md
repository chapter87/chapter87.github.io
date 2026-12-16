---
title: 'The certificate that made me a Domain Admin'
description: 'A Domain Users member minted an Administrator certificate from a misconfigured AD CS template, used it for PKINIT, and walked off with the admin hash. Then I built the Wazuh rules that catch it in what the DC actually logs.'
pubDate: 'Dec 16 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---

I gave a test user one privilege: membership of Domain Users. Fifteen minutes later I was holding the Administrator NT hash. No password was cracked. Nothing moved laterally. The domain controller handed me the keys because I asked it politely, through its own certificate authority.

This is build 6 of the arsenal. The vulnerability is ESC1, the oldest and most reliable misconfiguration in Active Directory Certificate Services. I'd read about it plenty. Running it against my own DC and watching what the event log actually said taught me more than the write-ups did.

## The setup

`DC1` in `homelab.local` runs an Enterprise Root CA called `homelab-DC1-CA`. I published a certificate template named `ESC1VulnUser` with the classic flaw set. The template lets the enrollee supply the subject (`msPKI-Certificate-Name-Flag = ENROLLEE_SUPPLIES_SUBJECT`, 0x1). Its EKU includes Client Authentication. There's no manager approval and no signature requirement. Domain Users can enroll.

Each on its own is a choice someone might defend. Together they mean any user can request a certificate that claims to be somebody else, then log in as that somebody else. Certipy spots it on sight:

```
ESC1: Enrollee supplies subject and template allows client authentication
```

## One command up, one command across

My attacker is `esc1victim`. Domain Users, nothing else. First, ask the CA for a certificate and tell it the subject alternative name is the Administrator:

```
certipy req -u esc1victim -p <password> -dc-ip <dc> \
  -ca homelab-DC1-CA -template ESC1VulnUser \
  -upn administrator@homelab.local
```

The CA issues it. It never checks whether esc1victim has any business being Administrator, because the template said the requester picks. Now authenticate with it:

```
certipy auth -pfx administrator.pfx -dc-ip <dc>
[*] Got hash for 'administrator@homelab.local': <redacted>
```

PKINIT gives back a TGT as Administrator, and UnPAC-the-hash pulls the NT hash out of it. That's the whole escalation. Two commands, the second just cashing the first.

## The pivot, and the surprise

The attack is well understood. The detection was the point of this build, and that's where the DC taught me something I hadn't expected.

I didn't add an agent or a decoder. `DC1` already forwards its Windows Security channel through Wazuh. The one thing I had to turn on was CA auditing, because without it the certificate events never get written:

```
certutil -setreg CA\AuditFilter 127
```

plus the Certification Services and Kerberos audit subcategories. Once that was on, I ran the attack and went looking for event 4887, the "certificate issued" event, expecting to read the subject alternative name out of a dedicated field.

It wasn't there. No `SubjectAltName` field, no `CertificateTemplate` field, no `SerialNumber` field. Every piece of ESC1 detection advice I'd seen keys off those, and my DC emits none of them.

What it emits is the original version 0 AD CS schema. The enrollee-supplied identity lives inside a free-text `Attributes` blob, as two lines:

```
CertificateTemplate:ESC1VulnUser
SAN:upn=administrator@homelab.local
```

And right next to that, the `Requester` is `HOMELAB\esc1victim` and the `Subject` is `CN=Esc1victim`. There's the tell, in plain text. The user who made the request is esc1victim. The certificate names administrator. That transposition is the attack, written into the log in two adjacent fields. A normal enrolment of the built-in `User` template has no `SAN:upn=` line at all, so the line's mere existence already means someone supplied their own identity.

If I had written my rules against the documented schema they would have matched nothing, and I'd have believed the attack was invisible. It wasn't. It was just somewhere else.

The logon side was cleaner. PKINIT writes event 4768 with `CertIssuerName` and `CertSerialNumber` populated. On an ordinary password logon those fields are empty, and Wazuh drops empty fields before they reach the rule engine. So "this field exists" reliably means "this was a certificate logon." PreAuthType 16 confirms PA-PK-AS-REQ.

## The rules

I built a ladder rather than a single alarm, because the same event stream carries both the attack and a lot of legitimate certificate activity.

- 100830, level 3: a certificate was issued. Baseline.
- 100831, level 5: issued from the `ESC1VulnUser` template.
- 100832, level 10: issued with an enrollee-supplied UPN SAN. The transposition itself.
- 100833, level 13: the supplied SAN names a privileged principal — administrator, krbtgt, anything matching `*admin*`.
- 100834, level 6: a PKINIT certificate logon happened.
- 100835, level 13: a PKINIT logon as a privileged account.
- 100836, level 14: a privileged issuance followed within ten minutes by a privileged PKINIT logon.

100836 is the one I actually want paged on. It's the kill chain correlated: the forged cert came out, and then it was used, and both touched a privileged name. Wazuh only records the most-specific terminal rule per event, so a real run doesn't spew all seven. It produces exactly two alerts — 100833 when the certificate is issued, 100836 when the chain closes.

## Making sure it isn't crying wolf

A level 14 rule earns its keep only if it stays quiet during normal work. I ran three controls.

First, I pointed the transposition at a non-privileged user, `esc1victim2`, instead of Administrator. 100832 fired, because an identity was still being supplied. 100833 did not, because the name wasn't privileged. The severity line held exactly where it should.

Second, a benign self-PKINIT, a user logging in with a certificate that honestly names themselves. 100834 fired, 100835 did not.

Third, a plain `User`-template enrolment. Only 100830 fired. None of the ESC1 or escalation rules went off.

On top of that, 23 offline unit tests run the regexes against captured event XML, so I can change a rule and know at once whether I broke the matching.

## What it means

The detection is a safety net, and a net is all it is. The fix is upstream. Pull `ENROLLEE_SUPPLIES_SUBJECT` off any template that can do client authentication. Require manager approval. Narrow who's allowed to enroll. Apply the KB5014754 strong certificate mapping so a forged SAN can't be turned into a logon. Do those and the attack stops existing rather than merely getting noticed.

But templates drift. Someone clones a working one, loosens a flag to fix an enrolment problem, and the hole is back. The reason to ship 100830 through 100836 is that the day a vulnerable template reappears, the first privileged request through it writes a level 14 alert, and you hear it from your SIEM instead of from your domain admin's hash turning up somewhere it shouldn't. Turn the auditing on, write the rules against what your DC actually logs, and keep the net under the fix.
