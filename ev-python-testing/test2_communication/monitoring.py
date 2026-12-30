from transports import InstrumentError, InvalidResponse
import time

def monitor_status(transport, stop, events, interval: float = 0.5) -> None:
    try:
        transport.connect()
        while not stop.is_set():
            events.put(transport.query("STATUS?"))
            stop.wait(interval) # sleeps, but wakes early when told to stop
    except InstrumentError as exc:
        events.put(exc) # pass the error back to the main program
    finally:
        transport.close()

def measure_current(transport, stop, events, interval: float = 0.1) -> None:
    # read input current repeatedly until told to stop
    try:
        transport.connect()
        while not stop.is_set():
            response = transport.query("CURRENT?")
            try:
                current = float(response)
            except ValueError as exc:
                raise InvalidResponse(f"Invalid current: {response!r}") from exc

            events.put(("current", time.monotonic(), current))
            stop.wait(interval)      # sleeps, but wakes early when told to stop
    except InstrumentError as exc:
        events.put(("current error", time.monotonic(), exc))
    finally:
        transport.close()
