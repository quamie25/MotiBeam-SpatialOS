// Over-the-air advertising timing, measured independently from a Mac.
//
//   swift tools/adv_timing_scan.swift [seconds=60] [name="MotiBeam Wall"] [out.jsonl]
//
// Scans with duplicates allowed and keeps only adverts whose local name
// matches. Records the receive time and RSSI of each, nothing else (no
// device identifiers, no other devices). Prints the gaps between adverts:
// with a continuous scan the lower part of the gap distribution is the
// advertising interval (plus the 0-10 ms random delay the spec adds);
// longer gaps are missed packets (multiples of it). macOS may coalesce
// reports, so treat this as a check of the order of magnitude and of phase
// changes (20 ms -> 760 ms), not a microsecond measurement.
// The Pi only advertises while the phone's link is down.
//
// MEASURED LIMIT (2026-12-08, this Mac, Pi advertising at the kernel default):
// CoreBluetooth delivered only one report per 1-6 s for the advert, even as a
// foreground app (--foreground). It therefore CONFIRMS the advert is on air
// (name, RSSI, when it starts and stops) but CANNOT resolve the interval
// (1280 vs 760 ms, nor the 20 ms phase). Interval verification rests on the
// HCI logger (commanded + controller-accepted); a true over-the-air interval
// needs a raw scanner (a second Linux host with btmon, or a BLE sniffer).
import AppKit
import CoreBluetooth
import Foundation

let args = CommandLine.arguments
let seconds = args.count > 1 ? Double(args[1]) ?? 60 : 60
let name = args.count > 2 ? args[2] : "MotiBeam Wall"
let outPath = args.count > 3 && args[3] != "--foreground" ? args[3] : nil

final class Scanner: NSObject, CBCentralManagerDelegate {
    var m: CBCentralManager!
    var times: [Double] = []
    var others = 0
    var out: FileHandle?
    override init() {
        super.init()
        if let p = outPath {
            FileManager.default.createFile(atPath: p, contents: nil, attributes: [.posixPermissions: 0o600])
            out = FileHandle(forWritingAtPath: p)
        }
        m = CBCentralManager(delegate: self, queue: nil)
    }
    func centralManagerDidUpdateState(_ c: CBCentralManager) {
        guard c.state == .poweredOn else {
            FileHandle.standardError.write("Bluetooth state \(c.state.rawValue) (5 = on); check Mac Bluetooth permission\n".data(using: .utf8)!)
            return
        }
        c.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
    }
    func centralManager(_ c: CBCentralManager, didDiscover p: CBPeripheral,
                        advertisementData ad: [String: Any], rssi: NSNumber) {
        guard (ad[CBAdvertisementDataLocalNameKey] as? String) == name else { others += 1; return }
        let t = Date().timeIntervalSince1970
        times.append(t)
        out?.write("{\"t\": \(String(format: "%.4f", t)), \"rssi\": \(rssi)}\n".data(using: .utf8)!)
    }
    func report() {
        print("Bluetooth state at end: \(m.state.rawValue) (5 = on)")
        print("adverts from \"\(name)\": \(times.count) in \(Int(seconds)) s (other adverts seen, not recorded: \(others))")
        guard times.count > 2 else { print("not advertising (or out of range) during the scan"); return }
        let gaps = zip(times.dropFirst(), times).map { ($0 - $1) * 1000 }.sorted()
        func q(_ f: Double) -> Double { gaps[min(gaps.count - 1, Int(Double(gaps.count) * f))] }
        print(String(format: "gap ms: min %.1f  p10 %.1f  median %.1f  p90 %.1f  max %.1f  (n=%d)",
                     gaps.first!, q(0.1), q(0.5), q(0.9), gaps.last!, gaps.count))
    }
}

let auth = ["notDetermined", "restricted", "denied", "allowedAlways"][Int(CBManager.authorization.rawValue)]
FileHandle.standardError.write("Bluetooth permission: \(auth)\n".data(using: .utf8)!)
// A registered (accessory) app, so macOS can show the Bluetooth permission prompt.
let app = NSApplication.shared
app.setActivationPolicy(ProcessInfo.processInfo.environment["SCAN_FOREGROUND"] == nil && !CommandLine.arguments.contains("--foreground") ? .accessory : .regular)
if CommandLine.arguments.contains("--foreground") { app.activate(ignoringOtherApps: true) }
let s = Scanner()
DispatchQueue.main.asyncAfter(deadline: .now() + seconds) {
    s.report()
    exit(0)
}
app.run()
