# Audit of the publish candidate

Date: 3 December 2026. The audit itself was read-only on both hosts. Afterwards, on the owner's instruction the same day, two fixes were tested in the sandbox and installed (section 5); the candidates were then rebuilt from the installed files.

Scope: the nine scripts the guide names, plus what else the guide leans on. The guide audited is the live copy, "Updated: 2026-12-02".

The raw diffs between each installed file and its candidate contain real names, so they are kept outside this folder, in `publish-audit-private\diffs\` beside it, with the installed copies (and the two files as they were before the fixes) in `publish-audit-private\installed\`. This file describes each hunk without the private strings.

## 1. Summary

- **Rule followed:** every candidate is the installed file with names, addresses and paths replaced, and nothing else. No reader gets a script that never ran. Defects were fixed on the hosts first (section 5), then the candidates were rebuilt.
- **Files:** 18 files and one patch. 7 are byte-identical to the installed copy. 11 differ only by the replacements in section 3.
- **The two checksum mismatches are explained** (section 2).
- **One real defect found in an installed script, now fixed:** the shutdown retry in `ng-vm` on the Site B host did nothing, because of a stray control byte.
- **Six corrections for the guide** (section 6).

## 2. The two known mismatches

**`ng-vm` on the Site A host matches neither earlier copy.** Three revisions exist, each a superset of the one before:

| Revision | Where it is installed | What it added |
|---|---|---|
| 28 Nov | Site A host (front-end and host on one machine) | first version, plus the fallback to libvirt when logins are closed at shutdown |
| 29 Nov | was on the Site B host until 30 Nov | local mode for a host without the OpenNebula CLI, `start-all-one`, the shutdown retry line |
| 30 Nov | Site B host, 30 Nov to 3 Dec | the optional boot order file |
| 3 Dec | Site B host now | the shutdown retry fixed (one byte) |

The earlier write-up copy was the 29 Nov revision with names replaced; the working copy on the operator PC had moved on to 30 Nov. Site A was never updated because it does not use local mode. The candidate is the 3 Dec revision, the one installed on the Site B host.

What this means for fidelity: on a front-end (`/usr/bin/onevm` present) the candidate takes the same branches as the 28 Nov file. The differences on that path are one changed log message, one added guard (`[ $LOCAL = 1 ] ||`), the retry line (which now works, see section 5) and the usage text. But the candidate itself has only ever run on a host without the CLI. Its front-end branches ran in production as the 28 Nov file.

**`one_move.py` on the front-end matched the working copy, not the write-up copy.** The write-up copy differed from it in one comment line (a site name replaced). Since 3 Dec the installed file also carries the fixes in section 5. The candidate differs from the installed file in that comment and in the default of `TPL_DIR` (section 3).

## 3. Fidelity: every difference from the installed copy

Checksums of the installed copies were taken on both hosts on 3 Dec and match the copies used here; the two fixed files were read back from the hosts after the install.

| Candidate | Installed on | Lines | Differences from the installed copy |
|---|---|---|---|
| `move/one_move.py` | front-end | 333 | 2 lines. Default of `TPL_DIR` (a directory on our front-end) changed to `/var/lib/one/move/tpl`; it can be set in the environment. One comment: site names replaced |
| `move/golden_merge` | front-end and both hosts | 143 | none |
| `move/deploy-golden-merge.patch` | front-end and both hosts | 6 added | generated as `diff -u` of the stock 7.4.1 `deploy` against the installed `deploy`; the installed file's checksum is the same on both hosts |
| `move/keep_qemu.py` | front-end | 21 | none |
| `move/move-vm.sh` | front-end | 54 | 6 lines. File renamed. Header comments: site and host names replaced. `HOSTN` (the OpenNebula host name), `RD` and `D` (two directories), the evidence folder prefix and the value `VIA=` takes for "from the front-end" renamed |
| `checks/xcheck.py` | front-end | 63 | none |
| `checks/gcheck.sh` | front-end and Site B host | 4 | none |
| `checks/svc.sh` | front-end and Site B host | 5 | none |
| `checks/sweep.sh` | Site B host | 12 | none |
| `host/ng-vm` | Site B host | 197 | 1 comment line: host name replaced |
| `host/ng-one-vms.service` | Site B host | 21 | 2 lines: `Description=` and one comment, names replaced |
| `host/start-order.conf.example` | Site B host | 15 | 5 lines: VM names and guest addresses replaced |
| `host/hyp-ordered-reboot.sh` | both hosts | 30 | 1 comment line: an internal work label removed |
| `host/site-a/staged-start.sh` | Site A host | 29 | 6 lines. File renamed. Comments, the log file name, the log message and the default VM lists in `BOOT` and `ORDER`: names replaced |
| `host/site-a/ng-one-vms-stop.service` | Site A host | 19 | none |
| `sunstone/sunstone-allowlist.py` | front-end | 65 | 13 lines. Comments and log messages: names replaced. `BTH`: the router's dynamic-DNS name replaced with a placeholder. **Behaviour-relevant:** the tag the job uses to recognise its own list items (the start of the item comment) and the comment it writes were the site's real name; both are now `site-a`, consistently |
| `sunstone/sunstone-allowlist.service` | front-end | 6 | 1 line: `Description=` |
| `sunstone/sunstone-allowlist.timer` | front-end | 8 | 1 line: `Description=` |
| `tests/tunnel-drop.sh` | Site B host | 33 | 15 lines: the front-end's two addresses, the test VM's name and address, two public URLs, and the working directory replaced |

Left out, with reasons:

- The Cloudflare one-time setup script: it reads an account-wide credential from a private file layout and is specific to one account.
- The in-guest API watchdog: it belongs to one application, not to the method.
- The two reboot snapshot and compare scripts: half of the snapshot script is a list of our VMs by name with their addresses. Worth publishing only after it is rewritten to take that list from a file.
- The full patched `deploy`: it is OpenNebula's file. The patch carries the change.

## 4. Correctness, per file

"Stranger" below means a reader running the file on their own hosts.

### `move/one_move.py`

Does what the guide says for `prep`, `switch`, `rollback` and `forget`. The guard emulator works as described: a moved VM cannot boot with generic hardware if the hook is missing.

Findings:

1. **Fixed 3 Dec. `rollback` treated "no answer" as "gone".** Before the fix, with `oned` down or the CLI failing, both state reads return empty, no power-off is sent, the wait loop ends at once, and the script restores owners, defines the libvirt domain and starts it. If OpenNebula's copy is still running, two processes are aimed at the same disk. qcow2 locking should refuse the second, so the likely result is a failed start with owners already changed back under a running VM. Now it stops when the state is empty, before anything is changed.
2. **Fixed 3 Dec. `switch` could report success for a VM that never ran.** The wait for `RUNNING` is 120 one-second polls and has no failure branch for "still booting"; `WAIT_CMD` is tried 180 times and its failure is not noticed. Now it fails after the first and warns after the second. The warning was seen in a test; the failure branch has not been triggered.
3. **`prep` is not safe to repeat after a failure.** Links and images are created before networks are resolved, and the facts file is written last. A failure in between (most likely "expected exactly one OpenNebula network on bridge ...") leaves images and links with nothing for `forget` to read. A second `prep` then stops at `oneimage create` because the name exists. Not fixed: it needs a reorder, which should be rehearsed first.
4. **Fixed 3 Dec.** A missing `IMG_DS` or `SYS_DS` ended in a `KeyError` traceback; it now gives a one-line message.
5. **Names are not quoted.** The VM name goes into shell commands as it is. Safe for plain names; not for names with spaces or shell characters. Documented in the README.
6. **`rollback` restores only what `prep` recorded:** the top disk layers and the firmware-variables file. Files changed by hand during host preparation (middle layers, seed images, TPM VMs' files) are not restored. Rollback of a TPM VM was run once, on 3 Dec, on the sandbox VM with UEFI and a TPM: back under libvirt in 10.3 s, moved again, TPM state file unchanged in size and no setup lines in the new TPM log.
7. **Trust:** the facts file on the host is owned by `oneadmin`, and `rollback` uses its owner fields in a root `chown`. Anyone who can write as `oneadmin` on the host can steer a root command. On these hosts `oneadmin` already controls libvirt, so it adds little, but a stranger should know.
8. `forget` leaves the one-address MAC range in the network and the `orig/` files on the host. Harmless; documented here.
9. `x86_64` is fixed in the template; `currentMemory` is ignored (the VM gets `memory`).
10. **Found on 3 Dec during the fix test: `switch` asks the guest to shut down once.** A guest that booted seconds earlier ignored it; `switch` stopped after 300 s with the VM untouched and still running. Safe, but slow to find out. Not fixed.

### `move/golden_merge`

Matches the guide. Fails closed on any error. A NIC or disk present in OpenNebula but absent from the saved XML stops the boot, which is the safe direction. Two things the guide does not say: it also removes any per-VM DAC label from the saved XML, so a VM that carried the keep-as-qemu label runs as the host default user after its move; and XML comments in the saved definition are not kept in the deployment file.

### `move/deploy-golden-merge.patch`

If `golden_merge` is missing or not executable, `deploy` carries on with OpenNebula's own XML. That is intended for ordinary VMs, and the guard emulator covers moved ones. A stranger who skips the guard (by writing templates by hand) has no protection.

### `move/keep_qemu.py`

Matches the guide. Refuses TPM VMs by looking for the text `<tpm ` and replaces any existing DAC label. Works on text, not parsed XML, which is adequate for `virsh dumpxml` output.

### `move/move-vm.sh`

Matches the terminal output in the guide. Findings: it runs `prep` and `switch` back to back, so there is no pause to review `prep`; the datastore ids are constants in the file; guests are reached with host-key checking off; `set -u` only, so a failing check command inside a pipeline is not noticed. The background ping is stopped by pattern match on its command line.

### `checks/xcheck.py`, `checks/gcheck.sh`, `checks/svc.sh`, `checks/sweep.sh`

`xcheck.py` compares flattened element lists; a duplicated element on one side only is caught by the length test, not named. `gcheck.sh` prints `UNREACHABLE` on SSH failure and the wrapper checks for it. `sweep.sh` only looks at container ports published on `0.0.0.0` and speaks HTTP to every port, so a non-HTTP service that waits for the client to speak first is reported as "no answer".

### `host/ng-vm`

Findings:

1. **Fixed 3 Dec. The shutdown retry did nothing.** Line 133 is meant to ask every remaining VM to shut down again every 21 s when stopping through libvirt. The `sed` replacement held a byte 0x01 where `\1` was intended, so the loop received that byte in place of each VM id and `virsh shutdown` failed silently. A guest that ignored the first request was never asked again and was powered off hard after `STOP_WAIT`. Present on the Site B host from 29 Nov to 3 Dec; the Site A revision does not have the line. Not exercised by the reboot proof, where the ordered-reboot script had already stopped every guest.
2. **Local start skips OpenNebula's drivers.** Correct for this estate (`dummy` networks, link-registered images); wrong for any other network driver. Documented in the README.
3. **Local mode is detected by the absence of `/usr/bin/onevm`.**
4. **The boot order file was tested on one throwaway VM only**, never in a real host boot. Without the file the code path is the 29 Nov name-order loop.
5. On a front-end, `start` waits up to 420 s for OpenNebula to notice that a VM died with the host, then gives up. Tested in a sandbox with the front-end running; not after a cold boot of the front-end.
6. `stop-all-one` powers VMs off hard after `STOP_WAIT`. That is deliberate (the host is going down), but it is a default a stranger should know.

### `host/ng-one-vms.service`, `host/site-a/ng-one-vms-stop.service`

Match the guide. Never `systemctl restart` either unit: the stop action powers every OpenNebula-run VM off.

### `host/hyp-ordered-reboot.sh`

Matches the guide. Refuses to start if a running guest is in no group; on a timeout it starts the stopped guests again and does not reboot. It sends one shutdown request per guest and does not repeat it, so a guest that is still booting runs into the 240 s timeout and aborts the run. It ends in `systemctl reboot` with no confirmation; use `--dry-run` first.

### `host/site-a/staged-start.sh`

The first group gets one start attempt per VM and its result is not re-checked; the second group gets three attempts and a running check. A first-group VM whose OpenNebula record does not clear within `ng-vm`'s 420 s wait is logged `NOT STARTED` and left off.

### `sunstone/sunstone-allowlist.py`

Does what the guide says. Findings: it trusts DNS for the router name, so whoever controls that name's answer can put an address on the list (the login page is still in front); the list is read with one request of 100 items; missing credential files end in a traceback; IPv4 is forced for every lookup because the host it ran on has no IPv6 route.

### `tests/tunnel-drop.sh`

Restores the path itself after `CUT` seconds. It has no trap: if it is killed, the three rules stay. The guide's Q82 says a second independent timer was used for that; the timer is not in the script, it was started by hand beside it.

## 5. Fixes installed on 3 December 2026

Both were tested in the nested sandbox first, then installed with a backup beside each file. No production VM was touched; every qemu process on the Site B host kept its process id.

| File | Change | Test |
|---|---|---|
| `host/ng-vm` (Site B host) | one byte on line 133: 0x01 replaced by `\1` | Sandbox host in local mode, one VM started and asked to stop 3 s later. File as it was: one request, then "hard power-off" after the 75 s limit set for the test. Fixed file: all four sandbox VMs off in 22 s, no hard power-off. On the Site B host the expression was run read-only against the live VM list: before, three 0x01 bytes; after, three VM ids |
| `move/one_move.py` (front-end) | `rollback` stops when OpenNebula gives no state; `switch` fails if not `RUNNING` after 120 s and warns if the readiness check never passes; a clear message for a missing `IMG_DS` or `SYS_DS` | Missing variable: one-line message. Rollback against a VM id that does not exist: "OpenNebula did not answer ... nothing changed", domain list and file owners unchanged. Real rollback of the sandbox VM with UEFI and a TPM: 10.3 s. Moved again with a readiness check that always fails: the warning appeared, VM running under OpenNebula, TPM kept |

Not covered by a test: the new branch in `switch` for a VM that is neither `RUNNING` nor failed after 120 s.

A side effect seen in the sandbox: its four test VMs carry OpenNebula's `AUTOSTART`, and the autostart hooks started them again within a minute of each stop. That is the race the guide warns about. No production VM has `AUTOSTART`.

## 6. Corrections the guide needs

1. **Q65 states a remedy the scripts do not deliver.** "Ask again every 20 s until the domain is off": until 3 Dec the only script that tried was `ng-vm`, and its retry did nothing. It is fixed now for `stop-all-one`. `hyp-ordered-reboot.sh` and `one_move.py switch` still ask once. Q65 should say which scripts repeat the request and which do not.
2. **A host path appears in the terminal excerpt of Step 6:** the line "disk chain unchanged ... disk still at /mnt/..." shows the real directory layout of a host's image store. The guide's own note says paths are replaced.
3. **The `ng-one-vms.service` excerpt has lines removed without the `[...]` mark** the guide promises: the `Documentation=` line and two comment lines, and the end of `Description=`.
4. **"A five-line block":** the diff header quoted is `67a68,73`, six lines. The sixth is a blank line. Say "five lines and a blank line", or show the blank line.
5. **"What identical is checked against" says "disks and filesystems".** `gcheck.sh` records each disk's bus path and size and the root filesystem's UUID, not every filesystem.
6. **The boot order file is not in the guide.** If the published `ng-vm` is the 30 Nov revision, the guide should say in two sentences that an order file exists and that it has been tested on a throwaway VM only. The guide's "started its 16 production VMs by itself in 16 s" was the name-order version.

Smaller points, no change needed unless the section is edited anyway: the guide lists the tooling without the wrapper, `svc.sh` and `sweep.sh`, which it later relies on; `golden_merge` also drops a per-VM DAC label, which the guide does not mention.

## 7. Checks run on this folder

Commands and output are in the hand-over message and can be re-run:

- `python -m py_compile` on the five Python files: pass.
- `bash -n` on the eight shell files: pass.
- shellcheck 0.11.0: no errors. Warnings and notes only (unquoted variables throughout; `ls | grep` in `ng-vm`; an array-versus-string warning in `hyp-ordered-reboot.sh` that is a false positive across two scopes).
- Search for 49 private terms (site, host, VM, people and product names, address ranges, private paths): no hit.
- Scan for control and non-ASCII bytes: none.
