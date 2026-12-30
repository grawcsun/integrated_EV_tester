import time
from transports import InstrumentTimeout

def wait_until_ready(query_status, timeout: float = 3.0, interval: float = 0.1) -> None:
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if query_status() == "READY":
            return
        time.sleep(interval)

    raise InstrumentTimeout("ECU did not become ready")


def sample_periodically(read, period: float, count: int) -> list[tuple[float, float]]:
    """Return (seconds since start, value) for each sample."""
    samples = []
    start = time.monotonic()

    for i in range(count):
        # each target is measured from the start, so errors don't add up
        delay = start + i * period - time.monotonic()
        if delay > 0:
            time.sleep(delay)

        samples.append((time.monotonic() - start, read()))

    return samples