#!/bin/bash
# sweep.sh : inside a guest. For every running container: errors in the last N minutes that suggest a lost database, and
# whether each published TCP port still answers (a container that closed its server but did not exit shows "dead").
M=${1:-8}
for c in $(docker ps --format '{{.Names}}'); do
  e=$(docker logs --since ${M}m $c 2>&1 | grep -ciE 'not primary|NotWritablePrimary|exitHandler|Server closed|ECONNREFUSED|terminating connection|connection terminated|Connection is closed|MongoNetworkError|MongoServerSelection')
  dead=""
  for p in $(docker port $c 2>/dev/null | grep -oE '0\.0\.0\.0:[0-9]+' | cut -d: -f2 | sort -un); do timeout 3 bash -c "exec 3<>/dev/tcp/127.0.0.1/$p && echo -e 'GET / HTTP/1.0\r\n\r\n' >&3 && head -c 1 <&3 | grep -q ." 2>/dev/null || dead="$dead $p"; done
  st=$(docker inspect $c --format '{{.State.StartedAt}}' | cut -c12-19)
  [ "$e" != 0 ] || [ -n "$dead" ] && echo "  $c: db-error lines=$e, ports with no answer:${dead:- none}, started $st UTC"
done
echo "  ($(docker ps -q | wc -l) containers looked at)"
