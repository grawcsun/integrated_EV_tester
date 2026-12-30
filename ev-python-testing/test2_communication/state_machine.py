import struct
import threading
from enum import Enum, auto

from can_transport import CANTransport
from telemetry import LAYOUT, TELEMETRY_ID, simulate_ecu
from transports import InstrumentError, InvalidResponse, CANFrame

# states of state machine
class SequenceState(Enum):
    INITIALIZE = auto()
    CONNECT = auto()
    WAIT_FOR_HEARTBEAT = auto()
    VERIFY_STATUS = auto()
    RUN_TEST = auto()
    COMPLETE = auto()
    ERROR = auto()
    CLEANUP = auto()

def read_telemetry(transport, timeout: float = 1.0) -> tuple[int, float]:
    """Wait for one ECU frame and return its status and voltage."""
    frame = transport.receive(TELEMETRY_ID, timeout=timeout)
    try:
        _, status, millivolts = struct.unpack(LAYOUT, frame.data)
    except struct.error as exc:
        raise InvalidResponse("Telemetry frame has the wrong length") from exc
    return status, millivolts / 1000

def run_sequence(transport) -> str:
    """Move through the states and return PASS, FAIL or ERROR."""
    state = SequenceState.INITIALIZE
    result = "ERROR"        # stays ERROR unless the test completes

    try:
        while state is not SequenceState.CLEANUP:
            print("State:", state.name)

            try:
                if state is SequenceState.INITIALIZE:
                    voltages = []
                    state = SequenceState.CONNECT

                elif state is SequenceState.CONNECT:
                    transport.connect()
                    state = SequenceState.WAIT_FOR_HEARTBEAT

                elif state is SequenceState.WAIT_FOR_HEARTBEAT:
                    read_telemetry(transport)  # any good frame will do
                    state = SequenceState.VERIFY_STATUS

                elif state is SequenceState.VERIFY_STATUS:
                    status, _ = read_telemetry(transport)
                    if status != 0:
                        raise InstrumentError(f"ECU not ready, status {status}")
                    state = SequenceState.RUN_TEST

                elif state is SequenceState.RUN_TEST:
                    for _ in range(5):
                        _, voltage = read_telemetry(transport)
                        voltages.append(voltage)
                    state = SequenceState.COMPLETE

                elif state is SequenceState.COMPLETE:
                    passed = all(11.5 <= v <= 12.5 for v in voltages)
                    result = "PASS" if passed else "FAIL"
                    print("Voltages:", voltages)
                    state = SequenceState.CLEANUP

                elif state is SequenceState.ERROR:
                    state = SequenceState.CLEANUP

            except InstrumentError as exc:
                print("TEST ERROR:", exc)
                state = SequenceState.ERROR
    finally:
        print("State: CLEANUP")
        transport.close()       # runs even after Ctrl+C or an unexpected error

    return result

def simulate_bad_ecu(transport, stop):
    """Healthy messages, but the voltage is too low."""
    count = 0
    while not stop.is_set():
        data = struct.pack(LAYOUT, count % 256, 0, 9000)   # counter, status OK, 9 V
        transport.send(CANFrame(TELEMETRY_ID, data))
        count += 1
        stop.wait(0.1)

def main():
    # start the simulated ECU in the background
    stop = threading.Event()
    ecu_bus = CANTransport("virtual", "sequence")
    ecu_bus.connect()
    ecu = threading.Thread(target=simulate_ecu, args=(ecu_bus, stop)) # switch simulate_ecu -> simulate_bad_ecu for FAILed state machine
    ecu.start()

    try:
        print("Result:", run_sequence(CANTransport("virtual", "sequence")))
    finally:
        stop.set()
        ecu.join()
        ecu_bus.close()

if __name__ == "__main__":
    main()