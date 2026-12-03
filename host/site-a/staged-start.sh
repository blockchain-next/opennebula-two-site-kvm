#!/bin/bash
# staged-start: the first VM boots alone first; the replica VMs follow after a delay,
# one by one, so they do not pile onto the HDD RAID5 while the first VM's ~60 services start. Installed 2026-09-26.
# Replicas here have libvirt autostart DISABLED on purpose - THIS unit is what starts them. Add a new replica to ORDER.
#
# 2026-11-27: same order, same delays, but each VM is started through /usr/local/sbin/ng-vm, which uses
# `virsh` for a plain libvirt VM and OpenNebula for a VM that has been moved under it. BOOT lists the VMs
# that libvirt autostart used to start at boot: a moved one has no libvirt autostart any more, so it is
# started here, first, with no delay (as soon as OpenNebula answers). An unmoved one is left to libvirt.
DELAY=${DELAY:-180}; GAP=${GAP:-15}; L=${L:-/var/log/staged-start.log}; V=/usr/local/sbin/ng-vm
BOOT=${BOOT-"a-vm-2 a-vm-3 a-vm-1 a-vm-4"}
ORDER=${ORDER-"repl-ops-1 repl-mongo repl-postgres repl-redis repl-minio repl-elasticsearch repl-tpm-vm-2 repl-app-core repl-app-partner repl-app-iot"}
log(){ echo "$(date -Is) $*" | tee -a $L; }
[ "${1:-}" = "--check" ] && { for v in $BOOT $ORDER; do h=$($V how $v); [ "$h" = unknown ] && echo "MISSING $v" || echo "ok $v ($h, $($V state $v))"; done; exit 0; }
t0=$(date +%s); fail=0
for v in $BOOT; do
  [ "$($V how $v)" = one ] || continue          # plain libvirt: its own autostart flag handles it, as before
  [ "$($V state $v)" = running ] && { log "$v already running"; continue; }
  $V start $v >>$L 2>&1 && log "$v started (OpenNebula, boot group)" || { log "$v NOT STARTED (OpenNebula, boot group)"; fail=1; }
done
left=$(( DELAY - ( $(date +%s) - t0 ) )); [ $left -gt 0 ] && { log "boot: waiting ${left}s so the first VM starts alone"; sleep $left; }
for v in $ORDER; do
  if [ "$($V state $v 2>/dev/null)" = "running" ]; then log "$v already running"; continue; fi
  for try in 1 2 3; do $V start $v >>$L 2>&1 && { log "$v started ($($V how $v))"; break; }; log "$v start attempt $try failed"; sleep 10; done
  for i in 1 2 3 4 5 6; do [ "$($V state $v 2>/dev/null)" = "running" ] && break; sleep 5; done
  [ "$($V state $v 2>/dev/null)" = "running" ] || { log "$v NOT RUNNING"; fail=1; }
  sleep $GAP
done
[ $fail = 0 ] && log "all replicas running" || { log "SOME VMS FAILED TO START"; exit 1; }
