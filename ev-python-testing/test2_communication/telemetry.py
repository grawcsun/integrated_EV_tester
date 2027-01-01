"""
(1) simulated ECU and (2) simulated battery send telemetry over the same virtual CAN bus while the test monitors it

- telemetry: regular status updates
- six threads run at the same time for about 4 seconds: three for the ECU, two for the battery, one shared logger

    ECU ------CAN--> receiver ----------+
        |                               |
        +-----CAN--> monitor -----------+--> queue --> logger --> CSV file
                                        |
    battery --CAN--> battery receiver --+

- to use, run this file by itself, simulator.py and hardware aren't needed
- results are saved in ev-python-testing/results

A. ECU (ID 0x200)
- sends: a counter, a status and a voltage (about 12 V)
- threads:
    1. ECU: pretends to be the vehicle computer; sends a frame every 0.1 s
    2. receiver: reads every ECU frame and records its values
    3. monitor: reads the same ECU frames, but records only problems
       looks for:
        - missing frames (the counter skips a number)
        - late frames (more than 0.15 s after the last one)
        - early frames (less than 0.05 s after the last one)
        - stale frames (the counter hasn't changed)
        - silence (no good frames for 0.3 s, set in config.yaml)
        - the ECU reporting a fault (status is not 0)
        - frames that can't be read
        - the CAN connection being lost
    4. logger: saves all the records to a CSV file and prints any faults (shared by battery)
- misbehaves on purpose to prove that the monitor works (chosen in main):
    - simulate_ecu: makes three mistakes (frames 10, 20 and 30) -> FAIL with 3 faults
    - simulate_steady_ecu with stop_after=10: goes silent after 10 frames -> FAIL with 1 fault

B. Battery (ID 0x180)
- sends: a voltage (about 400 V) and a temperature
- threads:
    1. battery: pretends to be the battery's computer; sends a frame every 0.1 s
    2. battery receiver: reads every battery frame and records its values
       looks for:
        - frames that can't be read
        - the CAN connection being lost
- no monitor yet, so missing, late or silent battery frames aren't noticed
- always behaves: sends the same 400.0 V and 42 C every time

C. This is a simulator. If we had real devices:
- remove the fake senders (simulate_steady_ecu and produce_battery) out of workers
- use real IDs and layouts (not the madeup 0x200 and 0x180), which come from ECu's documentation or DBC file
- check that the adapter allows several connections (many USB adapters allow only one so a single thread would have to read every frame and pass it on)
"""

import csv
import queue
import struct
import threading
import time
from pathlib import Path
import cantools

from can_transport import CANTransport
from transports import CANFrame, InstrumentError, InstrumentTimeout
from heartbeat import HeartbeatMonitor
from settings import load_settings

# ---------------------------------------------------------------------------
# THREADING CONCEPTS (search for the names in CAPITALS to see where each is used)
#
# The problem:
# - SHARED MUTABLE STATE: data that several threads can use and at least one can
#   change. Most threading bugs come from this, so share as little as possible.
# - RACE CONDITION: the result depends on which thread gets there first.
# - DEADLOCK: threads wait for each other forever.
# 
# The tools:
# - QUEUE: a thread-safe line: one thread puts items in, another takes them out,
#   in order.
# - EVENT: a flag that every thread can see. One thread sets it, others check it.
#
# The file doesn't need locks or semaphores, bc the threads pass messages through a queue instead of changing the same data:
# - LOCK: only one thread can hold it at a time; the others wait their turn.
#   Not used directly here (Queue and Event have locks inside them).
# - SEMAPHORE: like a lock, but lets up to N threads in at once.
#   e.g. an instrument that allows only 2 connections. Not needed here. 
#
# The design:
# - THREAD-SAFE COMMUNICATION: pass messages through a queue instead of having
#   threads change the same variables.
# - BACKPRESSURE: what happens when items arrive faster than they are handled.
#   A size limit makes the sender wait, instead of memory filling up.
# - THREAD LIFECYCLE: created -> start() -> running -> function returns ->
#   finished. join() waits for the finish. A thread can't be started twice.
# - GRACEFUL SHUTDOWN: ask threads to stop and let them finish their work,
#   rather than cutting them off and losing data.
# ---------------------------------------------------------------------------

