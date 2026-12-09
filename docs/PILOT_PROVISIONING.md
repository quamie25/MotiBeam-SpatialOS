# Repeatable unit provisioning (MB-P001 … MB-P010)

The same steps for every pilot unit, from Unit 03 onward.

The repository holds only the procedure, the templates and the reviewed release. Everything that identifies a person or unlocks a unit stays out of GitHub.

## What goes where

| Item | Where | Never |
|---|---|---|
| Release (installer, code, pins) | Git tag, e.g. `p01-rc3` (full commit id in the manifest) | A moving branch at install time |
| Inventory (hardware, release, results, status) | `deploy/fleet/inventory_template.csv` (template, no personal data). The filled copy is private | Names, addresses, phone numbers, MACs, full serials |
| Per-unit private record | `~/MotiBeam-private/units/MB-P0NN/`, created by `deploy/fleet/new_unit_record.sh MB-P0NN` (mode 700, refuses to create inside a git repository) | GitHub, chat, shared drives without encryption |
| Unit password | Password manager entry "MotiBeam MB-P0NN": a new random password per unit | Reused across units; stored in files |
| SSH access | Operator's public key, set by Imager. No shared private keys on units | Password SSH; keys copied between units |
| Bluetooth pairing | Made on the unit itself with the participant's phone, in a supervised window | Copying `/var/lib/bluetooth` between units |
| Wi-Fi | Bench network at install; the home network only if the owner decides, typed on site | Stored in the repository |
| Config | `deploy/pi5/config/notification_beam.pilot.json` from the release; participant opt-ins recorded in the private record | Edited by hand without a release note |

Each unit has its own hostname (`mb-p0NN`), card, password, pairing, config, install record (`/var/lib/motibeam/install-record.json`) and acceptance results. The installer refuses a card with an existing bond or an old first boot, so a card or bond cannot be reused by accident.

## Procedure per unit

1. **Inventory:**
   - give the unit the next free ID;
   - run `bash deploy/fleet/new_unit_record.sh MB-P0NN`;
   - create the password manager entry.
2. **Hardware:** Pi 5 (8 GB), Active Cooler, RTC battery, new A2 card, S330 or another speaker without a microphone, remote, projector. Note the card serial's last 4 characters in the private record.
3. **Flash:** [PILOT01_OPERATOR_RUNBOOK.md](PILOT01_OPERATOR_RUNBOOK.md) §5, with hostname `mb-p0NN`.
4. **Precheck → install → reboot → `pilot_verify --post-reboot`:** runbook §6–9. Paste every output into `acceptance/`.
5. **Bench checks:** runbook §10 (cooler, RTC power cut, sound, display legibility). Photos into `photos/`.
6. **Bench phone test:**
   - use a test phone, not the participant's;
   - isolate any other unit bonded to the same phone;
   - run checklist section E;
   - for the first unit of a release only: the 24 h evaluation.
7. **Handover reset:** `reset_for_handover.sh --apply`, then `pilot_verify --expect-bonds 0`.
8. **Home installation:**
   - the participant pairs their own phone;
   - run `pilot_verify --expect-bonds 1`;
   - complete checklist section G.
9. **Inventory:** update the private copy (status `installed`, release, results).

## Scaling notes

- **One release for all units.** A new release means a new tag, a new manifest and one 24 h bench evaluation, before any unit is updated.
- **Same-phone testing:** one test iPhone bonds to one unit at a time. With several units on the bench, isolate the others (`pi4_bt_isolation.sh` pattern) or use more test phones.
- **Time per unit after the first:** about 1.5 h of hands-on work plus an overnight soak (bench phone test). The 24 h evaluation is per release, not per unit.
- **Not automated yet:** Imager flashing (credentials are typed by a person on purpose) and the home visit.
