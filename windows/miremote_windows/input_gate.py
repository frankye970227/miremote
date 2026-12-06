"""Pair buffered low-level keyboard events with device-aware Raw Input.

Raw Input identifies the source; WH_KEYBOARD_LL alone cannot. Unknown and
ordinary keyboard events are replayed. The 50 ms expiry fails open. No driver
or process injection is installed. This is a compatibility capture backend,
not a way to recover reports Windows discarded before Raw Input.
"""
from collections import deque
from dataclasses import dataclass


@dataclass
class PendingKey:
    vk: int
    scan: int
    up: bool
    extended: bool
    timestamp: int
    at: float


class InputGate:
    def __init__(self, replay):
        self.replay = replay
        self.pending = deque()

    def add(self, event):
        self.pending.append(event)

    def classify(self, vk, scan, up, timestamp, remote):
        candidates = [e for e in self.pending if e.vk == vk and e.scan == scan and e.up == up and abs(e.timestamp - timestamp) <= 25]
        if candidates:
            event = min(candidates, key=lambda e: abs(e.timestamp - timestamp))
            self.pending.remove(event)
            if not remote:
                self.replay(event)
            return True
        return False

    def expire(self, now, all_events=False):
        while self.pending and (all_events or now - self.pending[0].at >= 0.05):
            self.replay(self.pending.popleft())
