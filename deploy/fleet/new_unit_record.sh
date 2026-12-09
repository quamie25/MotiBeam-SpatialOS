#!/bin/bash
# Create the PRIVATE folder for one pilot unit, outside any git repository.
#   bash deploy/fleet/new_unit_record.sh MB-P003 [PRIVATE_ROOT]
# PRIVATE_ROOT defaults to ~/MotiBeam-private (mode 700). It holds what must
# never go to GitHub: participant contact and address, the unit's password
# hint/vault reference, Wi-Fi notes, consent forms, photos, acceptance output.
set -euo pipefail
id="${1:?unit id, e.g. MB-P003}"
[[ "$id" =~ ^MB-P0(0[1-9]|10)$ ]] || { echo "unit id must be MB-P001 .. MB-P010" >&2; exit 2; }
root="${2:-$HOME/MotiBeam-private}"
case "$(cd "$(dirname "$root")" 2>/dev/null && git rev-parse --show-toplevel 2>/dev/null || true)" in
  "") ;; *) echo "REFUSED: $root is inside a git repository" >&2; exit 1 ;; esac
d="$root/units/$id"
[ -e "$d" ] && { echo "exists: $d (not overwritten)"; exit 0; }
umask 077
mkdir -p "$d"/{acceptance,photos,consent}
chmod 700 "$root" "$root/units" "$d"
host="$(echo "$id" | tr 'A-Z' 'a-z')"
cat > "$d/unit.md" <<R
# $id (PRIVATE - never commit)

| Field | Value |
|---|---|
| Hostname | $host |
| Participant reference | (code only, e.g. P01; names and address in consent/) |
| Password | stored in password manager entry "MotiBeam $id" (never here) |
| SSH key | per-operator key; authorized_keys set by Imager |
| Wi-Fi | bench network only; home network (if any) typed by the owner on site |
| Phone pairing | participant's own phone, supervised window, date: |
| Release tag / wall commit | |
| Beam profile / interface / audible mode | |
| Card serial (last 4) / original card stored at | |

## Acceptance (paste outputs into acceptance/)
- [ ] precheck.sh
- [ ] install_pilot.sh: INSTALL OK
- [ ] pilot_verify --post-reboot: 0 FAIL
- [ ] 24 h evaluation report
- [ ] handover reset + pilot_verify --expect-bonds 0
- [ ] at home: pilot_verify --expect-bonds 1
R
echo "created $d"
