#!/usr/bin/env python3
# sunstone-allowlist - keeps site-a's current public address in the Cloudflare IP list that guards sunstone.example.com.
# Installed 29 Nov 2026 on site-a, run every minute by sunstone-allowlist.timer.
#
# Why: only the site-a and Site B site addresses may reach Sunstone. When the leased line fails and the backup line takes over,
# site-a's public address changes; without this job everyone at site-a would be locked out until someone edits the list.
# How: site-a's address is taken from two places and both are allowed:
#   1. the router's dynamic-DNS name (the router refreshes it every 10 minutes), and
#   2. the address Cloudflare itself sees for a request from this host (immediate).
# Items whose comment starts with "site-a" belong to this job: missing ones are added, stale ones removed.
# Every other item (Site B, anything added by hand) is never touched. If both lookups fail, nothing is changed.
# Credential: /etc/cloudflared/list-token, a token that can edit account IP lists and nothing else.
# Usage: sunstone-allowlist.py [run|show|add <ip> <comment>|remove <ip>]     Log: journalctl -t sunstone-allowlist
import ipaddress, json, socket, subprocess, sys, urllib.request, urllib.error
BTH = "ROUTER-DDNS-NAME.example.net"
_gai = socket.getaddrinfo   # this host has no IPv6 route to the internet: use IPv4 only
socket.getaddrinfo = lambda host, port, family=0, *a, **k: _gai(host, port, socket.AF_INET, *a, **k)
AID, LID = open("/etc/cloudflared/list-id").read().split()
TOK = open("/etc/cloudflared/list-token").read().strip()
BASE = "https://api.cloudflare.com/client/v4/accounts/%s/rules/lists/%s/items" % (AID, LID)

def log(msg):
    subprocess.run(["logger", "-t", "sunstone-allowlist", "--", msg]); print(msg)
def api(method, body=None, url=BASE):
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try: d = json.load(urllib.request.urlopen(req, timeout=20))
    except urllib.error.HTTPError as x: d = json.load(x)
    if not d.get("success"): raise SystemExit("Cloudflare refused %s: %s" % (method, [(e.get("code"), e.get("message")) for e in d.get("errors") or []]))
    return d["result"]
def items(): return api("GET", url=BASE + "?per_page=100")
def public_ip(s):
    try:
        a = ipaddress.ip_address(s.strip()); return str(a) if a.version == 4 and a.is_global else None
    except ValueError: return None
def current():
    found = {}
    try: found["router name"] = public_ip(socket.gethostbyname(BTH))
    except OSError: found["router name"] = None
    try:
        t = urllib.request.urlopen("https://www.cloudflare.com/cdn-cgi/trace", timeout=10).read().decode()
        found["seen by Cloudflare"] = public_ip([l[3:] for l in t.splitlines() if l.startswith("ip=")][0])
    except Exception: found["seen by Cloudflare"] = None
    return found

cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
if cmd == "show":
    for i in items(): print(i["ip"], "|", i.get("comment"))
elif cmd == "add":
    api("POST", [{"ip": public_ip(sys.argv[2]) or sys.exit("not a public IPv4 address"), "comment": sys.argv[3]}]); log("added by hand: %s (%s)" % (sys.argv[2], sys.argv[3]))
elif cmd == "remove":
    hit = [i for i in items() if i["ip"] == sys.argv[2]]
    if hit: api("DELETE", {"items": [{"id": hit[0]["id"]}]}); log("removed by hand: %s" % sys.argv[2])
    else: print("not on the list:", sys.argv[2])
elif cmd == "run":
    found = current(); want = {v for v in found.values() if v}
    if not want: log("could not learn site-a's public address from either source; list left as it is"); sys.exit(0)
    cur = items(); mine = {i["ip"]: i["id"] for i in cur if (i.get("comment") or "").startswith("site-a")}
    others = {i["ip"] for i in cur} - set(mine)
    add = sorted(want - set(mine) - others); drop = sorted(set(mine) - want)
    if add: api("POST", [{"ip": a, "comment": "site-a site public address (kept current by sunstone-allowlist on site-a)"} for a in add])
    if drop: api("DELETE", {"items": [{"id": mine[d]} for d in drop]})
    if add or drop: log("site-a address changed: added %s, removed %s (router name says %s, Cloudflare sees %s)" % (add or "none", drop or "none", found["router name"], found["seen by Cloudflare"]))
else:
    sys.exit("usage: sunstone-allowlist.py [run|show|add <ip> <comment>|remove <ip>]")
