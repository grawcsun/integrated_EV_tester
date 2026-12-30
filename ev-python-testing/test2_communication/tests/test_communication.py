import queue, struct, threading
import pytest
import client, heartbeat, monitoring, retry, settings, simulator, state_machine, telemetry
from can_transport import CANTransport
from timing import sample_periodically, wait_until_ready
from transports import (CANFrame, InstrumentError, InstrumentTimeout, InvalidResponse,
                        MockTransport, SerialTransport, TCPTransport)

@pytest.fixture
def port(): # runs simulator.py on a free port, then stops it
    with simulator.SimulatorServer(("127.0.0.1", 0), simulator.InstrumentHandler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server.server_address[1]
        server.shutdown()

def ask(transport, command): # returns the reply, or the type of error raised
    try:
        return client.connect_and_query(transport, command)
    except InstrumentError as exc:
        return type(exc)
    finally:
        transport.close()

# simulator.py + TCPTransport: every command gives the right reply or error
@pytest.mark.parametrize("command, expected", [
    ("*IDN?", "SIMULATED,ECU,001,1.0"), ("VOLTAGE?", "12.04"), ("CURRENT?", "0.85"),
    ("STATUS?", "READY"), ("unknown", "ERROR"), ("TEST:INVALID?", "###"),
    ("TEST:DELAY?", InstrumentTimeout), ("TEST:SILENT?", InstrumentTimeout),
    ("TEST:DISCONNECT?", InstrumentError)])
def test_simulator(port, command, expected):
    assert ask(TCPTransport("127.0.0.1", port, timeout=0.3), command) == expected

# transports.py: serial loopback echoes, mock replies, a closed port is an error
def test_other_transports():
    assert ask(SerialTransport("loop://", timeout=0.3), "STATUS?") == "STATUS?"
    assert ask(MockTransport({"STATUS?": "READY"}), "STATUS?") == "READY"
    assert ask(TCPTransport("127.0.0.1", 1), "STATUS?") == InstrumentError

# client.py: the whole program runs, and a bad identity is rejected
def test_client(port, monkeypatch, capsys):
    monkeypatch.setattr(client, "PORT", port)
    client.main()
    output = capsys.readouterr().out
    assert "Connected to" in output and "0.85" in output and "ERROR" not in output
    with pytest.raises(InvalidResponse):
        client.parse_identity("###")

# can_transport.py: skips other IDs, and times out if the ID never comes
def test_can():
    sender, receiver = CANTransport("virtual", "test"), CANTransport("virtual", "test")
    sender.connect(), receiver.connect()
    sender.send(CANFrame(0x1, b"other")), sender.send(CANFrame(0x2, b"mine"))
    assert receiver.receive(0x2) == CANFrame(0x2, b"mine")
    with pytest.raises(InstrumentTimeout):
        receiver.receive(0x2, timeout=0.1)
    sender.close(), receiver.close()

# retry.py: tries again after a timeout, but gives up after the last attempt
def test_retry():
    replies = iter(["late", "OK", "late", "late"])
    def operation():
        if (reply := next(replies)) == "OK":
            return reply
        raise InstrumentTimeout(reply)
    assert retry.retry_operation(operation, attempts=2, delay=0) == "OK"
    with pytest.raises(InstrumentTimeout):
        retry.retry_operation(operation, attempts=2, delay=0)

# timing.py: waits until READY or gives up, and spaces samples evenly
def test_timing():
    statuses = iter(["BOOTING", "READY"])
    wait_until_ready(lambda: next(statuses), interval=0)
    with pytest.raises(InstrumentTimeout):
        wait_until_ready(lambda: "BOOTING", timeout=0.05, interval=0.01)
    times = [seconds for seconds, _ in sample_periodically(lambda: 1, 0.05, 3)]
    assert times == pytest.approx([0, 0.05, 0.1], abs=0.03)

# heartbeat.py expires after its timeout; settings.py loads config.yaml
def test_heartbeat_and_settings():
    monitor = heartbeat.HeartbeatMonitor(0.5)
    assert monitor.expired(10.0) # nothing received yet
    monitor.update(10.0)
    assert not monitor.expired(10.4) and monitor.expired(10.6)
    assert {"communication", "ecu", "retry"} <= settings.load_settings().keys()

# monitoring.py: readings and errors both reach the queue
@pytest.mark.parametrize("reply, label", [("0.85", "current"), ("###", "current error")])
def test_monitoring(reply, label):
    stop, events = threading.Event(), queue.Queue()
    stop.wait = lambda _: stop.set() # stop after one loop
    monitoring.measure_current(MockTransport({"CURRENT?": reply}), stop, events)
    assert events.get()[0] == label

# state_machine.py: healthy ECU passes, 9 V fails, silent ECU is an error
@pytest.mark.parametrize("ecu, result", [(telemetry.simulate_ecu, "PASS"),
    (state_machine.simulate_bad_ecu, "FAIL"), (lambda transport, stop: None, "ERROR")])
def test_state_machine(ecu, result, monkeypatch, capsys):
    for name in ("simulate_ecu", "simulate_bad_ecu"): # whichever one main() uses
        monkeypatch.setattr(state_machine, name, ecu)
    state_machine.main()
    assert f"Result: {result}" in capsys.readouterr().out

# telemetry.py: sends two frames; the second one causes the expected fault
def frame(counter, status=0, millivolts=12040):
    return struct.pack(telemetry.LAYOUT, counter, status, millivolts)

@pytest.mark.parametrize("gap, second, expected", [
    (0.1, frame(1), "PASS (0 faults)"), (0.1, frame(2), "1 frame(s) missing"),
    (0.2, frame(1), "late"), (0, frame(1), "early"), (0.1, frame(0), "stale"),
    (0.1, b"\x01", "wrong length"), (0.1, frame(1, millivolts=60000), "invalid payload"),
    (0.1, frame(1, status=1), "ECU reports fault"), (0.8, frame(1), "heartbeat lost")])
def test_telemetry(gap, second, expected, monkeypatch, tmp_path, capsys):
    def ecu(transport, stop, **_):
        transport.send(CANFrame(telemetry.TELEMETRY_ID, frame(0)))
        stop.wait(gap)
        transport.send(CANFrame(telemetry.TELEMETRY_ID, second))
    for name, value in {"simulate_ecu": ecu, "simulate_steady_ecu": ecu,
                        "RESULTS_DIR": tmp_path, "RUN_TIME_S": gap + 0.25}.items():
        monkeypatch.setattr(telemetry, name, value)
    telemetry.main()
    assert expected in capsys.readouterr().out
    saved = next(tmp_path.glob("*.csv")).read_text()
    assert "receiver,0,0,12.04" in saved and "battery,,,400.0,42" in saved # both were saved
