---
title: 'The backup token that owned the hypervisor'
description: 'A Proxmox backup token with cluster-wide VM admin and no expiry read every VM in the cluster and flipped a guest on and off — no root, no password, just a header. Then I built the Wazuh rules that catch it.'
pubDate: 'Dec 16 2026'
heroImage: '../../assets/blog-placeholder-1.jpg'
---
I gave a backup account a token and told myself it was for backups. Then I used that one token to read every virtual machine in the cluster and switch a container on and off. No root. No password. Just a header.

This is build 7 of my detection arsenal, and the mistake at the centre of it is the most boring one I know: a machine identity with more power than its job. In the IAM world we call it non-human identity sprawl. In practice it is a line in a tutorial that says `--privsep 0` and an admin who runs it without reading what it does.

## The setup, wrong on purpose

Proxmox VE 9.3, two nodes, twenty guests. I created `svc-backup@pve`, a service user that exists only to take backups. Then I over-privileged it three ways, each wrong on its own:

```
pveum acl modify / --user svc-backup@pve --role PVEVMAdmin
pveum user token add svc-backup@pve backup --privsep 0
```

`PVEVMAdmin` is the built-in VM admin role. A backup needs `VM.Backup` and some datastore space. This role also grants config read, power control, snapshots, clone and migrate. I granted it at `/` — the cluster root — so the token sees every guest on every node, not a pool, not one VM. And `--privsep 0` turns privilege separation off, which means the token is not a reduced copy of the user. It is the user. No expiry.

A backup token should read its datastore and snapshot its own pool. This one could do anything to anything.

## One token, the whole cluster

Everything from here used only the token:

```
Authorization: PVEAPIToken=svc-backup@pve!backup=<secret>
```

First I listed the cluster:

```
GET /cluster/resources?type=vm
```

Twenty guests came back. Then I read each one's config, twenty calls:

```
GET /nodes/{node}/{type}/{vmid}/config
```

A backup token has no reason to read every config in the cluster, and the payoff for doing it showed up immediately. One guest had a secret sitting in its notes field:

```
"description": "... DB_PASSWORD=<decoy> ..."
```

I read a database password out of a VM description with a backup credential. Credentials in a file is credentials in a file, whether the file is on disk or in the hypervisor's API.

Reading is half of it. For the control half I made one throwaway container, CT 299, and pinned every state-changing call to it:

```
GET    /nodes/{node}/lxc/299/config
POST   /nodes/{node}/lxc/299/status/start
POST   /nodes/{node}/lxc/299/snapshot
DELETE /nodes/{node}/lxc/299/snapshot/{name}
POST   /nodes/{node}/lxc/299/status/stop
```

Read, start, snapshot, delete the snapshot, stop. Full lifecycle control of a running guest, from a backup token, over HTTP. CT 299 was the only guest I ever changed. Enumeration was read-only against all twenty; mutation touched 299 and nothing else. That pin lives in the attack script, not in my good intentions.

## Shipping the log, and two surprises

The detection plan was simple: send `/var/log/pveproxy/access.log` to Wazuh, decode it, alert. The log cost me most of the evening.

It looks like an ordinary combined access log. The timestamp is not. Proxmox writes the month as a number:

```
10.0.0.x - svc-backup@pve!backup [16/12/2026:...] "GET /api2/..."
```

`16/12/2026`, not `16/Dec/2026`. Wazuh's stock web-accesslog decoder wants a text month and never parses it cleanly. Annoying, but I expected some of that.

The second surprise was the one that actually wasted my time. I wrote a custom decoder for the raw line, loaded it, replayed traffic, and saw nothing. The events were arriving. They were just being matched as rule 31108 — "ignored URL" — by the built-in web-accesslog decoder. That decoder claims the line first. Once a parent decoder owns an event, your custom decoder on the same raw format never runs. I had a correct decoder that could not fire because something upstream ate every line before it got there.

So I stopped sending the raw line. A small forwarder on the pve host tails the log and re-shapes what matters. The useful trick is in the user field: Proxmox writes `user@realm!tokenid` for a token and `user@realm` for a ticket or password session. The `!` is a clean separator. If it is there, it is a token; if not, drop it. Password logins never reach the SIEM at all. The forwarder keeps only token traffic, pulls out the fields, and re-emits each request as a syslog line tagged `pveproxy` with `key=value` pairs. A dedicated decoder owns that tag outright — no parent to fight. Fields: `srcip`, `pve_user`, `pve_realm`, `pve_token`, `pve_method`, `pve_url`, `pve_status`.

## The ladder

Eight rules, 100840 through 100847, a severity ladder. 100840 is the silent base — any token request. 100841 flags a state change. 100842 catches power control, 100843 snapshots, 100844 clone or migrate, 100845 a single config read. 100846 is a frequency rule: the same token reading many configs in 60 seconds, correlated on the token name — that is the cluster walk. 100847 is the one I care about: a sprawl burst followed within 180 seconds by a power action, same token. Level 13.

Wazuh fires one terminal rule per event, so a full attack does not light up all eight. It shows as the config reads and the enumeration (100845, 100846), the snapshot work (100843), and then the chain (100847), which supersedes the standalone power alert. One level-13 event says: this identity read the cluster and then reached for the controls.

Every rule fired live. I also ran two controls. A benign token doing only `GET /version` and `GET /nodes` tripped none of the alert rules. Better, I left the real dashboard poller running — `monitor@pve!live`, a genuine read-only NHI that lists and polls status all day. Over the same window it tripped nothing. That is the control I like most, because I did not build it for the test. A production read-only token is a free, always-on negative control. If my rules were noisy it would be screaming. It is silent.

## The fix, which is cheaper than the detection

Turn privilege separation on. Give the token a scoped role — `VM.Backup` and `Datastore.AllocateSpace`, not `PVEVMAdmin`. Put the ACL on a pool or `/vms/<id>`, not `/`. Set an expiry. Four changes and the backup token can only take backups. The ladder then sits underneath as the net for the day someone forgets one of the four, or lifts the token off a CI runner — the first cluster walk plus one control action is a level-13 alert with the token's name already on it.
