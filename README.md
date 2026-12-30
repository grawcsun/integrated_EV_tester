# Integrated EV Tester

Practice projects for testing electric vehicle (EV) electronics. Everything runs on simulated instruments and a simulated vehicle computer (ECU), so no hardware is needed.

## Projects

The code is in [ev-python-testing](ev-python-testing/):

- **[Test 1: Electrical](ev-python-testing/test1_electrical/):** Checks that the low-voltage output of a DC/DC converter is within its limits, then saves the results
- **[Test 2: Communication](ev-python-testing/test2_communication/):** Exchanges messages with a simulated ECU over TCP and CAN, and detects faults such as late, missing or invalid messages
- **[Test 3: Data acquisition](ev-python-testing/test3_daq/):** Planned

See the [ev-python-testing README](ev-python-testing/README.md) for what each file does and the concepts behind it.

## Getting started

```
cd ev-python-testing
python -m pip install -r requirements.txt

python test1_electrical/main.py --serial DUT0001 --simulate
python test2_communication/telemetry.py
python -m pytest -v
```

`telemetry.py` is expected to report FAIL, because its simulated ECU misbehaves on purpose to show that faults are detected.
