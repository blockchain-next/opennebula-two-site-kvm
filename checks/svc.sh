#!/bin/bash
# svc.sh <ssh-target> [ssh options...] : print what a guest is serving (containers, listening ports, failed units).
# Run before and after a move and diff the two.
T=$1; shift
ssh -n -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$@" "$T" 'echo "containers: $(sudo -n docker ps --format "{{.Names}}" 2>/dev/null | sort | paste -sd,)"; echo "listening: $(ss -lntH 2>/dev/null | awk "{print \$4}" | sed "s/.*://" | sort -un | paste -sd,)"; echo "unhealthy containers: $(sudo -n docker ps --format "{{.Names}} {{.Status}}" 2>/dev/null | grep -i unhealthy | cut -d" " -f1 | sort | paste -sd,)"; echo "failed units: $(systemctl --failed --no-legend 2>/dev/null | awk "{print \$1}" | paste -sd,)"' 2>&1
