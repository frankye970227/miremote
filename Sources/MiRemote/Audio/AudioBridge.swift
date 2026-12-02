import Foundation
import AVFoundation
import CoreAudio
import AudioToolbox

// 音频输出桥：把 ATVV 解码出的 16kHz Int16 单声道 PCM 实时播放到指定输出设备
// （典型用法：播到 "BlackHole 2ch"，由豆包输入法把它当麦克风识别成文字）。

// MARK: - CoreAudio 设备工具

private enum CoreAudioDevices {

    /// 枚举系统里所有音频设备的 AudioObjectID。
    static func allDeviceIDs() -> [AudioObjectID] {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDevices,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var dataSize: UInt32 = 0
        var status = AudioObjectGetPropertyDataSize(
            AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &dataSize
        )
        guard status == noErr, dataSize > 0 else { return [] }

        let count = Int(dataSize) / MemoryLayout<AudioObjectID>.size
        var ids = [AudioObjectID](repeating: 0, count: count)
        status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &dataSize, &ids
        )
        guard status == noErr else { return [] }
        return ids
    }

    /// 该设备是否有输出流（>0 个输出通道）。
    static func hasOutputStreams(_ deviceID: AudioObjectID) -> Bool {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyStreamConfiguration,
            mScope: kAudioDevicePropertyScopeOutput,
            mElement: kAudioObjectPropertyElementMain
        )
        var dataSize: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(deviceID, &address, 0, nil, &dataSize) == noErr,
              dataSize > 0 else { return false }

        let bufferList = UnsafeMutablePointer<AudioBufferList>.allocate(
            capacity: Int(dataSize) / MemoryLayout<AudioBufferList>.stride + 1
        )
        defer { bufferList.deallocate() }
        guard AudioObjectGetPropertyData(deviceID, &address, 0, nil, &dataSize, bufferList) == noErr
        else { return false }

        let buffers = UnsafeMutableAudioBufferListPointer(bufferList)
        var channels: UInt32 = 0
        for buffer in buffers { channels += buffer.mNumberChannels }
        return channels > 0
    }

    /// 设备名（kAudioObjectPropertyName）。
    static func name(of deviceID: AudioObjectID) -> String? {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioObjectPropertyName,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var name: CFString? = nil
        var dataSize = UInt32(MemoryLayout<CFString?>.size)
        let status = withUnsafeMutablePointer(to: &name) { ptr -> OSStatus in
            AudioObjectGetPropertyData(deviceID, &address, 0, nil, &dataSize, ptr)
        }
        guard status == noErr, let cf = name else { return nil }
        return cf as String
    }

    /// 所有带输出流的设备名。
    static func outputDeviceNames() -> [String] {
        allDeviceIDs()
            .filter { hasOutputStreams($0) }
            .compactMap { name(of: $0) }
    }

    /// 按名字前缀匹配第一个有输出流的设备。
    static func findOutputDevice(namePrefix: String) -> AudioObjectID? {
        for id in allDeviceIDs() where hasOutputStreams(id) {
            if let n = name(of: id), n.hasPrefix(namePrefix) {
                return id
            }
        }
        return nil
    }
}

// MARK: - 线程安全环形缓冲（单生产者/单消费者，Float 样本）

// C1：被音频 render 回调（@Sendable 闭包）捕获，内部所有可变状态由 NSLock 保护，
// 故标注 @unchecked Sendable —— 由锁而非编译器保证并发安全。
private final class RingBuffer: @unchecked Sendable {
    private var storage: [Float]
    private let capacity: Int
    private var readIndex = 0
    private var writeIndex = 0
    private var fillCount = 0
    private let lock = NSLock()

    init(capacity: Int) {
        self.capacity = capacity
        self.storage = [Float](repeating: 0, count: capacity)
    }

    /// 写入样本，缓冲满则丢弃最旧的（保证实时性，宁可丢老数据不阻塞）。
    func write(_ samples: [Float]) {
        lock.lock()
        defer { lock.unlock() }
        for s in samples {
            storage[writeIndex] = s
            writeIndex = (writeIndex + 1) % capacity
            if fillCount == capacity {
                // 满了：覆盖，读指针跟进
                readIndex = (readIndex + 1) % capacity
            } else {
                fillCount += 1
            }
        }
    }

    /// 读取 count 个样本到 dst；不足部分补零（欠载不崩溃）。返回实际读到的有效样本数。
    @discardableResult
    func read(into dst: UnsafeMutablePointer<Float>, count: Int) -> Int {
        lock.lock()
        defer { lock.unlock() }
        let available = min(count, fillCount)
        for i in 0..<available {
            dst[i] = storage[readIndex]
            readIndex = (readIndex + 1) % capacity
        }
        fillCount -= available
        if available < count {
            for i in available..<count { dst[i] = 0 }
        }
        return available
    }