TELEMETRY_ID = 0x200    # made-up ID
LAYOUT = ">BBH"         # counter (1 byte), status (1 byte), millivolts (2 bytes)
PERIOD_S = 0.1          # ECU should send this often
MAX_GAP_S = 0.15        # a longer gap counts as late
MIN_GAP_S = 0.05        # a shorter gap counts as early
SILENCE_S = load_settings()["ecu"]["heartbeat_timeout_ms"] / 1000  # ms -> s; no frames at all for this long is a fault
RUN_TIME_S = 4.0
MAX_MILLIVOLTS = 20000   # anything higher can't be real

RESULTS_DIR = Path(__file__).parent.parent / "results"
FIELDS = ["time_s", "source", "counter", "status", "voltage", "temperature", "fault"]

BATTERY_ID = 0x180
BATTERY_LAYOUT = "<HBx"   # voltage x 10 (2 bytes), temperature (1 byte), 1 unused

DBC = cantools.database.load_file(Path(__file__).parent / "telemetry.dbc")
DecodeError = cantools.database.DecodeError

# experiment with CAN DBC files for decoding CAN frames
def decode(frame):
    """Use telemetry.dbc to turn a frame's raw bytes into named values."""
    message = DBC.get_message_by_frame_id(frame.can_id)
    return message.decode(frame.data, decode_choices=False, allow_excess=False)

def add_record(records, **record):
    """Add a timestamp and put the record in the shared queue."""
    # THREAD-SAFE COMMUNICATION: each call makes a new record and hands it over.
    # The sender never touches it again, so there is no RACE CONDITION.
    record["time_s"] = time.monotonic()
    try:
        # BACKPRESSURE: if the queue is full, wait up to 0.2 s for space, then
        # give up, so a slow logger can't block this thread forever
        records.put(record, timeout=0.2)
    except queue.Full:
        print("WARNING: queue full, record lost:", record)


def simulate_ecu(transport, stop):
    """Send a frame every PERIOD_S, with three deliberate faults."""
    count = 0
    while not stop.is_set():
        if count == 20:
            stop.wait(0.1)                      # fault: late frame
        status = 1 if count == 30 else 0        # fault: ECU reports a problem
        if count != 10:                         # fault: frame 10 is never sent
            data = struct.pack(LAYOUT, count % 256, status, 12040)
            transport.send(CANFrame(TELEMETRY_ID, data))
        count += 1
        # EVENT: sleeps like time.sleep(), but wakes at once when stop is set
        stop.wait(PERIOD_S)

def simulate_steady_ecu(transport, stop, interval=PERIOD_S, stop_after=None):
    """Send healthy frames; change the interval, or go silent after some frames."""
    # interval: seconds between frames; change it to test early or late frames
    # stop_after: go silent after this many frames, to test heartbeat lost
    count = 0
    while not stop.is_set():
        # None means never go silent
        if stop_after is None or count < stop_after:
            data = struct.pack(LAYOUT, count % 256, 0, 12040)
            transport.send(CANFrame(TELEMETRY_ID, data))
            count += 1
        stop.wait(interval)

# ECU TELEMETRY vs BATTERY TELEMETRY
# both travel on the same CAN bus; the ID tells them apart
#
#                  ECU telemetry (0x200)       battery telemetry (0x180)
#   contains       counter, status, voltage    voltage, temperature
#   voltage        about 12 V system           about 400 V main battery
#   sent by        simulate_ecu                produce_battery
#   saved by       receive_frames              receive_battery
#   checked by     monitor_health              nothing yet
#
# battery frames have no counter, so a missing or stale one can't be spotted

# pretends to be the battery's computer; the values never change
def produce_battery(transport, stop):
    """Send battery telemetry every PERIOD_S."""
    while not stop.is_set():
        # pack the numbers into 4 raw bytes; 4000 means 400.0 V, because CAN data
        # is sent as whole numbers here (voltage x 10)
        data = struct.pack(BATTERY_LAYOUT, 4000, 42)  # 400.0 V, 42 C
        transport.send(CANFrame(BATTERY_ID, data))
        stop.wait(PERIOD_S) # pause, but wake at once when told to stop


