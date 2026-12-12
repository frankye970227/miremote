from __future__ import annotations

import asyncio
from array import array
import copy
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal
from . import win32 as w
from .protocol import ATVVSession, SERVICE, TX, AUDIO, CONTROL, GET_CAPS, rms, Postprocessor


class VoiceError(RuntimeError):
    """User-facing voice instructions. Never include device names or addresses."""


def error_summary(error):
    return str(error) if isinstance(error, VoiceError) else type(error).__name__


async def paired_remotes():
    """Retrieve paired remotes even while the HID connection stops advertising."""
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    infos = await DeviceInformation.find_all_async_aqs_filter(selector)
    result = []
    for info in infos:
        name = (info.name or "").lower()
        if not any(token in name for token in ("mi rc", "rc003", "xiaomi remote", "小米遥控", "mi remote")):
            continue
        remote = await BluetoothLEDevice.from_id_async(info.id)
        if remote:
            try:
                raw = f"{remote.bluetooth_address:012X}"
                result.append({"name": info.name, "address": ":".join(raw[i:i+2] for i in range(0, 12, 2)), "atvv": False, "paired": True})
            finally:
                remote.close()
    return result


def audio_devices():
    import sounddevice as sd
    hosts = sd.query_hostapis()
    return [{"index": i, "name": d["name"], "host": hosts[d["hostapi"]]["name"], "input": d["max_input_channels"], "output": d["max_output_channels"]} for i, d in enumerate(sd.query_devices())]


def resolve_audio(value, direction):
    entries = [d for d in audio_devices() if d[direction] > 0]
    if str(value).isdigit():
        matches = [d for d in entries if d["index"] == int(value)]
    else:
        exact = [d for d in entries if value == f"{d['name']} · {d['host']}"]
        matches = exact or ([d for d in entries if str(value).lower() in d["name"].lower()] if value else [])
    if not matches:
        raise VoiceError(f"未找到{'输出' if direction == 'output' else '输入'}设备，请检查语音设置")
    preferred = [d for d in matches if "WASAPI" in d["host"]]
    return (preferred or matches)[0]["index"]


class AudioPipeline:
    def __init__(self, config, log, level, activity):
        self.config, self.log, self.level, self.activity = config, log, level, activity
        self.frames = None
        self.recording = False
        self.busy = False
        self.generation = 0
        self.cancelled = threading.Event()
        self.commands = queue.Queue()
        self.thread = threading.Thread(target=self.worker, name="MiRemote audio", daemon=True)
        self.thread.start()
        self.target = 0
        self.snapshot = None
        self.samples = 0
        self.stream = None
        self.held = []
        self.input_stream = None

    def begin(self):
        if self.busy or self.recording:
            self.log("语音转发尚未结束，本次录音未开始")
            return False
        self.generation += 1
        self.cancelled = threading.Event()
        self.snapshot = copy.deepcopy(self.config)
        self.target = w.GetForegroundWindow()
        name = w.process_name(self.target).lower()
        rules = {k.lower(): v for k, v in self.snapshot.get("voiceProfiles", {}).items()}
        self.rule = rules.get(name, rules.get("global", {"keyName": "v", "mods": ["ctrl", "alt"], "mode": "hold"}))
        self.frames = bytearray()
        self.samples = 0
        self.recording = True
        self.activity(True)
        if self.snapshot["voice"]["transport"] == "live":
            self.commands.put(("open", None, self.generation))
        self.log("语音开始 · " + ("松手后转发" if self.snapshot["voice"]["transport"] == "buffered" else "实时转发"))
        return True

    def feed(self, samples):
        if not self.recording:
            return
        self.samples += len(samples)
        if self.samples > 16000 * 90:
            self.log("语音超过 90 秒，本段已停止")
            self.end()
            return
        self.level(rms(samples))
        pcm = samples.tobytes()
        if self.snapshot["voice"]["transport"] == "buffered":
            self.frames.extend(pcm)
        else:
            self.commands.put(("pcm", pcm, self.generation))

    def end(self):
        if not self.recording:
            return
        self.recording = False
        self.busy = True
        pcm = bytes(self.frames)
        self.frames = None
        self.commands.put(("play" if self.snapshot["voice"]["transport"] == "buffered" else "close", pcm, self.generation))
        self.level(0)

    def abort(self):
        self.cancelled.set()
        self.generation += 1
        self.busy = True
        self.recording = False
        self.frames = None
        self.stop_input()
        self.commands.put(("cancel", None, self.generation))

    def close(self):
        self.abort()
        self.commands.put(("quit", None, self.generation))
        self.thread.join(timeout=4)

    def start_input(self):
        import sounddevice as sd
        if self.begin():
            try:
                device = resolve_audio(self.config["voice"]["inputDevice"], "input")
                post = Postprocessor(self.config["voice"].get("gainDB", 0))
                def callback(data, frames, timing, status):
                    samples = array("h")
                    samples.frombytes(bytes(data))
                    self.feed(post.process(samples))
                self.input_stream = sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", device=device, callback=callback)
                self.input_stream.start()
            except Exception:
                self.abort()
                raise

    def stop_input(self):
        if self.input_stream:
            self.input_stream.stop()
            self.input_stream.close()
            self.input_stream = None

    def target_valid(self):
        if w.GetForegroundWindow() != self.target:
            raise VoiceError("前台窗口已变化，已取消语音转发；请在目标输入框保持焦点")

    def open_output(self):
        import sounddevice as sd
        self.target_valid()
        device = resolve_audio(self.snapshot["settings"]["voiceOutputDevice"], "output")
        self.stream = sd.RawOutputStream(samplerate=16000, channels=1, dtype="int16", device=device)
        self.stream.start()
        if self.rule["mode"] == "hold":
            self.held = w.chord_down(self.rule["keyName"], self.rule.get("mods", []))
        else:
            w.stroke(self.rule["keyName"], self.rule.get("mods", []))
            if self.rule["mode"] == "double":
                time.sleep(.08)
                w.stroke(self.rule["keyName"], self.rule.get("mods", []))
            self.held = None

    def close_output(self):
        try:
            if self.stream:
                self.stream.stop()
                self.stream.close()
        finally:
            self.stream = None
            if self.held:
                w.chord_up(self.held)
            elif self.held is None:
                # Never toggle an unrelated window after focus changes.
                if w.GetForegroundWindow() == self.target:
                    w.stroke(self.rule["keyName"], self.rule.get("mods", []))
            self.held = []

    def worker(self):
        while True:
            op, data, generation = self.commands.get()
            try:
                if op == "quit":
                    self.close_output()
                    return
                if generation != self.generation:
                    continue
                if op == "cancel":
                    self.close_output()
                    self.busy = False
                    self.activity(False)
                    continue
                if self.cancelled.is_set():
                    continue
                if op == "open":
                    self.open_output()
                elif op == "pcm":
                    self.target_valid()
                    if self.stream:
                        self.stream.write(data)
                elif op == "play":
                    if not data:
                        raise VoiceError("本段没有收到音频")
                    self.open_output()
                    cancelled = self.cancelled
                    if not cancelled.wait(0.35):
                        for i in range(0, len(data), 3200):
                            if cancelled.is_set():
                                break
                            self.target_valid()
                            self.stream.write(data[i:i+3200])
                        cancelled.wait(0.2)
                    self.close_output()
                    if generation == self.generation:
                        self.busy = False
                        self.activity(False)
                        self.log("语音转发结束；是否出字需在目标输入框确认")
                elif op == "close":
                    self.close_output()
                    self.busy = False
                    self.activity(False)
            except Exception as e:
                if generation == self.generation:
                    self.cancelled.set()
                    self.recording = False
                try:
                    self.close_output()
                except Exception:
                    pass
                if generation == self.generation:
                    self.busy = False
                    self.activity(False)
                self.log(f"语音未完成: {error_summary(e)}")


