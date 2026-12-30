
class HeartbeatMonitor:

    def __init__(self, timeout: float):
        self.timeout = timeout
        self.last_received = None

    def update(self, timestamp: float) -> None:
        self.last_received = timestamp

    def expired(self, now: float) -> bool:
        if self.last_received is None:
            return True

        return now - self.last_received > self.timeout