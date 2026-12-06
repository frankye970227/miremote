"""ATVV/IMA ADPCM port of the MIT Swift implementation at 5c7e037.

UUIDs, capability layout, version-dependent commands and high-first nibble order
are deliberately identical to Sources/MiRemote/Bluetooth in the parent project.
"""
from array import array
import math

SERVICE, TX, AUDIO, CONTROL = (f"ab5e000{i}-5a21-4f05-bc7d-af01f617b664" for i in range(1, 5))
GET_CAPS = bytes.fromhex("0a0100000303")
STEPS = (7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767)
INDEX = (-1, -1, -1, -1, 2, 4, 6, 8)


class Decoder:
    def __init__(self):
        self.reset(0, 0)

    def reset(self, predictor, step):
        self.predictor = max(-32768, min(32767, predictor))
        self.step = max(0, min(88, step))

    def decode(self, data):
        out = array("h")
        for byte in data:
            for nibble in (byte >> 4, byte & 15):
                step = STEPS[self.step]
                diff = (step >> 3) + (step if nibble & 4 else 0) + (step >> 1 if nibble & 2 else 0) + (step >> 2 if nibble & 1 else 0)
                self.predictor = max(-32768, min(32767, self.predictor + (-diff if nibble & 8 else diff)))
                self.step = max(0, min(88, self.step + INDEX[nibble & 7]))
                out.append(self.predictor)
        return out


class Postprocessor:
    def __init__(self, gain_db=0):
        self.gain = 10 ** (gain_db / 20)
        self.history = []

    def reset(self):
        self.history.clear()

    def process(self, samples):
        result = array("h")
        for s in samples:
            value = int((self.history[-2] + 2 * self.history[-1] + s) / 4) if len(self.history) >= 2 else s
            result.append(max(-32768, min(32767, int(value * self.gain))))
            self.history = (self.history + [s])[-2:]
        return result


def capabilities(data):
    if len(data) < 7 or data[0] != 0x0B:
        raise ValueError("ATVV 能力帧不完整")
    version = int.from_bytes(data[1:3], "big")
    mask = data[3] if data[3] & 2 else data[4]
    frame = int.from_bytes(data[5:7], "big") or 120
    if not mask & 2 or not 1 <= frame <= 4096:
        raise ValueError("ATVV 不支持 16 kHz，或帧长无效")
    return version, frame


class ATVVSession:
    def __init__(self, send, started, pcm, stopped, log=lambda _: None, ready=lambda: None, gain_db=0):
        self.send, self.started, self.pcm, self.stopped, self.log, self.ready = send, started, pcm, stopped, log, ready
        self.version = 0
        self.frame_size = 120
        self.caps_ready = self.pending_open = self.streaming = False
        self.session_id = 0
        self.decoder = Decoder()
        self.post = Postprocessor(gain_db)
        self.buffer = bytearray()
        self.headered = None
        self.wait_sync = False
        self.pending_sync = None

    def control(self, data):
        if not data:
            return
        op = data[0]
        if op == 0x0B:
            self.version, self.frame_size = capabilities(data)
            self.caps_ready = True
            self.ready()
            self.log(f"ATVV 能力协商完成 · 16 kHz · 帧长 {self.frame_size}")
            if self.pending_open:
                self.pending_open = False
                self.open()
        elif op == 0x08:
            if self.caps_ready:
                self.open()
            else:
                self.pending_open = True
        elif op == 0x04:
            if not self.caps_ready:
                self.log("忽略能力协商前的音频流")
                return
            if self.streaming:
                self.finish(send_close=False)
            self.session_id = data[3] if len(data) >= 4 else 0
            self.streaming = True
            self.decoder.reset(0, 0)
            self.post.reset()
            self.buffer.clear()
            self.pending_sync = self.headered = None
            self.wait_sync = False
            self.started()
        elif op == 0x0A and len(data) >= 7 and self.streaming:
            self.pending_sync = (int.from_bytes(data[4:6], "big", signed=True), data[6])
            self.buffer.clear()
            if self.wait_sync:
                self.headered = None
            self.wait_sync = False
        elif op == 0:
            self.finish()

    def open(self):
        self.send(bytes((0x0C, 0)) if self.version >= 0x100 else bytes((0x0C, 0, 2)))

    def finish(self, send_close=True):
        if not self.streaming:
            return
        self.streaming = False
        self.buffer.clear()
        self.stopped()
        if send_close:
            self.send(bytes((0x0D, self.session_id)) if self.version >= 0x100 else bytes((0x0D,)))

    def audio(self, data):
        if not self.streaming or self.wait_sync or not data:
            return
        self.buffer.extend(data)
        n = self.frame_size
        if self.headered is None:
            if len(self.buffer) < n:
                return
            if len(self.buffer) % (n + 6) == 0 and len(self.buffer) % n != 0:
                self.headered = True
            elif len(self.buffer) % n == 0:
                self.headered = False
            else:
                self.buffer.clear()
                self.wait_sync = True
                self.log("音频帧长不匹配，等待同步帧；尚未验证此固件的分包格式")
                return
        size = n + 6 if self.headered else n
        while len(self.buffer) >= size:
            frame = bytes(self.buffer[:size])
            del self.buffer[:size]
            sync = (int.from_bytes(frame[3:5], "big", signed=True), frame[5]) if self.headered else self.pending_sync
            self.pending_sync = None
            if sync is not None:
                self.decoder.reset(*sync)
                self.post.reset()
            self.pcm(self.post.process(self.decoder.decode(frame[6:] if self.headered else frame)))


def rms(samples):
    return min(1.0, math.sqrt(sum(x * x for x in samples) / len(samples)) / 32768) if samples else 0.0
