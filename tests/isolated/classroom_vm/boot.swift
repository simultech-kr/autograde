import Foundation
import Virtualization
let dir = URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory:true)
func file(_ name:String) -> URL { return dir.appendingPathComponent(name) }
let loader = VZLinuxBootLoader(kernelURL: file("Image"))
loader.initialRamdiskURL=file("initrd")
loader.commandLine="console=hvc0 root=/dev/vda rw init=/usr/sbin/ag-init quiet panic=1"
let cfg = VZVirtualMachineConfiguration()
cfg.bootLoader=loader
cfg.cpuCount=8
cfg.memorySize=8*1024*1024*1024
cfg.entropyDevices=[VZVirtioEntropyDeviceConfiguration()]
let sp=VZVirtioConsoleDeviceSerialPortConfiguration()
sp.attachment=VZFileHandleSerialPortAttachment(fileHandleForReading: FileHandle.standardInput,fileHandleForWriting: FileHandle.standardOutput)
cfg.serialPorts=[sp]
// The guest has no network, host directories, or host Docker socket.
cfg.storageDevices=try ["root.img","report.raw","input.tar"].map { name in
 VZVirtioBlockDeviceConfiguration(attachment: try VZDiskImageStorageDeviceAttachment(url:file(name),readOnly:name == "input.tar"))
}
try cfg.validate()
class Events:NSObject,VZVirtualMachineDelegate {
 func guestDidStop(_ virtualMachine: VZVirtualMachine){print("STOP");exit(0)}
 func virtualMachine(_ virtualMachine: VZVirtualMachine, didStopWithError error:Error){print("HALT",error);exit(1)}
}
let vm=VZVirtualMachine(configuration:cfg)
let events=Events()
vm.delegate=events
vm.start{ status in
 switch status {case .failure(let err):print("error",err);exit(2);case .success:print("VZ OK")}
}
dispatchMain()
