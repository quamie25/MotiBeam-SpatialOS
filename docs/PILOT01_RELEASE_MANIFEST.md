# Pilot 01 release manifest

**Version:** P01-RC3, 2026-12-08: the integrated release candidate.

**Release:** git tag `p01-rc3` on branch `pilot01/rc3-integrated`. The tag's full commit id is the `--wall-commit`; `git rev-parse p01-rc3^{commit}` prints it. No component below is referenced by branch name.

**Status:**
- Approved for **integration and bench testing**:
  - residential bridge `887a3b4`;
  - accessibility interface `0601b4d`;
  - audible integration `d5600a3`;
  - offline `espeak-ng` on the fresh Pi 5 card, for bench tests only.
- **Not** approved for residential deployment. That needs a separate decision after the bench acceptance and the 24 h evaluation.

**Unchanged rules:** the original 128 GB card is never written; nothing is merged into `main`.

The installer refuses to run unless its checkout is clean and exactly at the commit given as `--wall-commit`. It then re-runs itself from `git archive` of that commit, so every installed file comes from that one commit.

On the unit:
- `/opt/motibeam/VERSION` and `/var/lib/motibeam/install-record.json` record the full commit ids installed.
- `pilot_verify.py --post-reboot` checks them.
- `--no-verify` is refused outside the test sandbox, so a production installation always ends with verification.

## Builds (both from the same release commit)

| Build | Purpose | Install command (after `git checkout p01-rc3`) |
|---|---|---|
| **Bench evaluation** (baseline kept) | Comparable with the Pi 4 24 h baseline | `sudo deploy/pi5/install_pilot.sh --wall-commit $(git rev-parse HEAD) --beam baseline --interface spatial --display native --rtc-battery` |
| **Residential candidate** | Bench acceptance now; the participant's home only after approval | `sudo deploy/pi5/install_pilot.sh --wall-commit $(git rev-parse HEAD) --beam residential --interface accessibility --display native --rtc-battery --with-audible --with-speech` |

The audible mode is `silent` after installation in both builds. `tone` or `generic` is chosen deliberately, and `pilot_verify` accepts them only with `--allow-audible`. `personal` is always FAIL.

## Components (full commit ids)

| Component | Commit | Notes |
|---|---|---|
| Installer, pins, units, rules, pilot config, `pilot_verify`, `precheck`, `device_audit`, wall program, accessibility interface, audible service | the `p01-rc3` release commit | Integration of the three approved commits below, plus RC3 fixes |
| Accessibility interface (approved base of RC3) | `0601b4de2c5191baf9c1367ad7472bf68ece5350` | `ui/` unchanged from ui-next `2fac4fc9e36cebc365ece6e04448bf2228787867` |
| Audible integration (merged) | `d5600a37046f67ffd2e6230ab48f4c5219f40e0a` | From prototype `9599bd2b34fa944ca4da027663848430c4b9f4c1` |
| Notification bridge, residential | `887a3b4fa09f7f713585d62b3a096b05cade6ffb` | Reviewed V0.2.2 `e38811c6cafee09d1758c4c43ab1c86d02ff6457` + counts-only fail-closed |
| Notification bridge, baseline | `5ff110d31d45ee0e47dc162d4ac2dd0ffa089f56` | The Pi 4 24 h baseline build. Defaults to `full` privacy in its own code; the pilot config forces `count`. Bench only |
| ancs4linux | `a428bbd5ad52f1287d02ee9a73fa3d4adc7956cd` + patch from the bridge commit | As on the Pi 4 |
| Evaluation tools | `6c6a46fd61696f8b102d7ef9b5beeb029227efeb` | Evaluation only |
| Offline speech | Debian package `espeak-ng` (version recorded in `MANIFEST.apt`) | Only with `--with-speech`; bench approval only |
| CircleBeam v2 | not included | Off; `pilot_verify` FAILs if enabled |

## RC3 changes on top of the approved commits

- Generic phrases exactly as specified:
  - "Incoming call."
  - "You have a new message." (plural "You have N new messages.")
  - "You have a missed call."
  - "You have a voicemail."
  - "Your phone is disconnected."
  - "Your phone is connected again."
- Reconnection is announced when the bridge completes its replay. The bridge writes no separate "synced" link record, so without this fix "connected again" was never spoken. This was found in the simulation.
- Link-loss timing uses the bridge's timestamp.
- `--no-verify` is refused outside the sandbox.
- `--with-speech` installs `espeak-ng` and requires `--with-audible`.
- Every apt package is confirmed installed with `dpkg-query`.
- A re-run is allowed when the install record exists.
- `deploy/pi5/precheck.sh`: a read-only hardware and card check before installation.
- Navigation test: traps network use instead of socket creation. urllib3 opens a loopback IPv6 probe socket on import, which made 4 tests fail on Raspberry Pi OS.
- `tools/pilot_sim.py`: an end-to-end simulation of the experience. See `docs/PILOT01_EXPERIENCE_REVIEW.md`.
- Fleet foundation:
  - `docs/PILOT_PROVISIONING.md`;
  - `deploy/fleet/` (inventory template, private per-unit record).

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
