#!/usr/bin/env python3
"""Bluetooth LE link-event logger: why did the phone disconnect?

Reads the kernel's HCI monitor channel (what btmon reads) and keeps ONLY
link-layer events, as reason codes and timings:

    LE Connection Complete / Enhanced   status, role, interval, latency, timeout
    LE Connection Update Complete       status, interval, latency, timeout
    Encryption Change                   status, enabled
    Disconnection Complete              status, reason code and name

and the advertising commands the kernel sends the controller, to verify the
effective advertising interval (not what was requested over D-Bus) and how
long advertising is on:

    LE Set Advertising Parameters (0x2006)       min/max interval, type
    LE Set Extended Advertising Params (0x2036)  min/max interval, type
    LE Set (Extended) Advertising Enable          on/off
    Command Complete / Status for those commands  controller's status code

These are what the host COMMANDED and what the controller ACCEPTED. They are
not an over-the-air measurement; tools/adv_timing_scan.py measures that from
a second device.

Every other packet (ACL data, i.e. ANCS notification content, other commands,
other events) is discarded unread. Advertising data itself is not recorded. No Bluetooth addresses are recorded. Output is
one JSON line per event in ~/.local/state/motibeam/hci_link.jsonl (0600),
rotated at 1 MB; tools/reliability_report.py joins it to bt_disconnected.

Needs CAP_NET_RAW (see deploy/notification-beam/motibeam-hci-logger.service).
Not installed: prepared for after the 24-hour baseline.
CPU: one recv per HCI packet; it runs at Nice=10 and writes only the lines above.

    python3 tools/hci_link_logger.py            # run
    python3 tools/hci_link_logger.py --selftest # parse synthetic packets only
"""
import ctypes
import json
import os
import socket
import struct
import sys
import time

STATE = os.path.expanduser(os.environ.get("MOTIBEAM_STATE", "~/.local/state/motibeam"))
OUT = os.path.join(STATE, "hci_link.jsonl")
MAX_BYTES = 1_000_000

HCI_CHANNEL_MONITOR = 2
HCI_DEV_NONE = 0xFFFF
MON_COMMAND_PKT = 0x0002         # monitor opcode: HCI command packet
MON_EVENT_PKT = 0x0003           # monitor opcode: HCI event packet

REASONS = {
    0x05: "authentication_failure", 0x08: "connection_timeout",
    0x13: "remote_user_terminated", 0x14: "remote_low_resources",
    0x15: "remote_power_off", 0x16: "local_host_terminated",
    0x1A: "unsupported_remote_feature", 0x1F: "unspecified",
    0x22: "ll_response_timeout", 0x28: "instant_passed",
    0x3B: "unacceptable_connection_parameters", 0x3D: "mic_failure",
    0x3E: "failed_to_establish",
}


ADV_OPS = {0x2006: "adv_params", 0x2036: "ext_adv_params",
           0x200A: "adv_enable", 0x2039: "ext_adv_enable"}