    var count: Int {
        lock.lock()
        defer { lock.unlock() }
        return fillCount
    }

    func clear() {
        lock.lock()
        defer { lock.unlock() }
        readIndex = 0
        writeIndex = 0
        fillCount = 0
    }
}

// MARK: - AudioBridge

/// 把 16kHz Int16 单声道 PCM 实时播放到指定输出设备。
///
/// C1：start/stop 的状态迁移在 @Sendable 闭包里捕获 self，可变状态统一由串行 stateQueue
/// 串起来（render 回调只碰 ring），因此标注 @unchecked Sendable —— 由 stateQueue 保证隔离。
final class AudioBridge: PCMSink, @unchecked Sendable {
    private let deviceName: String?
    private var outputUnit: AudioUnit?
    private var boundDeviceID: AudioDeviceID?
    private let ring = RingBuffer(capacity: 16000 * 4)
    private var sourceSampleRate: Double = 16000
    private var isRunning = false

    private let stateQueue = DispatchQueue(label: "com.miremote.audiobridge.state")
    private let workQueue = DispatchQueue(label: "com.miremote.audiobridge.work", qos: .userInitiated)
    /// 排空旧会话期间若有新的 start，旧停机任务不得关闭新的输出。
    private var generation = 0

    /// nil 仅供 CLI 显式试听；指定设备缺失时绝不回退到系统扬声器。
    init(deviceName: String?) {
        self.deviceName = deviceName
    }

    deinit {
        if let unit = outputUnit {
            AudioOutputUnitStop(unit)
            AudioUnitUninitialize(unit)
            AudioComponentInstanceDispose(unit)
        }
    }

    func streamStarted(sampleRate: Double) {
        stateQueue.async { [self] in
            _ = startStreamLocked(sampleRate: sampleRate)
        }
    }

    func startStreamIfAvailable(sampleRate: Double) -> Bool {
        stateQueue.sync { startStreamLocked(sampleRate: sampleRate) }
    }

    static func outputDeviceAvailable(named prefix: String?) -> Bool {
        guard let prefix else { return true }
        return CoreAudioDevices.findOutputDevice(namePrefix: prefix) != nil
    }

    private func startStreamLocked(sampleRate: Double) -> Bool {
        generation += 1
        if let unit = outputUnit, sourceSampleRate == sampleRate,
           outputMatchesTarget(unit), outputIsRunning(unit) {
            if !isRunning { ring.clear() }
            isRunning = true
            return true
        }
        stopOutputLocked()
        sourceSampleRate = sampleRate
        do {
            try startOutput()
            isRunning = true
            return true
        } catch {
            stopOutputLocked()
            NSLog("[AudioBridge] 启动失败，未向任何其他设备发送音频: \(error)")
            return false
        }
    }

    func write(_ samples: [Int16]) {
        _ = writeIfAvailable(samples)
    }

    /// 返回值供会话层对称结束识别与恢复麦克风；false 表示本批样本未送入输出缓冲。
    @discardableResult
    func writeIfAvailable(_ samples: [Int16]) -> Bool {
        let floats = samples.map { Float($0) / 32768.0 }
        return stateQueue.sync {
            guard isRunning, let unit = outputUnit else { return false }
            // 独立 AUHAL 不跟随系统默认设备；仍在供帧前核对路由和运行态，
            // 设备丢失或异常换路时清空缓冲并停机，不能继续播往其他设备。
            guard outputMatchesTarget(unit), outputIsRunning(unit) else {
                NSLog("[AudioBridge] 固定输出路由失效，停止供帧")
                stopOutputLocked()
                return false
            }
            ring.write(floats)
            return true
        }
    }

    func streamStopped() {
        stateQueue.async { [self] in
            guard isRunning else { return }
            isRunning = false
            generation += 1
            let gen = generation
            workQueue.async { [self] in
                if ring.count > 0 {
                    let deadline = Date().addingTimeInterval(2.0)
                    while ring.count > 0 && Date() < deadline {
                        Thread.sleep(forTimeInterval: 0.02)
                    }
                    Thread.sleep(forTimeInterval: 0.2)
                }
                stateQueue.async { [self] in
                    guard gen == generation else { return }
                    stopOutputLocked()
                }
            }
        }
    }

    /// 必须在 stateQueue 上调用；停机后才能释放 render callback 使用的 ring。
    private func stopOutputLocked() {
        isRunning = false
        ring.clear()
        if let unit = outputUnit {
            AudioOutputUnitStop(unit)
            AudioUnitUninitialize(unit)
            AudioComponentInstanceDispose(unit)
        }
        outputUnit = nil
        boundDeviceID = nil
    }

