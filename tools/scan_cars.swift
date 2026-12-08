import CoreBluetooth
import Foundation

final class Scanner: NSObject, CBCentralManagerDelegate {
    var manager: CBCentralManager!
    var devices = Set<UUID>()
    var done = false
    override init() {
        super.init()
        manager = CBCentralManager(delegate: self, queue: nil, options: [CBCentralManagerOptionShowPowerAlertKey: false])
    }
    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        if central.state == .poweredOn {
            central.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
        } else if [.unauthorized, .unsupported, .poweredOff].contains(central.state) { done = true }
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
while !scanner.done && Date() < deadline { RunLoop.current.run(until: Date().addingTimeInterval(0.1)) }
scanner.manager.stopScan()
