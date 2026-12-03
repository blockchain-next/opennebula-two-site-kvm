#!/bin/bash
# tunnel-drop.sh : runs detached on the Site B host. Cuts the management path to the front-end for CUT seconds
# (ssh from the front-end's address, and monitoring to port 4124), proves the site runs on its own, then restores it.
# Only the host's own INPUT/OUTPUT is touched; forwarded VM traffic (replication, public sites) is not.
CUT=${CUT:-480}; FE=10.99.0.1; TAG=one-tunnel-drop-test; L=/root/one-tools/tunnel-drop.log
say() { echo "[$(date '+%T')] $*" >> $L; }
pids() { ps -eo pid,lstart,args | grep '[q]emu-kvm' | grep -oE '^ *[0-9]+ .{24}|guest=one-[0-9]+' | paste - - | grep -v 'guest=one-65$' | sort; }
restore() { for c in INPUT OUTPUT; do iptables -S $c | grep -- "$TAG" | sed 's/^-A/-D/' | while read r; do iptables $r; done; done; }
: > $L
pids > /root/one-tools/td.pids.before
say "START. production qemu processes: $(wc -l < /root/one-tools/td.pids.before). cut for $CUT s"
iptables -I INPUT 1 -s $FE -p tcp --dport 22 -m comment --comment $TAG -j DROP
iptables -I OUTPUT 1 -p tcp --dport 4124 -m comment --comment $TAG -j DROP
iptables -I OUTPUT 1 -p udp --dport 4124 -m comment --comment $TAG -j DROP
t0=$(date +%s); say "CUT IN PLACE: $(iptables -S | grep -c -- $TAG) rules"
did_stop=0; did_start=0
while :; do
  e=$(( $(date +%s) - t0 )); [ $e -ge $CUT ] && break
  pids > /root/one-tools/td.pids.now
  same=$(grep -Fxf /root/one-tools/td.pids.now /root/one-tools/td.pids.before | wc -l)
  site=$(for u in https://app.example.com https://www.example.com; do curl -s -o /dev/null -m 10 -w '%{http_code} ' $u; done)
  fe=$(timeout 3 bash -c '</dev/tcp/10.10.0.7/4124' 2>/dev/null && echo reachable || echo unreachable)
  say "+${e}s: $same of 16 production VMs on the same process; public sites: $site; front-end 4124: $fe; sv-b: $(/usr/local/sbin/ng-vm state sv-b 2>&1)"
  if [ $did_stop = 0 ] && [ $e -ge 90 ]; then did_stop=1; say "local stop of the test VM, no front-end: ng-vm shutdown sv-b -> rc $(/usr/local/sbin/ng-vm shutdown sv-b >/dev/null 2>&1; echo $?)"; fi
  if [ $did_stop = 1 ] && [ $did_start = 0 ] && [ $e -ge 150 ] && [ "$(/usr/local/sbin/ng-vm state sv-b 2>&1)" != running ]; then did_start=1; s0=$(date +%s)
    /usr/local/sbin/ng-vm start sv-b >> $L 2>&1; rc=$?
    for i in $(seq 1 60); do timeout 2 bash -c '</dev/tcp/10.30.0.20/22' 2>/dev/null && break; sleep 2; done
    say "local start of the test VM, no front-end: rc $rc, guest port 22 back after $(( $(date +%s) - s0 )) s"; fi
  sleep 30
done
restore; say "PATH RESTORED after $(( $(date +%s) - t0 )) s: $(iptables -S | grep -c -- $TAG) test rules left"
pids > /root/one-tools/td.pids.now
say "END. $(grep -Fxf /root/one-tools/td.pids.now /root/one-tools/td.pids.before | wc -l) of 16 production VMs on the same process as at START"