    private func outputMatchesTarget(_ unit: AudioUnit) -> Bool {
        guard let expected = boundDeviceID else { return false }
        var actual = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        return AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
                                    kAudioUnitScope_Global, 0, &actual, &size) == noErr
            && actual == expected
    }

    private func outputIsRunning(_ unit: AudioUnit) -> Bool {
        var running = UInt32(0)
        var size = UInt32(MemoryLayout<UInt32>.size)
        return AudioUnitGetProperty(unit, kAudioOutputUnitProperty_IsRunning,
                                    kAudioUnitScope_Global, 0, &running, &size) == noErr
            && running != 0
    }

    private func startOutput() throws {
        let target: AudioDeviceID
        if let name = deviceName {
            guard let found = CoreAudioDevices.findOutputDevice(namePrefix: name) else {
                throw NSError(domain: "AudioBridge", code: -3,
                              userInfo: [NSLocalizedDescriptionKey: "未找到指定输出设备 \(name)，不会回退到扬声器"])
            }
            target = found
        } else {
            var address = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice,
                                                    mScope: kAudioObjectPropertyScopeGlobal,
                                                    mElement: kAudioObjectPropertyElementMain)
            var found = AudioDeviceID(0)
            var size = UInt32(MemoryLayout<AudioDeviceID>.size)
            try check(AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject),
                                                 &address, 0, nil, &size, &found), "读取 CLI 试听设备")
            guard found != 0 else { throw NSError(domain: "AudioBridge", code: -3) }
            target = found
        }

        // AVAudioEngine 的 I/O 节点会在默认输入变化后重绑系统扬声器。
        // 使用独立 HALOutput，当前设备仅绑定一次；不访问硬件麦克风。
        var description = AudioComponentDescription(componentType: kAudioUnitType_Output,
                                                     componentSubType: kAudioUnitSubType_HALOutput,
                                                     componentManufacturer: kAudioUnitManufacturer_Apple,
                                                     componentFlags: 0, componentFlagsMask: 0)
        guard let component = AudioComponentFindNext(nil, &description) else {
            throw NSError(domain: "AudioBridge", code: -2,
                          userInfo: [NSLocalizedDescriptionKey: "系统 HALOutput 不可用"])
        }
        var created: AudioUnit?
        try check(AudioComponentInstanceNew(component, &created), "创建 HALOutput")
        guard let unit = created else { throw NSError(domain: "AudioBridge", code: -2) }
        var ready = false
        defer {
            if !ready {
                AudioOutputUnitStop(unit)
                AudioUnitUninitialize(unit)
                AudioComponentInstanceDispose(unit)
                boundDeviceID = nil
            }
        }
        var enabled = UInt32(0)
        try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_EnableIO,
                                       kAudioUnitScope_Input, 1, &enabled, 4), "关闭硬件输入")
        enabled = 1
        try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_EnableIO,
                                       kAudioUnitScope_Output, 0, &enabled, 4), "开启固定输出")
        var selected = target
        try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
                                       kAudioUnitScope_Global, 0, &selected,
                                       UInt32(MemoryLayout<AudioDeviceID>.size)), "绑定固定输出")
        boundDeviceID = target
        guard outputMatchesTarget(unit) else {
            throw NSError(domain: "AudioBridge", code: -4,
                          userInfo: [NSLocalizedDescriptionKey: "输出设备绑定未生效"])
        }

        // AUHAL 输出端负责 16k 单声道到设备格式的转换；不更改设备自身采样率。
        var format = AudioStreamBasicDescription(mSampleRate: sourceSampleRate,
                                                 mFormatID: kAudioFormatLinearPCM,
                                                 mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked | kAudioFormatFlagIsNonInterleaved,
                                                 mBytesPerPacket: 4, mFramesPerPacket: 1,
                                                 mBytesPerFrame: 4, mChannelsPerFrame: 1,
                                                 mBitsPerChannel: 32, mReserved: 0)
        try check(AudioUnitSetProperty(unit, kAudioUnitProperty_StreamFormat,
                                       kAudioUnitScope_Input, 0, &format,
                                       UInt32(MemoryLayout<AudioStreamBasicDescription>.size)), "设置输出客户端格式")
        var callback = AURenderCallbackStruct(inputProc: { context, flags, _, _, frames, buffers in
            guard let buffers else { return noErr }
            let ring = Unmanaged<RingBuffer>.fromOpaque(context).takeUnretainedValue()
            let list = UnsafeMutableAudioBufferListPointer(buffers)
            // 客户端格式固定 mono float；额外缓冲防御性归零，避免读出未初始化数据。
            for buffer in list {
                if let data = buffer.mData { memset(data, 0, Int(buffer.mDataByteSize)) }
            }
            guard let first = list.first, let data = first.mData,
                  first.mDataByteSize >= frames * 4 else { return noErr }
            let read = ring.read(into: data.assumingMemoryBound(to: Float.self), count: Int(frames))
            if read == 0 { flags.pointee.insert(.unitRenderAction_OutputIsSilence) }
            return noErr
        }, inputProcRefCon: Unmanaged.passUnretained(ring).toOpaque())
        try check(AudioUnitSetProperty(unit, kAudioUnitProperty_SetRenderCallback,
                                       kAudioUnitScope_Input, 0, &callback,
                                       UInt32(MemoryLayout<AURenderCallbackStruct>.size)), "设置输出回调")
        try check(AudioUnitInitialize(unit), "初始化固定输出")
        try check(AudioOutputUnitStart(unit), "启动固定输出")
        guard outputMatchesTarget(unit), outputIsRunning(unit) else {
            throw NSError(domain: "AudioBridge", code: -4,
                          userInfo: [NSLocalizedDescriptionKey: "启动后的输出设备与目标不符"])
        }
        outputUnit = unit
        ready = true
        NSLog("[AudioBridge] 固定输出就绪: \(CoreAudioDevices.name(of: target) ?? String(target)) (device=\(target))，硬件输入关闭")
    }

    private func check(_ status: OSStatus, _ operation: String) throws {
        guard status == noErr else {
            throw NSError(domain: "AudioBridge", code: Int(status),
                          userInfo: [NSLocalizedDescriptionKey: "\(operation)失败 (\(status))"])
        }
    }

    static func listOutputDevices() -> [String] {
        CoreAudioDevices.outputDeviceNames()
    }
}