def receive_battery(transport, stop, records):
    """Decode every battery frame and record its values."""
    while not stop.is_set():
        try:
            # wait for a battery frame; frames with other IDs are skipped
            frame = transport.receive(BATTERY_ID, timeout=0.2)
            # turn the raw bytes back into numbers
            values = decode(frame)
        except InstrumentTimeout:
            continue # nothing came, so try again; silence isn't reported
        except DecodeError: # wrong number of bytes
            add_record(records, source="battery", fault="invalid payload: wrong length")
            continue
        except InstrumentError as exc: # connection problem, so stop listening
            add_record(records, source="battery", fault=f"interface disconnected: {exc}")
            break
        # good frame: undo the x 10 and send it to the logger
        add_record(records, source="battery", voltage=round(values["PackVoltage"], 1),
                   temperature=values["PackTemperature"])

def receive_frames(transport, stop, records):
    """Decode every frame and record its values."""
    while not stop.is_set():
        try:
            frame = transport.receive(TELEMETRY_ID, timeout=0.2)
            values = decode(frame)
        except InstrumentTimeout:
            continue  # the monitor reports silence
        except DecodeError:
            continue  # the monitor reports bad payloads
        except InstrumentError:
            break  # the monitor reports the disconnect
        add_record(records, source="receiver", counter=values["Counter"],
                   status=values["Status"], voltage=round(values["SupplyVoltage"], 3))


def monitor_health(transport, stop, records):
    """Check timing, missing frames and ECU faults; record only problems."""
    # HOW TO TELL THE PROBLEMS APART (search for the names in CAPITALS below)
    # - DISCONNECTED: receive() fails with an error. The test equipment has a
    #   problem, so this says nothing about whether the ECU is good or bad.
    # - INVALID PAYLOAD: a message came, but its length or values are impossible.
    # - STALE: a readable message came, but its counter is the same as last time,
    #   so the ECU is repeating old data.
    # - MISSING: the counter skipped a number, so a message never arrived.
    # - DELAYED: the counter is correct, but the message took too long to arrive.
    # - ECU FAULT: the message is fine; the ECU itself is reporting a problem.
    #
    # missing and delayed both start as silence: only the next message's counter
    # shows which one it was

    # local variables belong to this thread only, so they need no LOCK
    last_time = last_counter = None
    heartbeat = HeartbeatMonitor(SILENCE_S)
    heartbeat.update(time.monotonic()) # start the clock now
    silent = False # so each outage is reported once

    while not stop.is_set(): # repeat until told to stop
        # step 1: over SILENCE_S without a good message? -> record heartbeat lost
        if heartbeat.expired(time.monotonic()) and not silent:
            add_record(records, source="monitor", fault="heartbeat lost")
            silent = True

        # step 2: wait up to 0.1 s for a message and note the time
        try:
            frame = transport.receive(TELEMETRY_ID, timeout=0.1)
            now = time.monotonic()
        except InstrumentTimeout:
            continue  # nothing yet -> go back to the start of the loop
        except InstrumentError as exc: # DISCONNECTED: an error, not just silence
            add_record(records, source="monitor", fault=f"interface disconnected: {exc}")
            break  # no point listening any more

        # step 3: check the message is usable before trusting it
        # INVALID PAYLOAD: wrong length, so it can't be unpacked
        try:
            values = decode(frame)
            counter, status = values["Counter"], values["Status"]
            millivolts = round(values["SupplyVoltage"] * 1000)
        except DecodeError:
            add_record(records, source="monitor", fault="invalid payload: wrong length")
            continue
        # INVALID PAYLOAD: unpacked, but the values can't be real
        if status not in (0, 1) or millivolts > MAX_MILLIVOLTS:
            add_record(records, source="monitor", counter=counter,
                       fault=f"invalid payload: status {status}, {millivolts} mV")
            continue

        # STALE: same counter as the last good message, so nothing new
        if counter == last_counter:
            add_record(records, source="monitor", counter=counter,
                       fault="stale: counter has not changed")
            continue

        if last_time is not None:
            # step 4: work out how many numbers were skipped
            missed = (counter - last_counter - 1) % 256    # counter wraps at 256
            # step 5: work out time since last message
            gap = now - last_time

            if missed: # step 6: MISSING -> record how many
                add_record(records, source="monitor", counter=counter,
                           fault=f"{missed} frame(s) missing")
            elif gap > MAX_GAP_S: # step 6: DELAYED -> none skipped, but it came late
                add_record(records, source="monitor", counter=counter,
                           fault=f"late: {gap * 1000:.0f} ms gap")
            elif gap < MIN_GAP_S:
                add_record(records, source="monitor", counter=counter,
                           fault=f"early: {gap * 1000:.0f} ms gap")
                
        # step 7: ECU FAULT -> status isn't 0, so record ECU reports fault
        if status != 0:
            add_record(records, source="monitor", counter=counter,
                       status=status, fault="ECU reports fault")

        # step 8: remember this message's time and counter
        last_time, last_counter = now, counter
        # restart the heartbeat clock and clear the silent flag
        heartbeat.update(now) # a good frame arrived
        silent = False


