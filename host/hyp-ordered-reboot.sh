#!/bin/bash
# hyp-ordered-reboot - gracefully shut guests down in ORDERED GROUPS, then reboot the hypervisor.
# 2026-09-28. Groups are separated by "--": apps first, data tier last.
#   usage: hyp-ordered-reboot.sh [--dry-run] vmA vmB -- vmC -- vmD
# Safety: a guest that does not stop within TIMEOUT aborts the WHOLE run (nothing is destroyed, no reboot);
# 2026-11-27: VM actions go through /usr/local/sbin/ng-vm, so groups may name VMs run by plain libvirt or by OpenNebula.
# guests already stopped are started again so the host is left as it was. Log: /var/log/hyp-ordered-reboot.log
TIMEOUT=${TIMEOUT:-240}; LOG=/var/log/hyp-ordered-reboot.log; DRY=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
log(){ echo "$(date -Is) $*" | tee -a $LOG; }
STOPPED=()
abort(){ log "ABORT: $1 - restarting the ${#STOPPED[@]} guests already stopped, NO reboot"
  for v in "${STOPPED[@]}"; do /usr/local/sbin/ng-vm start "$v" >/dev/null 2>&1 && log "  started $v"; done; exit 1; }
group=()
flush(){ [ ${#group[@]} -eq 0 ] && return
  local run=(); for v in "${group[@]}"; do [ "$(/usr/local/sbin/ng-vm state "$v" 2>/dev/null)" = running ] && run+=("$v"); done
  log "group: ${run[*]:-(none running)}"; [ $DRY = 1 ] && { group=(); return; }
  for v in "${run[@]}"; do /usr/local/sbin/ng-vm shutdown "$v" >/dev/null 2>&1; done
  local t=0; while :; do local left=(); for v in "${run[@]}"; do [ "$(/usr/local/sbin/ng-vm state "$v")" = "shut off" ] || left+=("$v"); done
    [ ${#left[@]} -eq 0 ] && break; [ $t -ge $TIMEOUT ] && { STOPPED+=( $(for v in "${run[@]}"; do [[ " ${left[*]} " == *" $v "* ]] || echo "$v"; done) ); abort "did not stop in ${TIMEOUT}s: ${left[*]}"; }
    sleep 5; t=$((t+5)); done
  STOPPED+=("${run[@]}"); log "  stopped in ${t}s"; group=(); }
# preflight: every running guest must be named in a group (an unlisted guest would be left to libvirt-guests' default)
ALL=" $* "; miss=$(for v in $(/usr/local/sbin/ng-vm running); do [[ "$ALL" == *" $v "* ]] || echo -n "$v "; done)
[ -n "$miss" ] && { log "REFUSED: running guest(s) not in any group: $miss"; exit 2; }
for a in "$@"; do if [ "$a" = -- ]; then flush; else group+=("$a"); fi; done; flush
[ $DRY = 1 ] && { log "dry-run: preflight ok, would reboot now"; exit 0; }
left=$(/usr/local/sbin/ng-vm running | grep -c .)
[ "$left" -gt 0 ] && abort "$left guest(s) still running that were not in any group: $(/usr/local/sbin/ng-vm running | tr '\n' ' ')"
log "all guests stopped - rebooting hypervisor"; sync; systemctl reboot
