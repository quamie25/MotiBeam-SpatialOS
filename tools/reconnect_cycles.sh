#!/bin/bash
# Forced reconnect cycles: Pi drops the LE link, iPhone must reconnect and the
# replay must resync. Metadata only. Usage: reconnect_cycles.sh N
N=${1:-5}
MAC=$(bluetoothctl devices Paired | awk '{print $2; exit}')
M=~/.local/state/motibeam/delivery_metrics.jsonl
for i in $(seq 1 "$N"); do
  t0=$(date +%s.%N)
  bluetoothctl disconnect "$MAC" >/dev/null 2>&1
  end=$((SECONDS+300))
  until python3 - "$t0" "$M" <<'PY' || [ $SECONDS -ge $end ]
import json,sys
t0=float(sys.argv[1]); r=[json.loads(l) for l in open(sys.argv[2])]
r=[x for x in r if x["t"]>t0]
sys.exit(0 if any(x["event"]=="sync_complete" for x in r) else 1)
PY
  do sleep 2; done
  python3 - "$t0" "$M" "$i" <<'PY'
import json,sys
t0=float(sys.argv[1]); r=[json.loads(l) for l in open(sys.argv[2]) if json.loads(l)["t"]>t0]
def first(e):
    for x in r:
        if x["event"]==e: return x
c,s,sc=first("bt_connected"),first("ancs_subscribed"),first("sync_complete")
ab=[x for x in r if x["event"]=="sync_aborted"]
print("cycle %s: reconnect %s s, ready(subscribed) %s s, synced %s s, replayed=%s detailed=%s requests=%s failed=%s complete=%s confidence=%s pruned=%s pending=%s aborted=%d" % (
  sys.argv[3], round(c["t"]-t0,1) if c else None, round(s["t"]-t0,1) if s else None,
  round(sc["t"]-t0,1) if sc else None, sc and sc.get("replayed"), sc and sc.get("detailed"),
  sc and (sc.get("requests") or {}).get("sent"), sc and (sc.get("requests") or {}).get("failed"),
  sc and sc.get("complete"), sc and sc.get("confidence"), sc and sc.get("pruned"),
  sc and sc.get("pending"), len(ab)), flush=True)
PY
  sleep 30
done