class VoiceService(QObject):
    log = Signal(str)
    status = Signal(str)
    found = Signal(list)
    level = Signal(float)
    activity = Signal(bool)
    battery = Signal(int)

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.pipeline = AudioPipeline(config, self.log.emit, self.level.emit, self.activity.emit)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.run_loop, name="MiRemote Bluetooth", daemon=True)
        self.thread.start()
        self.connection = None
        self.scan_job = None
        self.computer_keys = []
        self.computer_rule = None
        self.computer_target = None

    def run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()
        pending = asyncio.all_tasks(self.loop)
        for task in pending:
            task.cancel()
        self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        self.loop.close()

    def scan(self):
        if self.scan_job and not self.scan_job.done():
            return
        self.scan_job = asyncio.run_coroutine_threadsafe(self.discover(), self.loop)

    async def discover(self):
        from bleak import BleakScanner
        self.status.emit("扫描遥控器中…")
        try:
            entries = await BleakScanner.discover(timeout=6, return_adv=True)
            result = [{"name": d.name or a.local_name or "未命名设备", "address": d.address, "atvv": SERVICE in [u.lower() for u in a.service_uuids]} for d, a in entries.values()]
            known = {d["address"] for d in result}
            result.extend(d for d in await paired_remotes() if d["address"] not in known)
            self.found.emit(result)
            self.status.emit(f"扫描完成 · {len(result)} 个 BLE 设备")
        except Exception as e:
            self.status.emit("蓝牙扫描失败")
            self.log.emit(f"扫描失败: {error_summary(e)}")

    def start(self):
        if not self.config["voice"]["enabled"]:
            self.status.emit("语音未开启")
            return
        if self.config["voice"]["source"] == "computer":
            self.status.emit("电脑麦克风 · 等待语音键")
            return
        if self.connection and not self.connection.done():
            return
        self.connection = asyncio.run_coroutine_threadsafe(self.connect_loop(), self.loop)

    async def connect_loop(self):
        from bleak import BleakClient, BleakScanner
        from bleak.backends.device import BLEDevice
        delay = 1
        while True:
            session = None
            writes = set()
            try:
                self.status.emit("正在寻找 ATVV 遥控器…")
                address = self.config["voice"].get("device")
                if address:
                    # Bleak 3.1's Windows backend connects BLEDevice addresses
                    # directly; a string alone would unnecessarily rescan.
                    device = BLEDevice(address, "已配置遥控器", None)
                else:
                    paired = await paired_remotes()
                    if len(paired) == 1:
                        device = BLEDevice(paired[0]["address"], paired[0]["name"], None)
                    elif len(paired) > 1:
                        raise VoiceError("存在多个已配对遥控器，请在语音页扫描并选择一个")
                    else:
                        device = await BleakScanner.find_device_by_filter(lambda d, a: SERVICE in [u.lower() for u in a.service_uuids], timeout=8)
                if not device:
                    raise VoiceError("未发现目标遥控器，请配对后按一个按键唤醒")
                disconnected = asyncio.Event()
                async with BleakClient(device, disconnected_callback=lambda _: self.loop.call_soon_threadsafe(disconnected.set), timeout=15) as client:
                    tx = client.services.get_characteristic(TX)
                    if not tx or not client.services.get_characteristic(AUDIO) or not client.services.get_characteristic(CONTROL):
                        raise VoiceError("此设备没有完整 ATVV 服务，不能用作遥控器麦克风")
                    async def write(data):
                        try:
                            await client.write_gatt_char(tx, data, response="write-without-response" not in tx.properties)
                        except Exception as e:
                            self.log.emit(f"ATVV 命令失败: {error_summary(e)}")
                            disconnected.set()
                    def send(data):
                        task = asyncio.create_task(write(data))
                        writes.add(task)
                        task.add_done_callback(writes.discard)
                    caps_event = asyncio.Event()
                    def ready():
                        caps_event.set()
                        self.status.emit("ATVV 已连接")
                    session = ATVVSession(send, self.pipeline.begin, self.pipeline.feed, self.pipeline.end, self.log.emit, ready, self.config["voice"].get("gainDB", 0))
                    def control(sender, data):
                        try:
                            session.control(bytes(data))
                        except Exception as e:
                            self.log.emit(f"ATVV 协议错误: {error_summary(e)}")
                            disconnected.set()
                    await client.start_notify(AUDIO, lambda sender, data: session.audio(bytes(data)))
                    await client.start_notify(CONTROL, control)
                    await write(GET_CAPS)
                    await asyncio.wait_for(caps_event.wait(), timeout=8)
                    delay = 1
                    battery = client.services.get_characteristic("00002a19-0000-1000-8000-00805f9b34fb")
                    while not disconnected.is_set():
                        if battery:
                            try:
                                level = await client.read_gatt_char(battery)
                                if level:
                                    self.battery.emit(min(100, level[0]))
                            except Exception:
                                pass
                        try:
                            await asyncio.wait_for(disconnected.wait(), timeout=60)
                        except asyncio.TimeoutError:
                            pass
                    raise VoiceError("蓝牙连接已断开")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.status.emit("未连接 · 将自动重试")
                self.log.emit(f"蓝牙: {error_summary(e)}")
            finally:
                if session:
                    session.streaming = False
                self.pipeline.abort()
                for task in writes:
                    task.cancel()
                await asyncio.gather(*writes, return_exceptions=True)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 5)

    def voice_key(self, down):
        if self.config["voice"]["enabled"] and self.config["voice"]["source"] == "computer":
            try:
                if down:
                    if self.computer_rule is not None:
                        return
                    rules={k.lower():v for k,v in self.config["voiceProfiles"].items()}
                    self.computer_rule=rules.get(w.process_name().lower(),rules["global"])
                    self.computer_target=w.GetForegroundWindow()
                    rule=self.computer_rule
                    if rule["mode"]=="hold":
                        self.computer_keys=w.chord_down(rule["keyName"],rule.get("mods",[]))
                    else:
                        w.stroke(rule["keyName"],rule.get("mods",[]))
                        if rule["mode"]=="double":
                            async def second():
                                await asyncio.sleep(.08)
                                if self.computer_rule is rule:
                                    w.stroke(rule["keyName"],rule.get("mods",[]))
                            asyncio.run_coroutine_threadsafe(second(),self.loop)
                    self.activity.emit(True)
                else:
                    self.release_computer_key()
            except Exception as e:
                self.release_computer_key()
                self.log.emit(f"电脑麦克风: {error_summary(e)}")

    def release_computer_key(self):
        rule,self.computer_rule=self.computer_rule,None
        keys,self.computer_keys=self.computer_keys,[]
        try:
            if keys:
                w.chord_up(keys)
            elif rule is not None and rule["mode"]!="hold" and w.GetForegroundWindow()==self.computer_target:
                w.stroke(rule["keyName"],rule.get("mods",[]))
        except Exception as e:
            self.log.emit(f"语音快捷键释放失败: {error_summary(e)}")
        self.activity.emit(False)

    def stop(self):
        self.release_computer_key()
        if self.connection:
            self.connection.cancel()
            self.connection = None
        self.pipeline.abort()
        self.status.emit("语音已停止")

    def close(self):
        self.stop()
        if self.scan_job:
            self.scan_job.cancel()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.pipeline.close()
