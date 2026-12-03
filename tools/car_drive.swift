import CoreBluetooth
import Foundation

private let uart = CBUUID(string: "6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
private let rx = CBUUID(string: "6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
private let tx = CBUUID(string: "6E400003-B5A3-F393-E0A9-E50E24DCCA9E")

final class Car: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    let name: String
    let identifier: UUID?
    let directory: URL
    var central: CBCentralManager!
    var found = [UUID: CBPeripheral]()
    var peer: CBPeripheral?
    var writer: CBCharacteristic?
    var reader: CBCharacteristic?
    var phase = "scan"
    var connectionDeadline = Date.distantFuture
    var nextWrite = Date.distantPast
    var responseDeadline = Date.distantFuture
    var lastCommand = "S"
    var pendingCommand = ""
    var pending = false
    var finished = false
    var failing = false
    var failureStopSent = false

    init(name: String, directory: URL) {
        self.name = name
        self.identifier = UUID(uuidString: name)
        self.directory = directory
        super.init()
        central = CBCentralManager(delegate: self, queue: nil, options: [CBCentralManagerOptionShowPowerAlertKey: false])
    }

    func status(_ value: String) {
        try? value.write(to: directory.appendingPathComponent("status"), atomically: true, encoding: .utf8)
        print(value)
        fflush(stdout)
    }

    func fail(_ message: String) {
        if failing { finished = true; return }
        status("error " + message)
        if let peer, let writer, peer.state == .connected {
            failing = true
            responseDeadline = Date().addingTimeInterval(1)
            if !pending {
                failureStopSent = true
                peer.writeValue(Data("S".utf8), for: writer, type: .withResponse)
            }
        } else {
            finished = true
        }
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        guard central.state == .poweredOn else {
            if [.unauthorized, .unsupported, .poweredOff].contains(central.state) { fail("Bluetooth unavailable") }
            return
        }
        guard phase == "scan" else { return }
        central.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: true])
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) {
            guard !self.finished, self.phase == "scan" else { return }
            guard self.found.count == 1, let device = self.found.values.first else {
                self.central.stopScan()
                self.fail("expected one matching car, found \(self.found.count)")
                return
            }
            self.connect(device)
        }
    }

    func connect(_ device: CBPeripheral) {
        central.stopScan()
        phase = "connect"
        connectionDeadline = Date().addingTimeInterval(12)
        peer = device
        device.delegate = self
        central.connect(device)
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        guard phase == "scan" else { return }
        let local = advertisementData[CBAdvertisementDataLocalNameKey] as? String
        if let identifier {
            if peripheral.identifier == identifier { connect(peripheral) }
        } else if local == name || peripheral.name == name {
            found[peripheral.identifier] = peripheral
        }
    }
    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        peripheral.discoverServices([uart])
    }
    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        fail("connection failed")
    }
    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        if !finished { fail("car disconnected") }
    }
    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard error == nil, let service = peripheral.services?.first(where: { $0.uuid == uart }) else {
            fail("UART service missing"); return
        }
        peripheral.discoverCharacteristics([rx, tx], for: service)
    }
    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        guard error == nil, let chars = service.characteristics,
              let writer = chars.first(where: { $0.uuid == rx && $0.properties.contains(.write) }),
              let reader = chars.first(where: { $0.uuid == tx && $0.properties.contains(.read) }) else {
            fail("UART characteristics missing"); return
        }
        self.writer = writer
        self.reader = reader
        phase = "ping"
        write("T")
    }
    func write(_ value: String) {
        guard let peer, let writer, peer.state == .connected else { fail("not connected"); return }
        pending = true
        pendingCommand = value
        responseDeadline = Date().addingTimeInterval(2)
        peer.writeValue(Data(value.utf8), for: writer, type: .withResponse)
    }
    func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic, error: Error?) {
        if failing {
            if failureStopSent {
                finished = true
            } else if let writer, peripheral.state == .connected {
                failureStopSent = true
                responseDeadline = Date().addingTimeInterval(1)
                peripheral.writeValue(Data("S".utf8), for: writer, type: .withResponse)
            } else {
                finished = true
            }
            return
        }
        if error != nil { pending = false; fail("write failed"); return }
        pending = false
        if phase == "ready" && pendingCommand != lastCommand {
            lastCommand = pendingCommand
            status(driveStatus(lastCommand) ?? "stop_written")
        }
        if phase == "ping" || phase == "stop" {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) {
                if let reader = self.reader, !self.finished { peripheral.readValue(for: reader) }
            }
        }
    }
    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard !failing else { return }
        guard error == nil, let data = characteristic.value else { fail("read failed"); return }
        let value = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        if phase == "ping" && value == "OK" {
            phase = "stop"
            write("S")
        } else if phase == "stop" && value == "ACK" {
            phase = "ready"
            lastCommand = "S"
            status("ready")
        } else if Date() < responseDeadline {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) {
                if let reader = self.reader, !self.finished { peripheral.readValue(for: reader) }
            }
        } else { fail("firmware reply timed out") }
    }
    func tick() {
        if failing {
            if Date() >= responseDeadline { finished = true }
            return
        }
        if phase == "connect" && Date() >= connectionDeadline { fail("connection timed out"); return }
        if pending && Date() >= responseDeadline { fail("write timed out"); return }
        if (phase == "ping" || phase == "stop") && Date() >= responseDeadline { fail("firmware reply timed out"); return }
        guard phase == "ready", !pending else { return }
        let commandFile = directory.appendingPathComponent("command")
        let attrs = try? FileManager.default.attributesOfItem(atPath: commandFile.path)
        let updated = attrs?[.modificationDate] as? Date ?? .distantPast
        let content = (try? String(contentsOf: commandFile, encoding: .utf8)) ?? "S"
        let requested = content.trimmingCharacters(in: .whitespacesAndNewlines)
        let command = Date().timeIntervalSince(updated) < 1.0 && driveStatus(requested) != nil ? requested : "S"
        guard command != lastCommand || Date() >= nextWrite else { return }
        nextWrite = Date().addingTimeInterval(0.35)
        write(command)
    }
}

func driveStatus(_ command: String) -> String? {
    if command == "S" { return "stop_written" }
    let fields = command.split(separator: ",", omittingEmptySubsequences: false)
    guard fields.count == 2, let power = Int(fields[1]), (1...100).contains(power) else { return nil }
    switch fields[0] {
    case "F": return "forward_written"
    case "B": return "backward_written"
    default: return nil
    }
}

guard CommandLine.arguments.count == 3 else { exit(2) }
let car = Car(name: CommandLine.arguments[1], directory: URL(fileURLWithPath: CommandLine.arguments[2]))
let deadline = Date().addingTimeInterval(35)
while !car.finished {
    RunLoop.current.run(until: Date().addingTimeInterval(0.05))
    if car.phase == "scan" && Date() > deadline { car.fail("scan timed out") }
    car.tick()
}
if let peer = car.peer { car.central.cancelPeripheralConnection(peer) }
exit(1)
