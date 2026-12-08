import CoreBluetooth
import Foundation

private let uart = CBUUID(string: "6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
private let writeUUID = CBUUID(string: "6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
private let notifyUUID = CBUUID(string: "6E400003-B5A3-F393-E0A9-E50E24DCCA9E")

final class Bench: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    let name: String
    let trigger: String
    let keepConnected: Bool
    let speed: Int
    var pendingRead: CBCharacteristic?
    var pulseStarted = false
    var pulseStopped = false
    var stopSent = false
    var waitingForTrigger = false
    var central: CBCentralManager!
    var found = [UUID: CBPeripheral]()
    var peer: CBPeripheral?
    var writer: CBCharacteristic?
    var finished = false
    var passed = false
    var step = 0
    var deadline = Date().addingTimeInterval(37)
    let steps = [("T", "OK"), ("S", "ACK"), ("T", "OK"), ("T", "OK"), ("S", "ACK")]

    init(name: String, trigger: String, keepConnected: Bool, speed: Int) {
        self.name = name
        self.trigger = trigger
        self.keepConnected = keepConnected
        self.speed = speed
        super.init()
        central = CBCentralManager(delegate: self, queue: nil,
                                   options: [CBCentralManagerOptionShowPowerAlertKey: false])
    }

    private func fail(_ message: String) {
        if !finished {
            print(message)
            if pulseStarted, let peer, let writer, peer.state == .connected {
                peer.writeValue(Data("S".utf8), for: writer, type: .withResponse)
            }
            finished = true
        }
    }

    func centralManagerDidUpdateState(_ manager: CBCentralManager) {
        if manager.state == .poweredOn {
            for device in manager.retrieveConnectedPeripherals(withServices: [uart]) where device.name == name {
                found[device.identifier] = device
            }
            manager.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
            DispatchQueue.main.asyncAfter(deadline: .now() + 12) {
                guard !self.finished else { return }
                self.central.stopScan()
                guard self.found.count == 1, let selected = self.found.values.first else {
                    self.fail("Expected one matching cart, found \(self.found.count)")
                    return
                }
                self.peer = selected
                selected.delegate = self
                self.central.connect(selected)
            }
        } else if [.unauthorized, .unsupported, .poweredOff].contains(manager.state) {
            fail("Bluetooth unavailable (\(manager.state.rawValue))")
        }
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        let local = advertisementData[CBAdvertisementDataLocalNameKey] as? String
        guard name == local || name == peripheral.name else { return }
        found[peripheral.identifier] = peripheral
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        print("Bluetooth connected to \(name)")
        peripheral.discoverServices(nil)
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        fail("Connection failed: \(error?.localizedDescription ?? "no details")")
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        if !finished { fail("Cart disconnected: " + (error?.localizedDescription ?? "no details")) }
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        print("Service discovery:", peripheral.services?.map { $0.uuid.uuidString } ?? [], error?.localizedDescription ?? "")
        guard error == nil, let service = peripheral.services?.first(where: { $0.uuid == uart }) else {
            fail("Nordic UART service not found")
            return
        }
        peripheral.discoverCharacteristics([writeUUID, notifyUUID], for: service)
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        print("Characteristics:", service.characteristics?.map { $0.uuid.uuidString } ?? [], error?.localizedDescription ?? "")
        guard error == nil,
              let rx = service.characteristics?.first(where: { $0.uuid == writeUUID && $0.properties.contains(.write) }),
              let tx = service.characteristics?.first(where: { $0.uuid == notifyUUID && $0.properties.contains(.read) }) else {
            fail("Course firmware characteristics not found")
            return
        }
        writer = rx
        pendingRead = tx
        send()
    }

    private func send() {
        guard let peripheral = peer, let rx = writer else { fail("BLE write unavailable"); return }
        print("Sending", steps[step].0)
        deadline = Date().addingTimeInterval(7)
        peripheral.writeValue(Data(steps[step].0.utf8), for: rx, type: .withResponse)
    }

    func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic, error: Error?) {
        guard error == nil else { fail("BLE write failed: " + error!.localizedDescription); return }
        guard !waitingForTrigger && (!pulseStarted || pulseStopped) else { return }
        scheduleRead()
    }

    private func scheduleRead() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
            guard !self.finished, !self.waitingForTrigger,
                  (!self.pulseStarted || self.pulseStopped),
                  let characteristic = self.pendingRead else { return }
            self.peer?.readValue(for: characteristic)
        }
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard !finished && !waitingForTrigger && (!pulseStarted || pulseStopped) else { return }
        guard error == nil, let data = characteristic.value else { fail("Failed reading ESP32 reply"); return }
        let reply = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        guard reply == steps[step].1 else { scheduleRead(); return }
        print(steps[step].0 + " → " + reply)
        step += 1
        if step == steps.count {
            if keepConnected {
                _ = FileManager.default.createFile(atPath: trigger + ".stopped", contents: nil)
                pulseStarted = false
                pulseStopped = false
                stopSent = false
                step = 3
                prepare()
            } else {
                passed = true
                finished = true
            }
        } else if step == 3 && !pulseStarted {
            prepare()
        } else {
            send()
        }
    }

    private func prepare() {
        waitingForTrigger = true
        deadline = Date().addingTimeInterval(keepConnected ? 1800 : 55)
        _ = FileManager.default.createFile(atPath: trigger + ".ready", contents: nil)
        print("READY: connection and stop acknowledged")
    }

    func checkTrigger() {
        let files = FileManager.default
        if !finished && (waitingForTrigger || pulseStarted) && files.fileExists(atPath: trigger + ".stop") {
            try? files.removeItem(atPath: trigger + ".stop")
            if waitingForTrigger {
                try? files.removeItem(atPath: trigger)
                try? files.removeItem(atPath: trigger + ".ready")
                waitingForTrigger = false
                print("Pulse cancelled; verifying stop")
                send()
            } else if pulseStarted {
                stopPulse()
            }
        }
        guard waitingForTrigger, !finished, FileManager.default.fileExists(atPath: trigger),
              let peer, let writer else { return }
        do { try FileManager.default.removeItem(atPath: trigger) } catch { fail(error.localizedDescription); return }
        try? files.removeItem(atPath: trigger + ".ready")
        waitingForTrigger = false
        pulseStarted = true
        deadline = Date().addingTimeInterval(8)
        let command = "F,\(speed)"
        print("Sending \(command) for up to 0.6 seconds")
        peer.writeValue(Data(command.utf8), for: writer, type: .withResponse)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
            self.stopPulse()
        }
    }

    private func stopPulse() {
        guard !finished, !stopSent, let peer, let writer, peer.state == .connected else { return }
        stopSent = true
        print("Sending stop")
        peer.writeValue(Data("S".utf8), for: writer, type: .withResponse)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
            guard !self.finished else { return }
            self.pulseStopped = true
            self.send()
        }
    }
}

let arguments = CommandLine.arguments
guard arguments.count == 3 || arguments.count == 5 else { exit(2) }
let keepConnected = arguments.count == 5
let speed = keepConnected ? Int(arguments[4]) : 30
guard let speed, (1...100).contains(speed), !keepConnected || arguments[3] == "--keep-connected" else { exit(2) }
let bench = Bench(name: arguments[1], trigger: arguments[2], keepConnected: keepConnected, speed: speed)
while Date() < bench.deadline && !bench.finished {
    RunLoop.current.run(until: Date().addingTimeInterval(0.1))
    bench.checkTrigger()
}
if bench.pulseStarted && !bench.passed { RunLoop.current.run(until: Date().addingTimeInterval(0.3)) }
bench.central.stopScan()
if let peer = bench.peer { bench.central.cancelPeripheralConnection(peer) }
if !bench.passed && !bench.finished { print("Timed out waiting for the cart or its reply") }
exit(bench.passed ? 0 : 1)