def log_records(records, writer, start, faults):
    """The consumer: save every record until None arrives."""
    # QUEUE: get() sleeps until a record arrives. Only this thread writes to the
    # file, so rows from different threads can't get mixed together.
    while (record := records.get()) is not None:
        record["time_s"] = round(record["time_s"] - start, 4)
        writer.writerow(record)
        if "fault" in record:
            faults.append(record["fault"])
            print(f"{record['time_s']:.3f} s  FAULT: {record['fault']}")


def main():
    # everything the threads share:
    # EVENT: one flag that tells every worker to stop
    stop = threading.Event()
    # QUEUE: carries records to the logger; maxsize provides BACKPRESSURE
    records = queue.Queue(maxsize=100)
    # SHARED MUTABLE STATE: a plain list, safe here because only the logger adds
    # to it, and main() reads it only after the logger has finished
    faults = []

    # not shared, so replies can't get mixed up:
    # one connection per thread; all three join the same virtual bus
    buses = ecu_bus, receiver_bus, monitor_bus, battery_tx, battery_rx = [
        CANTransport("virtual", "telemetry") for _ in range(5) # change arguments for real CAN adapter
    ]
    path = RESULTS_DIR / f"telemetry_{time.strftime('%Y%m%dT%H%M%S')}.csv"

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()

        # THREAD LIFECYCLE 1: created, but not running yet
        workers = [
            threading.Thread(target=simulate_steady_ecu, args=(ecu_bus, stop), kwargs={"stop_after": 10}),
            threading.Thread(target=receive_frames, args=(receiver_bus, stop, records)),
            threading.Thread(target=monitor_health, args=(monitor_bus, stop, records)),
            threading.Thread(target=produce_battery, args=(battery_tx, stop)),
            threading.Thread(target=receive_battery, args=(battery_rx, stop, records)),
        ]
        logger = threading.Thread(target=log_records, args=(records, writer, time.monotonic(), faults))
        
        try:
            # connect everything first, so no early frames are missed
            for bus in buses:
                bus.connect()
            # THREAD LIFECYCLE 2: start() runs each one alongside this main thread
            for thread in [logger, *workers]:
                thread.start()
            time.sleep(RUN_TIME_S)
        finally:
            # GRACEFUL SHUTDOWN: the order matters. The logger stops last, so every
            # record already in the queue still gets saved.
            stop.set() # 1. stop the threads that add records
            # THREAD LIFECYCLE 3: join() waits until each worker has finished
            for thread in workers:
                if thread.is_alive():
                    thread.join()
            if logger.is_alive():
                # without this None, the logger would wait for a record while
                # join() waits for the logger: stuck forever, like a DEADLOCK
                records.put(None) # 2. then tell the logger it's the end
                logger.join()
            for bus in buses:
                bus.close()

    print("Result:", "FAIL" if faults else "PASS", f"({len(faults)} faults)")
    print("Saved:", path)


if __name__ == "__main__":
    main()