def parse_event(evt):
    """HCI event bytes (code, plen, params) -> dict, or None to discard."""
    if len(evt) < 2:
        return None
    code, p = evt[0], evt[2:]
    if code == 0x05 and len(p) >= 4:                       # Disconnection Complete
        status, handle, reason = struct.unpack_from("<BHB", p)
        return {"event": "disconnect", "status": status, "handle": handle & 0x0FFF,
                "reason": reason, "reason_name": REASONS.get(reason, "0x%02x" % reason)}
    if code == 0x08 and len(p) >= 4:                       # Encryption Change
        status, handle, enabled = struct.unpack_from("<BHB", p)
        return {"event": "encryption", "status": status, "handle": handle & 0x0FFF,
                "enabled": enabled}
    if code == 0x0E and len(p) >= 4:                       # Command Complete
        op, status = struct.unpack_from("<HB", p, 1)
        if op in ADV_OPS:
            return {"event": "adv_cmd_result", "cmd": ADV_OPS[op], "status": status,
                    "ok": status == 0}
        return None
    if code == 0x0F and len(p) >= 4:                       # Command Status
        status, _n, op = struct.unpack_from("<BBH", p)
        if op in ADV_OPS and status:
            return {"event": "adv_cmd_result", "cmd": ADV_OPS[op], "status": status, "ok": False}
        return None
    if code == 0x3E and p:                                 # LE Meta
        sub, q = p[0], p[1:]
        if sub in (0x01, 0x0A):                            # (Enhanced) Connection Complete
            status, handle, role = struct.unpack_from("<BHB", q)
            off = 11 if sub == 0x01 else 23                # skip peer type/addr (+ RPAs)
            if len(q) < off + 6:
                return None
            interval, latency, timeout = struct.unpack_from("<HHH", q, off)
            return {"event": "connect", "status": status, "handle": handle & 0x0FFF,
                    "role": "central" if role == 0 else "peripheral",
                    "interval_ms": round(interval * 1.25, 2), "latency": latency,
                    "timeout_ms": timeout * 10}
        if sub == 0x03 and len(q) >= 9:                    # Connection Update Complete
            status, handle, interval, latency, timeout = struct.unpack_from("<BHHHH", q)
            return {"event": "conn_update", "status": status, "handle": handle & 0x0FFF,
                    "interval_ms": round(interval * 1.25, 2), "latency": latency,
                    "timeout_ms": timeout * 10}
    return None


ADV_TYPES = {0: "connectable", 1: "direct_high", 2: "scannable", 3: "nonconnectable",
             4: "direct_low"}


def _adv_interval(rec, lo, hi):
    rec.update(min_slots=lo, max_slots=hi, min_ms=lo * 0.625, max_ms=hi * 0.625)
    return rec


def parse_command(cmd):
    """HCI command bytes (opcode le16, plen, params) -> dict, or None to discard."""
    if len(cmd) < 3:
        return None
    op, p = struct.unpack_from("<H", cmd)[0], cmd[3:]
    if op == 0x2006 and len(p) >= 5:                       # LE Set Advertising Parameters
        lo, hi, typ = struct.unpack_from("<HHB", p)
        return _adv_interval({"event": "adv_params", "ext": False,
                              "adv_type": ADV_TYPES.get(typ, typ)}, lo, hi)
    if op == 0x2036 and len(p) >= 9:                       # LE Set Extended Adv Parameters
        handle, props = struct.unpack_from("<BH", p)
        lo = int.from_bytes(p[3:6], "little")
        hi = int.from_bytes(p[6:9], "little")
        return _adv_interval({"event": "adv_params", "ext": True, "set": handle,
                              "adv_type": "connectable" if props & 1 else "nonconnectable"}, lo, hi)
    if op == 0x200A and len(p) >= 1:                       # LE Set Advertising Enable
        return {"event": "adv_enable", "ext": False, "enabled": p[0]}
    if op == 0x2039 and len(p) >= 1:                       # LE Set Extended Advertising Enable
        return {"event": "adv_enable", "ext": True, "enabled": p[0]}
    return None


def parse_monitor(pkt):
    """Monitor frame: opcode(le16) index(le16) len(le16) payload."""
    if len(pkt) < 6:
        return None
    opcode, index, plen = struct.unpack_from("<HHH", pkt)
    if opcode == MON_EVENT_PKT:
        rec = parse_event(pkt[6:6 + plen])
    elif opcode == MON_COMMAND_PKT:
        rec = parse_command(pkt[6:6 + plen])
    else:
        return None
    if rec is not None:
        rec["hci"] = index
    return rec


def open_monitor():
    s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI)
    # struct sockaddr_hci { sa_family_t family; u16 dev; u16 channel; }
    addr = struct.pack("<HHH", socket.AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_MONITOR)
    libc = ctypes.CDLL(None, use_errno=True)
    buf = ctypes.create_string_buffer(addr)
    if libc.bind(s.fileno(), buf, len(addr)) != 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e) + " (needs CAP_NET_RAW)")
    return s


