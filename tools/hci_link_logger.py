#!/usr/bin/env python3
"""Bluetooth LE link-event logger: why did the phone disconnect?

Reads the kernel's HCI monitor channel (what btmon reads) and keeps ONLY
link-layer events, as reason codes and timings:

    LE Connection Complete / Enhanced   status, role, interval, latency, timeout
    LE Connection Update Complete       status, interval, latency, timeout
    Encryption Change                   status, enabled
    Disconnection Complete              status, reason code and name

Every other packet (ACL data, i.e. ANCS notification content, commands, other
events) is discarded unread. No Bluetooth addresses are recorded. Output is
one JSON line per event in ~/.local/state/motibeam/hci_link.jsonl (0600),
rotated at 1 MB; tools/reliability_report.py joins it to bt_disconnected.

Needs CAP_NET_RAW (see deploy/notification-beam/motibeam-hci-logger.service).
Not installed: prepared for after the 24-hour baseline.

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


def parse_monitor(pkt):
    """Monitor frame: opcode(le16) index(le16) len(le16) payload."""
    if len(pkt) < 6:
        return None
    opcode, index, plen = struct.unpack_from("<HHH", pkt)
    if opcode != MON_EVENT_PKT:
        return None
    rec = parse_event(pkt[6:6 + plen])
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