// MARK: - WAVSink（调试用）

/// 把整段流写成 16-bit 单声道 WAV 文件（streamStopped 时落盘）。
final class WAVSink: PCMSink {
    private let url: URL
    private var sampleRate: Double = 16000
    private var samples: [Int16] = []
    private let lock = NSLock()

    init(url: URL) {
        self.url = url
    }

    func streamStarted(sampleRate: Double) {
        lock.lock()
        defer { lock.unlock() }
        self.sampleRate = sampleRate
        samples.removeAll(keepingCapacity: true)
    }

    func write(_ samples: [Int16]) {
        lock.lock()
        defer { lock.unlock() }
        self.samples.append(contentsOf: samples)
    }

    func streamStopped() {
        lock.lock()
        let snapshot = samples
        let sr = sampleRate
        lock.unlock()
        do {
            try Self.writeWAV(samples: snapshot, sampleRate: sr, to: url)
        } catch {
            NSLog("[WAVSink] 写文件失败: \(error)")
        }
    }

    /// 手写 44 字节 WAV 头 + PCM 数据。
    private static func writeWAV(samples: [Int16], sampleRate: Double, to url: URL) throws {
        let channels: UInt16 = 1
        let bitsPerSample: UInt16 = 16
        let byteRate = UInt32(sampleRate) * UInt32(channels) * UInt32(bitsPerSample / 8)
        let blockAlign = channels * (bitsPerSample / 8)
        let dataSize = UInt32(samples.count * MemoryLayout<Int16>.size)
        let chunkSize = 36 + dataSize

        var data = Data()
        func appendLE<T: FixedWidthInteger>(_ value: T) {
            var v = value.littleEndian
            withUnsafeBytes(of: &v) { data.append(contentsOf: $0) }
        }

        data.append(contentsOf: Array("RIFF".utf8))
        appendLE(chunkSize)
        data.append(contentsOf: Array("WAVE".utf8))
        data.append(contentsOf: Array("fmt ".utf8))
        appendLE(UInt32(16))                    // fmt chunk 大小
        appendLE(UInt16(1))                     // PCM
        appendLE(channels)
        appendLE(UInt32(sampleRate))
        appendLE(byteRate)
        appendLE(blockAlign)
        appendLE(bitsPerSample)
        data.append(contentsOf: Array("data".utf8))
        appendLE(dataSize)
        for s in samples { appendLE(s) }

        try data.write(to: url)
    }
}

// MARK: - TeeSink（广播）

/// 把 PCM 事件广播到多个 sink。
final class TeeSink: PCMSink {
    private let sinks: [PCMSink]

    init(_ sinks: [PCMSink]) {
        self.sinks = sinks
    }

    func streamStarted(sampleRate: Double) { sinks.forEach { $0.streamStarted(sampleRate: sampleRate) } }
    func write(_ samples: [Int16]) { sinks.forEach { $0.write(samples) } }
    func streamStopped() { sinks.forEach { $0.streamStopped() } }
}
