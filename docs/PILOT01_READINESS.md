# Pilot 01 readiness: privacy and deployment review (status 2026-12-08 ~14:50 CST)

> **Unit roles (owner, 2026-12-08 evening):** the Pi 4 described here is the permanent development and demonstration unit, paired with the founder's personal iPhone. Pilot 01 will be the Pi 5 (`pilot01/pi5-install`). The pilot participant has never paired a phone with either unit. The 12-09 Pi 4 runbook is unchanged.

**Overall: PARTIAL.**
- All source, tests, scripts and procedures are done.
- The live changes (deploy, remote-access lockdown, restart and reboot
  validation) are scheduled for 12-09 after the baseline evidence export, as
  instructed.
- Nothing is blocked.
- This file will be updated with the 12-09 evidence.

Branches (none merged into main):
- `pilot01/live-checkpoint-20261208` (7064b76): the exact live source.
- `privacy/voice-input-off` (17dbf5f): the reviewed branch, **left unchanged**.
- `pilot01/privacy-deploy`: the reviewed work rebased onto the checkpoint, plus
  today's pilot changes. **Deploy commit 21dd093** (code); later commits on this
  branch are docs only.
- `bt-reliability`: the evidence export.

The live pilot Pi has not changed since the 13:57–14:01 containment.

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Preserve and reconcile `notification_cards.py` and the 9 uncommitted lines | **PASS** | Copied from the Pi and SHA-256-verified (`spatial_os.py` 5a24ce9f…, `notification_cards.py` 1ede92da…). The card module is byte-identical to the committed V0.2.1 version on `bt-reliability`/`ui-next`. The 9 lines are the card hook only (diff vs `b12a9db`). Committed as checkpoint 7064b76; the privacy branch is rebased on it, so the deploy keeps the hook. |
| 2 | Secrets and private-data scan; recoverable checkpoint | **PASS** | Counts-only scan of every file committed: API key, token and private-key patterns; emails; phone numbers; Bluetooth addresses; a deny-list built from the phone's Bluetooth name, the Mac's names, the Pi hostname and the account name (values never printed). Only hits: the generic hostname `raspberrypi` (already public in b12a9db), the environment-variable name `OPENWEATHER_API_KEY` (no key in code), the test's fake secret word, and the word "password" in docs. Checkpoint pushed. |
| 3 | Enforce `voice_input_enabled=false`, `presence_enabled=false`, `PYTHONNOUSERSITE=1` | **PARTIAL** (live 12-09) | Code: all three off unless the JSON boolean `true` is set; the environment can only switch them off (19 unit tests plus 4 navigation tests). Drop-in `deploy/privacy/motibeam.service.d/90-privacy.conf` sets `MOTIBEAM_VOICE_INPUT_ENABLED=false`, `MOTIBEAM_PRESENCE_ENABLED=false`, `MOTIBEAM_WEATHER_ENABLED=false` and `PYTHONNOUSERSITE=1`. `deploy_privacy.sh` writes the three config keys as `false`. `device_audit.py` turns each into a PASS/WARN line. Live today: voice is blocked (microphone deauthorized); presence and the user site are still active until the deploy. |
| 4 | Presence off causes no crashes or broken navigation | **PARTIAL** (Pi run 12-09) | `tests/test_presence_off_navigation.py` drives the real `run()` loop headlessly with presence, voice and weather off. All 6 realms get every key with a return home from each. Also covered: 'I' (call Dad), simulated incoming accept and decline, CircleBeam call/menu keys, and a 3,000-key random storm. 4/4 pass on the Mac. It fails if a presence guard is removed (mutation-checked). Mac runs need a font shim (no emoji font); the authoritative run on the Pi, with real fonts, is step 4 of the runbook. UX note: the CircleBeam tile stays visible, and a call attempt shows "Calling…" then times out after 20 s. Code is preserved as instructed. Hiding the tile while presence is off is a render change, left for owner review. |
| 5 | No CircleBeam connection, no wall listener on 5555 | **PARTIAL** (verify 12-09) | With presence off, `presence_node` is never imported and no socket is created (the harness traps `socket.socket`: 0 created). `device_audit.py` now FAILs on any 5555 listener or `:5555` connection while presence is off. Today it correctly reports both as FAIL (the old stray module is still live). |
| 6 | Dedicated pilot configuration example | **PASS** | `deploy/pilot01/notification_beam.pilot01.example.json`: voice, presence and weather `false`; dashboard counts-only; cards `privacy_mode: "title"` (no message body unless the household opts in to `"full"`); quiet hours on, calls bypass. |
| 7 | Disable unnecessary remote control; keep SSH | **PARTIAL** (apply 12-09) | Audit: wayvnc listening on all interfaces (auth on); Raspberry Pi Connect installed but disabled and not running; no other remote-control software. `remote_access.sh apply remote` disables wayvnc and wayvnc-control and masks Pi Connect, with rollback (rehearsed with stubs). SSH untouched (keys work; password login still allowed; turning it off is a recommended later step with owner approval). |
| 8 | Audit dependencies before disabling rpcbind/NFS, CUPS, ModemManager; reversible changes | **PASS** (audit + prepared change) | No NFS mounts or exports and no NFS mount units. The only printer is auto-discovered over the network (`implicitclass`), not configured. No modem hardware and no USB serial. The only reverse dependency is the indirect `motibeam.service` Wants=graphical.target chain (soft). Installed packages that depend on them: desktop extras only (`nfs-common`, printer drivers, `realvnc-vnc-server`, `rpd-*`, `network-manager` optional). Prepared: `remote_access.sh apply unused` plus rollback. **Not applied**: awaiting go-ahead. |
| 9 | External weather off by default | **PARTIAL** (live 12-09) | `weather_enabled` switch (default off) gates both the `wttr.in` and OpenWeather calls. When off, the ticker omits weather and the CircleBeam status. Tests: switch semantics plus no socket and no `requests` call in the navigation harness. The top-right "Weather: --" placeholder is drawn by the render code, which was left untouched. |
| 10 | Keep the microphone hardware restriction | **PASS** | The udev rule `90-motibeam-no-voice-mic.rules` and the deauthorized device are kept. The versioned copy is in `deploy/privacy/`. Audit today: no capture device, no holder. The deploy and rollback scripts never touch it. |
| 11 | Restart and reboot validation (dashboard, auto-reconnect) | **PARTIAL** (scheduled 12-09) | Runbook steps 6–7 (`PRIVACY_VOICE_INPUT.md`): audit, dashboard state updating, a real test text on the wall, link `synced`/ANCS subscribed after the reboot, time to reconnect recorded. Not run yet, to keep the baseline intact. |
| 12 | Transcript cleanup stays dry-run | **PASS** | Script has no journal option; the 12-08 dry run changed nothing (211 / 50 / 1 / 0 lines; journal 211, not touched). No `--apply` without separate authorization. |
| 13 | Reproducible clean install and rollback for more units | **PASS** (procedure) | `CLEAN_INSTALL.md`: pinned OS and package versions; components from git commits into root-owned `/opt`; nothing in home except config and state; `device_audit.py` acceptance gate; rollback table. Deploy and rollback rehearsed in a sandbox (rollback byte-identical). A fresh-unit install has not been performed on hardware yet. |
| 14 | Bluetooth logger-only evaluation kept separate | **PASS** (plan) | Runbook order: baseline → export → deploy → tests → remote lockdown → restart and reboot validation → **then** logger-only stage. The deploy and reboot are annotated as non-measurement windows. `deploy_privacy.sh` refuses to run before the baseline ends and records Bluetooth unit state before and after. |

Constraints respected:
- Pi 5 not touched (its link drops when the pilot's presence goes off; nothing is changed on it).
- No merge into main.
- No V0.3 voice work.
- No deletion.
- No dependency installed. The Mac test stubs `requests` instead.

## Remaining risks

- The navigation test has run on the Mac only; the Pi run is tomorrow.
- The CircleBeam tile stays visible with a dead call flow (UX).
- SSH still accepts passwords.
- `/tmp` is tmpfs, so the wall log is recreated at each boot. Without a fix it
  would come back world-readable (mode 644). Fixed in the drop-in with
  `UMask=0077`; `device_audit.py` now FAILs on a group- or world-readable wall
  log. To be verified after the reboot.
