# Scripts for "Two sites, one OpenNebula"

These are the scripts behind the guide
[Two sites, one OpenNebula: bringing two running KVM hosts in different cities under one front-end, without moving a disk](https://ngnext.tech/knowledge/two-site-opennebula-one-front-end-kvm).

Two of them (`host/ng-vm` and `host/site-a/staged-start.sh`) are also the start path measured in the follow-up,
[OpenNebula 7.4.1 front-end site on KVM: an unplanned power cut and a 10-minute WAN outage, tested on production](https://ngnext.tech/knowledge/opennebula-front-end-site-power-cut-wan-outage-test).

They bring virtual machines that already run under plain KVM and libvirt under one OpenNebula 7.4.1 front-end, without reinstalling a host, copying a disk or changing the guest's hardware. Read the guide first. The scripts are small and do not explain the method.

## What this is, and what it is not

- These are the scripts as they ran on two production hosts (AlmaLinux 9.8, OpenNebula 7.4.1 CE, libvirt modular daemons) in November 2026. Site names, VM names, addresses and paths are replaced with the guide's own names (Site A, Site B, `site-a`, `site-b`, example addresses). Nothing else is changed. `AUDIT.md` lists every changed line.
- They are not a product. They have no installer, no tests of their own and no option parsing beyond what is shown. Expect to read each one before you use it.
- They were written for one estate. Several defaults are that estate's choices (datastore ids, VM names in example files, wait times). The table below says which.
- Two files carry fixes made after an audit on 3 December 2026 (`host/ng-vm`, `move/one_move.py`). The fixed files are the ones installed now; `AUDIT.md` says what was tested. Known limits that remain are at the end of this file.

## Layout

| Path | What it does | Runs on |
|---|---|---|
| `move/one_move.py` | `prep`, `switch`, `rollback`, `forget` for one VM | front-end, as root |
| `move/golden_merge` | deploy hook: boots a moved VM from its saved libvirt XML | every KVM host (pushed by `onehost sync --force`) |
| `move/deploy-golden-merge.patch` | the block added to the stock `vmm/kvm/deploy` of OpenNebula 7.4.1 | front-end |
| `move/keep_qemu.py` | gives an unmoved VM a per-VM label so it keeps running as `qemu` | host, during preparation |
| `move/move-vm.sh` | wrapper: baseline, `prep`, `switch`, then every comparison | front-end, as root |
| `checks/xcheck.py` | compares two live libvirt definitions of one VM | front-end |
| `checks/gcheck.sh` | prints a guest's identity over SSH | where the guest is reachable |
| `checks/svc.sh` | prints a guest's containers, listening ports and failed units | where the guest is reachable |
| `checks/sweep.sh` | inside a guest: containers that are up but no longer serving | guest |
| `host/ng-vm` | start, stop and inspect a VM by its name, whichever system runs it | every host |
| `host/ng-one-vms.service` | starts moved VMs at boot and stops them at shutdown, without the front-end | a host whose front-end is elsewhere (Site B) |
| `host/start-order.conf.example` | optional boot order for `ng-vm start-all-one` | same host, as `/etc/ng-vm/start-order.conf` |
| `host/hyp-ordered-reboot.sh` | stops guests in ordered groups, then reboots the host | every host |
| `host/site-a/staged-start.sh` | boot order on the machine that is both front-end and host | Site A |
| `host/site-a/ng-one-vms-stop.service` | stops OpenNebula-run VMs cleanly before that machine goes down | Site A |
| `sunstone/sunstone-allowlist.py` and its unit and timer | keeps one site's changing public address on a Cloudflare IP list | front-end |
| `tests/tunnel-drop.sh` | cuts a host's management path for a set time, then restores it | Site B host, detached |

## What each script assumes

Read this before running anything on your own hosts.

- **Storage:** disks are qcow2 files on local storage. `one_move.py` refuses any other disk type.
- **Networks:** every OpenNebula network uses `VN_MAD="dummy"`, one network per existing bridge, one cluster per site. The local start in `ng-vm` runs `virsh create` on the last deployment file and does not run any OpenNebula network or storage driver. With another network driver, a local start would bring a VM up without its network setup.
- **Datastores:** image and system datastores use the `shared` transfer driver, and images are registered as links to the real disks.
- **Names:** VM names must be plain (letters, digits, dot, dash, underscore). Names are placed into shell commands without quoting.
- **Access:** `one_move.py` runs as root on the front-end and reaches the host as root over SSH (`HOST_SSH`). The wrapper logs in to guests with `StrictHostKeyChecking=no`.
- **Architecture:** `x86_64` is written into the VM template.
- **Local mode in `ng-vm`:** chosen when `/usr/bin/onevm` does not exist on the machine. A KVM host that has the OpenNebula command-line tools installed will be treated as a front-end.
- **Estate values you must change:** `IMG_DS`, `SYS_DS`, `HOSTN` and `RD` in `move/move-vm.sh`; the names and addresses in `host/start-order.conf.example` and `host/site-a/staged-start.sh`; `FE`, the test VM name, the addresses and the two URLs in `tests/tunnel-drop.sh`; `BTH` and the two files under `/etc/cloudflared/` for `sunstone/sunstone-allowlist.py`.

## Order of use

The guide's steps give the order. In short:

1. Survey the hosts read-only and rehearse in a sandbox (guide, steps 1 and 2).
2. Front-end: apply `move/deploy-golden-merge.patch`, copy `move/golden_merge` beside `deploy`, run `onehost sync --force`.
3. Each host: prepare it as in step 4 of the guide. `move/keep_qemu.py` is used there.
4. Each host: install `host/ng-vm`, and change your own start and reboot scripts to call it.
5. Move one throwaway VM, roll it back, move it again. Then move real VMs with `move/move-vm.sh`.
6. A host whose front-end is elsewhere: install `host/ng-one-vms.service`.

`one_move.py` environment: `IMG_DS` and `SYS_DS` (required), `HOST_SSH`, `WAIT_CMD`, `SHUTDOWN_WAIT`, `VNC_LISTEN`, `TPL_DIR`.

## Tested and not tested

| Tested in the run the guide describes | Not tested |
|---|---|
| 34 VMs moved, BIOS and UEFI, Secure Boot, virtual TPM, CPU pinning, macvtap, virtiofs | Windows guests, shared storage, LVM, Ceph |
| `rollback` on four sandbox VMs (plain, UEFI, pinned, virtiofs), and on one sandbox VM with UEFI and a TPM | `rollback` of a production VM |
| An 8-minute cut of the management path; a planned reboot of each host | A host boot while the link is down |
| On 3 December 2026 ([follow-up](https://ngnext.tech/knowledge/opennebula-front-end-site-power-cut-wan-outage-test)): an unplanned power cut of Site A, front-end and host together, and both uplinks of Site A disabled for 9 min 59 s. `host/site-a/staged-start.sh` and the 28 Nov revision of `ng-vm` started all 14 production VMs after the cold boot; the wait for OpenNebula was 203 s against the 420 s limit | A power cut of the Site B host; a pulled cable, a degraded link, or a WAN outage longer than 10 minutes; the revision of `ng-vm` in this folder on a front-end after a cold boot |
| `ng-vm start-all-one` in name order at a real host boot | The boot order file at a real host boot (tested on one throwaway VM only) |
| OpenNebula 7.4.1 | A package upgrade with moved VMs present; any other release |

## Known limits

1. `move/one_move.py prep`: images are registered before networks are checked. If the network check fails, the links and image records stay and no facts file exists for `forget` to use; remove them by hand.
2. `move/one_move.py switch` and `host/hyp-ordered-reboot.sh` ask a guest to shut down once. A guest that is still booting ignores the request; `switch` then stops after `SHUTDOWN_WAIT` (300 s) with the VM untouched, and the reboot script aborts. Wait until the guest is fully up.
3. `move/one_move.py switch`: the branch that stops when a VM is not `RUNNING` after 120 s was added on 3 December 2026 and has not been triggered in a test.
4. The boot order file for `ng-vm start-all-one` has been tested on one throwaway VM only, not at a real host boot.
5. `host/site-a/staged-start.sh` counts its 180 s head start for the first VM from the start of the script. After a cold boot of the front-end the wait for OpenNebula uses that time up, and the replicas start at once (seen on 3 December 2026; not fixed).

## Licence

Apache License 2.0; see `LICENSE`. Copyright 2026 NG-NeXT Tech Private Limited. The context lines in `move/deploy-golden-merge.patch` come from OpenNebula's `deploy` script, which is under the Apache License 2.0.
