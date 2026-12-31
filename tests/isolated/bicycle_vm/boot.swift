// Test-only Apple Silicon host. Run from a disposable /private/tmp/ag74.*/vm.
// Requires the com.apple.security.virtualization entitlement, no network adapter.
import Darwin
import Foundation
import Virtualization

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data(("VM: " + message + "\n").utf8))
    exit(2)
}

let work = URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
let sandbox = work.deletingLastPathComponent()
let shared = sandbox.appendingPathComponent("shared", isDirectory: true)
let endpoint = sandbox.appendingPathComponent("docker.sock").path
func file(_ name: String) -> URL { work.appendingPathComponent(name) }

func owned(_ url: URL, directory: Bool) -> Bool {
    var s = stat()
    guard lstat(url.path, &s) == 0, s.st_uid == getuid() else { return false }
    return directory ? (s.st_mode & S_IFMT) == S_IFDIR :
        (s.st_mode & S_IFMT) == S_IFREG && s.st_nlink == 1
}

var owner = stat()
guard getuid() != 0, geteuid() == getuid(), work.lastPathComponent == "vm",
      sandbox.deletingLastPathComponent().path == "/private/tmp",
      sandbox.lastPathComponent.hasPrefix("ag74."), owned(sandbox, directory: true),
      lstat(sandbox.path, &owner) == 0, owner.st_mode & 0o077 == 0,
      owned(work, directory: true), owned(shared, directory: true),
      ["Image", "initrd", "root.img"].allSatisfy({ owned(file($0), directory: false) })
else { fail("Expected an owned private test directory and three regular guest files.") }

umask(0o077)
signal(SIGPIPE, SIG_IGN)
setbuf(stdout, nil)
let loader = VZLinuxBootLoader(kernelURL: file("Image"))
loader.initialRamdiskURL = file("initrd")
loader.commandLine = "root=/dev/vda rw init=/usr/sbin/ag-init console=hvc0 panic=1 quiet ag_epoch=\(Int(Date().timeIntervalSince1970))"
let cfg = VZVirtualMachineConfiguration()
cfg.bootLoader = loader
cfg.cpuCount = 4
cfg.memorySize = 5 * 1024 * 1024 * 1024
cfg.networkDevices = []
cfg.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
serial.attachment = VZFileHandleSerialPortAttachment(fileHandleForReading: .standardInput,
                                                     fileHandleForWriting: .standardOutput)
cfg.serialPorts = [serial]
let disk = try VZDiskImageStorageDeviceAttachment(url: file("root.img"), readOnly: false)
cfg.storageDevices = [VZVirtioBlockDeviceConfiguration(attachment: disk)]
let mount = VZVirtioFileSystemDeviceConfiguration(tag: "shared")
mount.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: shared, readOnly: true))
cfg.directorySharingDevices = [mount]
cfg.socketDevices = [VZVirtioSocketDeviceConfiguration()]
try cfg.validate()

// Never unlink an existing socket. Even cleanup is limited to the inode we bound.
let listener = socket(AF_UNIX, SOCK_STREAM, 0)
var address = sockaddr_un()
address.sun_family = sa_family_t(AF_UNIX)
address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
let name = Array(endpoint.utf8) + [UInt8(0)]
guard listener >= 0, name.count <= MemoryLayout.size(ofValue: address.sun_path)
else { fail("Invalid local socket or path too long.") }
withUnsafeMutableBytes(of: &address.sun_path) { bytes in bytes.copyBytes(from: name) }
let bound = withUnsafePointer(to: &address) { pointer in
    pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
        bind(listener, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
    }
}
var identity = stat()
guard bound == 0, lstat(endpoint, &identity) == 0, identity.st_uid == getuid(),
      identity.st_mode & S_IFMT == S_IFSOCK else { fail("Cannot create private docker.sock.") }
atexit {
    var entry = stat()
    if lstat(endpoint, &entry) == 0 && entry.st_ino == identity.st_ino && entry.st_dev == identity.st_dev {
        unlink(endpoint)
    }
}
guard chmod(endpoint, 0o600) == 0, fcntl(listener, F_SETFL, O_NONBLOCK) == 0,
      listen(listener, 32) == 0 else { fail("Cannot start private Docker listener.") }

// Each direction has independent flow control. EOF on stdin must not drop the
// grader's final stdout. An I/O error stops both workers, without closing
// descriptors until both workers have returned.
func relay(_ from: Int32, _ to: Int32) {
    var buffer = [UInt8](repeating: 0, count: 65536)
    while true {
        let count = read(from, &buffer, buffer.count)
        if count == 0 { shutdown(to, SHUT_WR); return }
        if count < 0 && errno == EINTR { continue }
        guard count > 0 else { break }
        var offset = 0
        while offset < count {
            let sent = buffer.withUnsafeBytes {
                write(to, $0.baseAddress!.advanced(by: offset), count - offset)
            }
            if sent < 0 && errno == EINTR { continue }
            guard sent > 0 else { break }
            offset += sent
        }
        if offset != count { break }
    }
    shutdown(from, SHUT_RDWR)
    shutdown(to, SHUT_RDWR)
}

final class Events: NSObject, VZVirtualMachineDelegate {
    func guestDidStop(_ machine: VZVirtualMachine) { print("STOP"); exit(0) }
    func virtualMachine(_ machine: VZVirtualMachine, didStopWithError error: Error) {
        fail("Guest stopped: \(error)")
    }
}
let events = Events()
let vm = VZVirtualMachine(configuration: cfg)
vm.delegate = events
guard let device = vm.socketDevices.first as? VZVirtioSocketDevice else { fail("No vsock device.") }
let clients = DispatchSource.makeReadSource(fileDescriptor: listener, queue: .main)
var active = 0
clients.setEventHandler {
    let client = accept(listener, nil, nil)
    guard client >= 0 else { return }
    guard active < 16, fcntl(client, F_SETFL, 0) == 0 else { close(client); return }
    active += 1
    device.connect(toPort: 62374) { result in
        guard case .success(let connection) = result,
              connection.fileDescriptor >= 0, fcntl(connection.fileDescriptor, F_SETFL, 0) == 0
        else { close(client); active -= 1; return }
        let guest = connection.fileDescriptor
        let group = DispatchGroup()
        let workers = DispatchQueue.global(qos: .userInitiated)
        workers.async(group: group) { relay(client, guest) }
        workers.async(group: group) { relay(guest, client) }
        group.notify(queue: .main) {
            // Retain the VZ connection, which owns guest, across both transfers.
            connection.close()
            close(client)
            active -= 1
        }
    }
}
signal(SIGINT, SIG_IGN)
let interrupt = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
interrupt.setEventHandler {
    guard vm.canStop else { exit(130) }
    vm.stop { _ in exit(130) }
}
interrupt.resume()
vm.start { result in
    switch result {
    case .failure(let error): fail("Boot failed: \(error)")
    case .success: clients.resume(); print("VZ OK")
    }
}
dispatchMain()
