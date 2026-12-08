# Pilot 01 release manifest

**Version:** P01-RC2, 2026-12-08, after the independent review of `c907607`.

**Status:**
- Bench installation candidate: approved by the review, pending hardware.
- Residential candidate: prepared, **not approved**.

**Unchanged rules:** the original 128 GB card is never written; nothing is merged into `main`.

The installer refuses to run unless its checkout is clean and exactly at the commit given as `--wall-commit`. It then re-runs itself from `git archive` of that commit. Every file it installs therefore comes from one of the reviewed commits listed here:
- the installer itself;
- pins, templates, service units, udev and WirePlumber rules;
- the wall code.

On the unit, `/opt/motibeam/VERSION` and `/var/lib/motibeam/install-record.json` record the full commit ids actually installed. `pilot_verify.py --post-reboot` checks them against the record.

## Builds

| Build | Purpose | Install command (after `git checkout <WALL>`) |
|---|---|---|
| **Bench evaluation** | 24 h Pi 5 evaluation, comparable with the Pi 4 baseline | `sudo deploy/pi5/install_pilot.sh --wall-commit <WALL> --beam baseline --interface spatial --display native [--rtc-battery]` |
| **Residential** (final; needs approval of each item marked *candidate*) | Participant's home | `sudo deploy/pi5/install_pilot.sh --wall-commit <WALL> --beam residential --interface accessibility --display native --rtc-battery [--with-audible]` |

`<WALL>` is the full commit id of the reviewed branch tip:
- `pilot01/pi5-install` for the bench build;
- for the residential build, the integration of the approved candidates. `pilot01/ui-accessibility` and `audible/pilot-integration` each contain `pilot01/pi5-install`; a combined branch is made once both are approved.

## Components (full commit ids)

| Component | Source | Commit | Status |
|---|---|---|---|
| Installer, pins, units, rules, pilot config, `pilot_verify`, `device_audit` | `pilot01/pi5-install` | the release commit (`--wall-commit`) | Reviewed at `c907607`; review fixes in this release |
| Wall program (development dashboard), `spatial_os.py` | `pilot01/pi5-install` | same | Pilot privacy deploy `21dd093` + `MOTIBEAM_AUDIO_DEVICE` |
| **Accessibility interface** (three tiles), `wall_accessibility.py` + `ui/` | `pilot01/ui-accessibility` | branch tip | *Candidate*. `ui/` copied unchanged from `ui-next` `2fac4fc`. `spatial_os.py` untouched |
| Notification bridge, baseline (V0.2.1) | `bt-reliability` | `5ff110d31d45ee0e47dc162d4ac2dd0ffa089f56` | The build in the Pi 4 24 h baseline |
| **Notification bridge, residential** (V0.2.2 + counts-only fail-closed) | `notification/v0.2.2-residential` | `887a3b4fa09f7f713585d62b3a096b05cade6ffb` | *Candidate*: reviewed V0.2.2 `e38811c6cafee09d1758c4c43ab1c86d02ff6457` + one privacy commit |
| ancs4linux | upstream `pzmarzly/ancs4linux` | `a428bbd5ad52f1287d02ee9a73fa3d4adc7956cd` + `deploy/notification-beam/ancs4linux-motibeam.patch` from the bridge commit | As on the Pi 4 |
| ancs4linux Python dependencies | `deploy/pi5/ancs4linux-requirements.txt` | exact versions, as on the Pi 4 | |
| Evaluation tools (`reliability_report.py`, `privacy_safe_export.py`) | `bt-reliability` | `6c6a46fd61696f8b102d7ef9b5beeb029227efeb` | Evaluation only |
| **Audible notifications** (tones, generic phrases) | `audible/pilot-integration` | branch tip | *Candidate*. Prototype `9599bd2b34fa944ca4da027663848430c4b9f4c1` + metrics feed + sandboxed service. Spoken phrases need an offline speech engine (`espeak-ng`), which is **not approved**; without it, tones only |
| CircleBeam v2 signaling | `circlebeam/v2-signaling` | not part of any pilot build | Off; `pilot_verify` FAILs if enabled |
| apt packages | Debian 13 / Raspberry Pi OS | versions recorded in `/opt/motibeam/MANIFEST.apt`; differences from the Pi 4 reference reported | bluez, pipewire, wireplumber held |

## What changed since the reviewed `c907607` (review items)

| # | Review item | Change |
|---|---|---|
| 1 | Privacy defaults | Pilot config `privacy_mode: count` (dashboard already `count`). Residential bridge: built-in default is `count`, any unknown or missing value falls back to `count`, and count cards say "Incoming call / Missed call / Voicemail / New message", for live and recovered cards. `pilot_verify` FAILs unless both keys are explicitly `count`, and checks the dashboard state and wall-card spool on disk for names or text |
| 2 | Accessibility interface | Was **not** integrated (ui-next was prototypes only). Now a separate candidate: `pilot01/ui-accessibility`, selected with `--interface accessibility` |
| 3 | Notification build | `--beam baseline` (5ff110d) or `--beam residential` (887a3b4) is required; `VERSION` lists every full commit id |
| 4 | Installation safety | Reviewed-revision enforcement (clean checkout at the full SHA, re-run from `git archive`); positive fresh-card confirmation (machine identity first booted within 14 days, home directory as freshly flashed, typed `FRESH-xxxx` matching the card serial) in addition to the marker check |
| 5 | Mandatory verification | Microphone, privacy, device isolation, active cooling, temperature, duplicate wall processes: all FAIL-level. `--post-reboot` proves a reboot and no drift |
| 6 | Audible | Separate candidate `audible/pilot-integration`: generic phrases and single-pitch tones only, names refused, microphone never used, service without network or device access |
| 7 | Clock | `docs/PILOT01_CLOCK.md`: official RTC battery + `--rtc-battery`; checks in `pilot_verify` |
| 8 | CircleBeam | Mutation gap closed (revocation racing a handshake); stays off on the pilot |
| 9 | Release management | This manifest and `docs/PILOT01_ACCEPTANCE_CHECKLIST.md` |

## Residual risks

- **Baseline bridge (5ff110d):** its built-in default is `full`. With a corrupt or missing config it would show message text. Mitigations:
  - the installer writes the config;
  - `pilot_verify` FAILs on missing or non-count keys;
  - the residential bridge fixes this in code.

  The baseline build is for the bench evaluation with the founder's phone only.
- Everything device-specific is still unproven on hardware: microphone block on the real S330, systemd start on the Pi 5, pairing, legibility, temperatures.

## Release record (fill in at release)

| Field | Bench | Residential |
|---|---|---|
| `--wall-commit` (full) | | |
| Reviewed by / date | | |
| Card serial ending | | |
| `pilot_verify --post-reboot`: FAIL count | | |
| 24 h evaluation report | | |
