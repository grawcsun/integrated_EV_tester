"""
connects to the simulated instrument in simulator.py over TCP, asks it to
identify itself, and prints the reply

- to use, start with simulator.py first in a separate terminal
- if it isn't running, this script prints a TEST ERROR
"""

from transports import InstrumentError, InvalidResponse, TCPTransport
from timing import sample_periodically, wait_until_ready
import queue, threading
from monitoring import monitor_status, measure_current
from retry import retry_operation

from settings import load_settings

settings = load_settings()
HOST = settings["communication"]["host"]
PORT = settings["communication"]["port"]
TIMEOUT_S = settings["communication"]["timeout_seconds"]

# identity of instrument you're connected to, it's the response to *IDN? query
def parse_identity(response: str) -> list[str]:
    # check for four non-empty parts: maker, model, serial, version
    parts = response.split(",")
    if len(parts) != 4 or not all(parts):
        raise InvalidResponse(f"Invalid identity: {response!r}")
    return parts

# help retry connection and make query
# reconnect on each attempt bc transport closes itself after a timeout
def connect_and_query(transport, command: str) -> str:
    transport.connect() # closes any old connection first
    return transport.query(command)

def main():
    transport = TCPTransport(HOST, PORT, TIMEOUT_S)
    try:
        # -- TEST 1. identity query --
        identity = parse_identity(
            retry_operation(lambda: connect_and_query(transport, "*IDN?")) # querying identity is idempotent
        )
        print("Connected to:", identity)

        wait_until_ready(lambda: transport.query("STATUS?")) # every 0.1 second, asks for ECU to be READY; if 3 seconds pass, stop with error
        
        # -- TEST 2. multithreading queries! --
        # each thread has its own TCPTransport so there are 3 connections, simulator sees 3 clients (which take turns quickly and look like they're working at the same time)
        # don't use retries here because it'll mess up timing
        stop = threading.Event()
        events = queue.Queue()
        # thread 1
        monitor = threading.Thread(
            target=monitor_status,
            args=(TCPTransport(HOST, PORT, TIMEOUT_S), stop, events),
        )
        # thread 2
        measure_curr = threading.Thread(                                   # 1. create
            target=measure_current,
            args=(TCPTransport(HOST, PORT, TIMEOUT_S), stop, events),
        )
        monitor.start()
        measure_curr.start()

        # thread 3, main program, works at same time as other threads
        try: 
            samples = sample_periodically(
                lambda: float(transport.query("VOLTAGE?")), period=0.1, count=10
            )
        finally:
            stop.set() # ask both threads to finish
            monitor.join() 
            measure_curr.join() 

        while not events.empty():
            print("Monitor:", events.get())
    except ValueError as exc:
        raise InvalidResponse("Invalid Response") from exc
    except InstrumentError as exc:
        print("TEST ERROR:", exc)
    finally:
        transport.close() # runs whether or not the query worked

if __name__ == "__main__":
    main()
