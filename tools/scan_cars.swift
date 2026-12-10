import CoreBluetooth
import Foundation

final class Scanner: NSObject, CBCentralManagerDelegate {
    var manager: CBCentralManager!
    var devices = Set<UUID>()
    var status: Int32?
    override init() {
        super.init()
        manager = CBCentralManager(delegate: self, queue: nil, options: [CBCentralManagerOptionShowPowerAlertKey: false])
    }
    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        if central.state == .poweredOn {
            central.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
        } else if central.state == .unauthorized {
            status = 2
        } else if central.state == .poweredOff {
            status = 3
        } else if central.state == .unsupported {
            status = 4
        }
    }
    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        let local = advertisementData[CBAdvertisementDataLocalNameKey] as? String ?? ""
        guard local.lowercased().hasPrefix("neuro_car_") else { return }
        if devices.insert(peripheral.identifier).inserted {
            let data = try? JSONSerialization.data(withJSONObject: ["name": local, "id": peripheral.identifier.uuidString])
            if let data, let json = String(data: data, encoding: .utf8) { print(json); fflush(stdout) }
        }
    }
}
let scanner = Scanner()
let deadline = Date().addingTimeInterval(12)
while scanner.status == nil && Date() < deadline { RunLoop.current.run(until: Date().addingTimeInterval(0.1)) }
if scanner.manager.state == .poweredOn { scanner.manager.stopScan() }
exit(scanner.status ?? 0)