def write(rec):
    os.makedirs(STATE, exist_ok=True)
    try:
        if os.path.getsize(OUT) > MAX_BYTES:
            os.replace(OUT, OUT + ".1")
    except OSError:
        pass
    fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(rec) + "\n")


def run():
    s = open_monitor()
    write({"t": round(time.time(), 3), "event": "logger_start"})
    while True:
        pkt = s.recv(4096)
        rec = parse_monitor(pkt)
        if rec is not None:
            rec = {"t": round(time.time(), 3), **rec}
            write(rec)
            if rec["event"] == "disconnect":
                print("[hci] disconnect reason=%s" % rec["reason_name"], flush=True)


def selftest():
    def mon(evt):
        return struct.pack("<HHH", MON_EVENT_PKT, 0, len(evt)) + evt
    disc = mon(bytes([0x05, 4, 0x00, 0x40, 0x00, 0x08]))
    enh = bytes([0x0A, 0x00, 0x40, 0x00, 0x01, 0x01]) + bytes(6) + bytes(6) + bytes(6) \
        + struct.pack("<HHHB", 24, 0, 72, 0)
    conn = mon(bytes([0x3E, len(enh)]) + enh)
    acl = struct.pack("<HHH", 0x0005, 0, 8) + b"\x40\x00\x04\x00secret"  # ACL data: dropped
    def cmd(op, params):
        return struct.pack("<HHH", MON_COMMAND_PKT, 0, 3 + len(params)) \
            + struct.pack("<HB", op, len(params)) + params
    # legacy params: 2048 slots (1280 ms) and 244 slots (152.5 ms), peer addr zeroed
    p1280 = cmd(0x2006, struct.pack("<HHBBB", 2048, 2048, 0, 0, 0) + bytes(6) + b"\x07\x00")
    p1525 = cmd(0x2006, struct.pack("<HHBBB", 244, 244, 0, 0, 0) + bytes(6) + b"\x07\x00")
    pext = cmd(0x2036, struct.pack("<BH", 1, 0x13) + (1216).to_bytes(3, "little")
               + (1216).to_bytes(3, "little") + bytes(16))
    en = cmd(0x200A, b"\x01")
    other = cmd(0x0C03, b"")                                     # Reset: dropped
    adv = [parse_monitor(p) for p in (p1280, p1525, pext, en, other)]
    assert adv[0]["min_ms"] == 1280.0 and adv[0]["adv_type"] == "connectable", adv[0]
    assert adv[1]["min_slots"] == 244 and adv[1]["max_ms"] == 152.5, adv[1]
    assert adv[2]["ext"] and adv[2]["min_ms"] == 760.0 and adv[2]["adv_type"] == "connectable"
    assert adv[3] == {"event": "adv_enable", "ext": False, "enabled": 1, "hci": 0}, adv[3]
    assert adv[4] is None
    cc_ok = mon(bytes([0x0E, 4, 1]) + struct.pack("<HB", 0x2006, 0x00))
    cc_bad = mon(bytes([0x0E, 4, 1]) + struct.pack("<HB", 0x2006, 0x12))
    cc_other = mon(bytes([0x0E, 4, 1]) + struct.pack("<HB", 0x0C03, 0x00))   # Reset: dropped
    res = [parse_monitor(p) for p in (cc_ok, cc_bad, cc_other)]
    assert res[0]["cmd"] == "adv_params" and res[0]["ok"], res[0]
    assert res[1]["status"] == 0x12 and not res[1]["ok"], res[1]
    assert res[2] is None
    out = [parse_monitor(p) for p in (disc, conn, acl)]
    assert out[0]["reason_name"] == "connection_timeout", out[0]
    assert out[1]["event"] == "connect" and out[1]["interval_ms"] == 30.0 and out[1]["timeout_ms"] == 720
    assert out[1]["role"] == "peripheral"
    assert out[2] is None
    assert "addr" not in json.dumps(out)
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        run()
