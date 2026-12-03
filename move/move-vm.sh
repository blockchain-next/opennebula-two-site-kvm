#!/bin/bash
# move-vm.sh <vm> <guest-ip> [ssh-user]: move one running VM on the Site B host under OpenNebula, with before/after evidence.
# Runs on the front-end as root. Everything on the Site B host goes through ssh root@site-b.
# Guest checks are made from the Site B host itself (VIA=host, default) or from this machine (VIA=frontend, for a guest the Site B host
# cannot reach, such as the macvtap VM). GOPT = extra ssh options for the guest login, as seen from where the check runs.
# Stops at the first problem and says what to do. Evidence: /var/lib/one/move/evidence/<vm>/ on site-a.
set -u
V=$1; IP=$2; U=${3:-root}; VIA=${VIA:-host}; GOPT=${GOPT:-}
D=/var/lib/one/move; E=$D/evidence/$V; mkdir -p $E
HOSTN=site-b; RD=/root/one-tools
H="ssh -n -o BatchMode=yes -o ConnectTimeout=15 root@$HOSTN"
export HOST_SSH="ssh -n -o BatchMode=yes root@$HOSTN" IMG_DS=104 SYS_DS=105
[ $VIA = host ] && export WAIT_CMD="timeout 2 bash -c '</dev/tcp/$IP/22' 2>/dev/null"
say() { echo "[$(date +%T)] $*"; }
g() { # g <script> : run a guest check script against the guest, from the chosen vantage point
  if [ $VIA = host ]; then $H "$RD/$1 $U@$IP $GOPT"; else $D/$1 $U@$IP $GOPT; fi; }
up() { if [ $VIA = host ]; then $H "timeout 2 bash -c '</dev/tcp/$IP/22'" 2>/dev/null; else timeout 2 bash -c "</dev/tcp/$IP/22" 2>/dev/null; fi; }
pingbg() { if [ $VIA = host ]; then $H "ping -i 0.5 -W 1 -D -w 600 $IP" > $E/ping.during 2>&1 & else ping -i 0.5 -W 1 -D -w 600 $IP > $E/ping.during 2>&1 & fi; }
pingend() { if [ $VIA = host ]; then $H "pkill -INT -f 'ping -i 0.5 -W 1 -D -w 600 $IP'"; else pkill -INT -f "ping -i 0.5 -W 1 -D -w 600 $IP"; fi; sleep 1; wait 2>/dev/null; }
chain() { $H "for f in \$(cat $RD/$V.disks); do qemu-img info -U --backing-chain \$f | grep -E '^image|^backing file:'; done"; }

[ "$($H "ng-vm how $V")" = libvirt ] && [ "$($H "virsh domstate $V")" = running ] || { say "$V is not a running libvirt VM on $HOSTN; nothing done"; exit 1; }
say "BASELINE $V ($IP), checks from: $VIA"
g gcheck.sh > $E/guest.before; grep -q UNREACHABLE $E/guest.before && { say "cannot ssh to the guest for a baseline; nothing done"; exit 1; }
[ -s $E/guest.before ] || { say "empty guest baseline; nothing done"; exit 1; }
g svc.sh > $E/svc.before; cat $E/svc.before
$H "virsh dumpxml $V" > $E/live.before.xml
$H "virsh domblklist $V --details | awk '\$2==\"disk\"{print \$4}' > $RD/$V.disks; cat $RD/$V.disks" > $E/disks
chain > $E/chain.before
up && say "guest port 22 answers" || { say "guest port 22 does not answer from $VIA; nothing done"; exit 1; }

say "PREP (no downtime)"; $D/one_move.py prep $HOSTN $V || { say "prep failed; VM untouched and still running"; exit 1; }
pingbg
say "SWITCH (downtime starts)"; t0=$(date +%s)
if ! $D/one_move.py switch $HOSTN $V; then say "SWITCH FAILED - run: HOST_SSH='$HOST_SSH' IMG_DS=104 SYS_DS=105 $D/one_move.py rollback $HOSTN $V"; pingend; exit 2; fi
if [ $VIA != host ]; then for i in $(seq 1 180); do up && break; sleep 1; done; fi
t1=$(date +%s); sleep 5; pingend
say "back after $((t1-t0)) s; ping: $(grep 'packets transmitted' $E/ping.during)"

rc=0; DOM=$($H "ng-vm dom $V")
g gcheck.sh > $E/guest.after
if diff $E/guest.before $E/guest.after; then say "GUEST IDENTICAL TO BASELINE"; else say "GUEST DIFFERS"; rc=3; fi
$H "virsh dumpxml $DOM" > $E/live.after.xml
$D/xcheck.py $E/live.before.xml $E/live.after.xml > $E/xcheck.out; xr=$?; cat $E/xcheck.out
# a TPM VM gets persistent_state=yes on purpose (one_move.py adds it so the TPM contents survive a stop); that one line is not a difference
if [ $xr != 0 ]; then if [ -z "$(grep -E '^[+-] ' $E/xcheck.out | grep -v '/domain/devices/tpm/backend \[')" ] && grep -q '^+ /domain/devices/tpm/backend \[persistent_state=yes ' $E/xcheck.out; then say "hardware identical apart from the intended TPM persistent_state flag"; else say "HARDWARE DIFFERS"; rc=3; fi; fi
chain > $E/chain.after
diff $E/chain.before $E/chain.after && say "disk chain unchanged ($(grep -c ^image $E/chain.after) layer(s)), disk still at $(tr '\n' ' ' < $E/disks)" || { say "DISK CHAIN DIFFERS"; rc=3; }
ok=0; for i in $(seq 1 40); do g svc.sh > $E/svc.after; diff -q $E/svc.before $E/svc.after >/dev/null && { ok=1; break; }; sleep 10; done
if [ $ok = 1 ]; then say "services identical to baseline after about $(( (i-1)*10 )) s"; else say "SERVICES DIFFER after 400 s:"; diff $E/svc.before $E/svc.after; rc=4; fi
$H "ps -o user,group,pid,args -C qemu-kvm | grep 'guest=$DOM,' | cut -c1-80"
su - oneadmin -c "onevm list" </dev/null | awk -v n=$V 'NR==1 || $4==n'
[ $rc = 0 ] && say "RESULT $V: MOVED, identical" || say "RESULT $V: MOVED BUT CHECK FAILED (rc=$rc) - decide: HOST_SSH='$HOST_SSH' IMG_DS=104 SYS_DS=105 $D/one_move.py rollback $HOSTN $V"
exit $rc
