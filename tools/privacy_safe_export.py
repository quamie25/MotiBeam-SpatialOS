#!/usr/bin/env python3
"""Privacy-safe engineering evidence export (run on the Pi).

    python3 tools/privacy_safe_export.py [--since EPOCH|'YYYY-MM-DD HH:MM'] [--until ...]
                                         [--deny-file words.txt] [--keep-app-names]

Writes ~/backups/evidence-export-<time>/ (mode 700) with:
  journal_<unit>.txt   Bluetooth / ANCS / bridge / health units, kernel Bluetooth lines,
                       and only systemd start/stop lines of the wall program
  state_<name>.jsonl   reliability state files, field-filtered
  MANIFEST.json        sha256 per file, line and redaction counts, gate result

Never included: voice transcripts (lines dropped and counted), notification
titles/bodies (never logged by the bridge; any key=value or JSON field named
title/subtitle/body/message_text/sender is redacted), Bluetooth addresses
(replaced by stable pseudonyms DEV-1, DEV-2...), app names (pseudonyms APP-1...
unless --keep-app-names). A final gate rescans every output file and deletes
the export if any address, transcript marker or deny-listed word remains.
Read-only with respect to the system: nothing outside the export folder changes.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

STATE = os.path.expanduser("~/.local/state/motibeam")
UNITS = ["ancs4linux-observer", "ancs4linux-advertising", "motibeam-notification-bridge",
         "motibeam-notif-health", "bluetooth", "motibeam-hci-logger", "motibeam-adv-guard"]
MAC = re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{2}[:_-]){5}[0-9a-f]{2}(?![0-9a-f])")
VOICE = re.compile(r"\[Voice:(HEARD|MATCH|NO_MATCH)\]")
APP_KV = re.compile(r"\bapp=(.+?)(?= category=| latency=| id=|$)")
TEXT_KV = re.compile(r"(?i)\b(title|subtitle|body|message_text|sender|caller|contact)=(\"[^\"]*\"|'[^']*'|\S+)")
TEXT_FIELDS = {"title", "subtitle", "body", "message", "message_text", "text", "sender", "caller",
               "contact", "name", "preview"}
PSEUDO_FIELDS = {"device": "DEV", "app": "APP", "addr": "DEV", "address": "DEV"}


class Redactor:
    def __init__(self, keep_apps):
        self.keep_apps = keep_apps
        self.maps = {"DEV": {}, "APP": {}}
        self.counts = {"mac": 0, "app": 0, "text_kv": 0, "voice_lines_dropped": 0, "text_fields": 0}

    def pseudo(self, kind, value):
        m = self.maps[kind]
        key = value.upper().replace("_", ":") if kind == "DEV" else value
        if key not in m:
            m[key] = "%s-%d" % (kind, len(m) + 1)
        return m[key]

    def line(self, s):
        if VOICE.search(s):
            self.counts["voice_lines_dropped"] += 1
            return None

        def mac(mo):
            self.counts["mac"] += 1
            return self.pseudo("DEV", mo.group(0))
        s = MAC.sub(mac, s)
        if not self.keep_apps:
            def app(mo):
                self.counts["app"] += 1
                return "app=" + self.pseudo("APP", mo.group(1).strip())
            s = APP_KV.sub(app, s)

        def tkv(mo):
            self.counts["text_kv"] += 1
            return "%s=<redacted>" % mo.group(1)
        return TEXT_KV.sub(tkv, s)

    def record(self, rec):
        out = {}
        for k, v in rec.items():
            if k in TEXT_FIELDS and isinstance(v, str):
                self.counts["text_fields"] += 1
                continue
            if k in PSEUDO_FIELDS and isinstance(v, str) and v:
                if k == "app" and self.keep_apps:
                    out[k] = v
                else:
                    out[k] = self.pseudo(PSEUDO_FIELDS[k], MAC.search(v).group(0) if MAC.search(v) else v)
                continue
            if isinstance(v, str):
                v = self.line(v) or "<dropped>"
            elif isinstance(v, dict):
                v = self.record(v)
            out[k] = v
        return out


def when(s):
    if s is None:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))


def journal(args, since, until):
    cmd = ["sudo", "-n", "journalctl", "--no-pager", "-o", "short-iso",
           "--since", "@%d" % since, "--until", "@%d" % until] + args
    return subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--out")
    ap.add_argument("--deny-file", help="words that must not appear (one per line, e.g. contact names); never printed")
    ap.add_argument("--keep-app-names", action="store_true")
    a = ap.parse_args()
    since = when(a.since) or float(open(os.path.join(STATE, "eval24_start")).read().split()[0])
    until = when(a.until) or time.time()
    out = a.out or os.path.expanduser("~/backups/evidence-export-%s" % time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, mode=0o700, exist_ok=False)
    os.chmod(out, 0o700)
    R = Redactor(a.keep_app_names)
    manifest = {"since": since, "until": until, "created": time.time(), "files": {}}

    def write(name, lines):
        p = os.path.join(out, name)
        kept = [l for l in (R.line(x) if isinstance(x, str) else x for x in lines) if l is not None]
        with open(p, "w") as f:
            f.write("\n".join(kept) + ("\n" if kept else ""))
        os.chmod(p, 0o600)
        manifest["files"][name] = {"lines": len(kept)}

    for u in UNITS:
        write("journal_%s.txt" % u, journal(["-u", u + ".service"], since, until))
    write("journal_kernel_bluetooth.txt",
          [l for l in journal(["-k"], since, until) if re.search(r"(?i)bluetooth|hci\d|brcm|bcm43", l)])
    # Wall program: systemd lifecycle lines only, never its stdout.
    write("journal_motibeam_lifecycle.txt", journal(["-u", "motibeam.service", "_PID=1"], since, until))

    for name in sorted(os.listdir(STATE)):
        src = os.path.join(STATE, name)
        if name.endswith(".jsonl"):
            recs = []
            for l in open(src, errors="replace"):
                try:
                    r = json.loads(l)
                except Exception:
                    continue
                t = r.get("t")
                if isinstance(t, (int, float)) and not (since <= t <= until):
                    continue
                recs.append(json.dumps(R.record(r), sort_keys=True))
            p = os.path.join(out, "state_" + name)
            with open(p, "w") as f:
                f.write("\n".join(recs) + ("\n" if recs else ""))
            os.chmod(p, 0o600)
            manifest["files"]["state_" + name] = {"lines": len(recs)}
        elif name in ("eval24_start",):
            write("state_" + name, open(src).read().splitlines())

    # ------------------------------------------------------------ gate
    deny = []
    if a.deny_file:
        deny = [w.strip().lower() for w in open(a.deny_file) if len(w.strip()) >= 3]
    problems = 0
    for name in manifest["files"]:
        p = os.path.join(out, name)
        data = open(p, errors="replace").read()
        bad = len(MAC.findall(data)) + len(VOICE.findall(data))
        low = data.lower()
        bad += sum(low.count(w) for w in deny)
        manifest["files"][name]["sha256"] = hashlib.sha256(data.encode()).hexdigest()
        manifest["files"][name]["gate_hits"] = bad
        problems += bad
    manifest["redactions"] = R.counts
    manifest["pseudonyms"] = {k: len(v) for k, v in R.maps.items()}     # counts only, never the mapping
    manifest["gate"] = "PASS" if problems == 0 else "FAIL"
    with open(os.path.join(out, "MANIFEST.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    if problems:
        for name in manifest["files"]:
            os.remove(os.path.join(out, name))
        print("GATE FAIL: %d hits; export files removed, manifest kept at %s" % (problems, out))
        return 1
    print("GATE PASS: %s  files=%d  redactions=%s" % (out, len(manifest["files"]), R.counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
