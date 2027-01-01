## Test 1: Testing the low-voltage output of a hypothetical automotive DC/DC converter

The converter should produce approximately 12 V under specified conditions.

- **Automotive DC/DC Converter:** In EVs, this essentially replaces a traditional gas car's alternator (generate electricity from engine rotation)!! It functions by taking high voltage (400 V to 800 V) from the main traction battery and converts it into a stable low voltage.
- **Low-Voltage Output:** Most standard vehicle accessories (e.g. headlights, infotainment screens, windshield wipers, control modules) run on a 12 V system (usually kept between 13.5 V to 14.5 V to keep the auxiliary 12 V battery charged).
- **Under Specified Conditions:** Testing requires controlled parameters (like a specific high-voltage input level, ambient temperature, and an applied electrical load) to ensure the converter remains stable and accurate under real-world driving demands.

### My sample tester does the following:

- Identify DUT
- Connect to simulated instruments
- Get voltage and current measurements
- Calculate power
- Compare measurements against configurable limits
- Handle invalid measurements and instrument errors
- Save results
- Shut down safely
- Verify test software using pytest

### What each file does

**Program**

- `main.py`: Reads the output voltage, checks it against the limits, prints PASS or FAIL, and saves the results

**Measuring**

- `drivers.py`: Simulated and real (VISA) multimeters, and connecting to them safely
- `models.py`: Defines a measurement (value, unit, limits) and a report, and decides whether each one passed
- `exceptions.py`: Instrument error types, and checking that a voltage reply is a valid number

**Saving**

- `report_writer.py`: Saves the results as CSV and JSON files in `results/`
- `log_setup.py`: Sets up the log file, `results/electrical_test.log`

**Settings and tests**

- `config.json`: Values that can be changed, such as the test limits and which multimeter to use
- `config.py`: Loads `config.json`
- `test_sequence.py`: Empty for now
- `tests/test_evaluation.py`: Pytest tests

## Test 2: Testing communication with a simulated vehicle computer (ECU)

The tester should exchange messages reliably and notice when something goes wrong.

It practices two ways of communicating, with no hardware needed:
- **Question and answer over TCP:** the client asks (e.g. `VOLTAGE?`) and the simulated instrument replies
  - `client.py` -> `transports.py` -> TCP -> `simulator.py`
  - to run, from `ev-python-testing`:

    ```
    python test2_communication/simulator.py       # terminal 1, leave running
    python test2_communication/client.py          # terminal 2
    ```

- **Regular messages over CAN:** the simulated ECU and battery send telemetry on a virtual CAN bus while a monitor checks it
  - `telemetry.py`, `state_machine.py` -> `can_transport.py` -> virtual CAN bus
  - to run, from `ev-python-testing`:

    ```
    python test2_communication/telemetry.py
    python test2_communication/state_machine.py
    ```

`telemetry.py` is expected to report FAIL, because its simulated ECU misbehaves on purpose to prove that the monitor works

### How to test

From `ev-python-testing`:

```
python -m pip install -r requirements.txt
python -m pytest -v                           # all tests, simulator not needed
```

### What each file does

**Programs**

- `simulator.py`: Simulated instrument that answers questions over TCP, and can misbehave on purpose (`TEST:` commands)
- `client.py`: Connects to the simulator, checks its identity, then reads voltage, current and status at the same time
- `telemetry.py`: Simulated ECU and battery send CAN messages while a monitor looks for faults
- `state_machine.py`: Runs a CAN test step by step and gives PASS, FAIL or ERROR
- `main.py`: Small serial demo that sends a message to itself

**Sending messages**

- `transports.py`: TCP, serial and mock connections, plus the shared error types
- `can_transport.py`: CAN connection

**Helpers**

- `timing.py`: Waits until the ECU is ready, and takes evenly spaced readings
- `retry.py`: Tries again if a reply is late
- `heartbeat.py`: Works out whether the ECU has been silent for too long
- `monitoring.py`: Background jobs for `client.py`: checking status and reading current
- `settings.py`: Loads `config.yaml`

**Settings and tests**

- `config.yaml`: Values that can be changed, such as the port and timeouts
- `telemetry.dbc`: Describes the CAN messages: what each ID means and how to turn its bytes into values
- `telemetry.c`, `telemetry.h`: C version of `telemetry.dbc`, generated with `cantools`; for ECU firmware, not used by the Python code
- `tests/test_communication.py`: Pytest tests

### Python tester and C firmware

They sit on opposite ends of the CAN bus:

```
ECU (C firmware)  <--- CAN bus --->  PC (Python tester)
```

- **C firmware:** the program inside the ECU
  - Reads sensors, controls things and sends CAN messages
  - Runs on a small chip, often with very limited memory, and must react on time
  - Ships with the vehicle
- **Python tester:** the program that checks the ECU
  - Receives the messages and looks for faults
  - Runs on a computer, where small delays are usually fine
  - Stays in the lab or factory

There is no real firmware in this project: `simulate_ecu`, `simulate_steady_ecu` and `produce_battery` in `telemetry.py` pretend to be it.

### Why Test 1 uses PyVISA and Test 2 doesn't

They communicate with different kinds of device:

- **Test 1:** a multimeter, which is a lab instrument
  - Usually connected by USB, LAN or GPIB, through VISA
  - Uses `pyvisa`, in `test1_electrical/drivers.py`
- **Test 2:** an ECU, which is a vehicle computer
  - Connected by TCP, serial or CAN
  - Uses `socket`, `pyserial` and `python-can`, in `transports.py` and `can_transport.py`

VISA is a standard for lab equipment such as multimeters, oscilloscopes and power supplies. ECUs usually communicate over vehicle networks such as CAN instead, which PyVISA doesn't normally handle.

PyVISA can also use serial ports and plain TCP connections, but Test 2 handles those itself to show what happens underneath (opening, sending, timeouts and closing)

A real EV test setup often uses both at once: PyVISA to control the power supply and multimeter, and `python-can` to listen to the ECU. For example, the voltage the ECU reports over CAN can be compared with what the multimeter measures.

### When to use a DBC file

A DBC file is a dictionary for CAN messages.

- **Use one when:**
  - There are several CAN messages or signals
  - More than one program or person needs the same definitions, such as the firmware and the tester
  - The manufacturer or another team provides one
- **Skip it when:**
  - It isn't CAN, such as the text commands sent over TCP (`VOLTAGE?`)
  - It's a quick experiment with one or two messages, where `struct` is simpler
  - Only the raw bytes matter, such as checking that messages arrive at all

Python reads `telemetry.dbc` directly, using `cantools`. C firmware usually can't, so the file is converted to C code first. To do that, or to update the C files after changing the DBC, run this from `test2_communication`:

```
python -m cantools generate_c_source telemetry.dbc
```

### Concepts

- **Serial communication:** Communicate with a controller
  - `SerialTransport` in `transports.py`, `main.py`
- **TCP/IP:** Connect to networked instruments
  - `TCPTransport` in `transports.py`, `simulator.py`
- **USB communication:** Understand host/driver/device layers
  - Background only, not used in the code
- **Blocking/nonblocking:** Control how reads wait
  - Reads block, but only until their timeout
- **DBC files:** Describe CAN messages in one shared place
  - `telemetry.dbc`, used by `decode` in `telemetry.py`
- **Heartbeat:** Regular "I'm still alive" messages; if they stop, the ECU is considered lost
  - `heartbeat.py`, used by `monitor_health` in `telemetry.py`
- **Timeouts:** Prevent indefinite hangs
  - `transports.py`, `can_transport.py`
- **Polling:** Repeatedly check device state
  - `wait_until_ready` in `timing.py`
- **Event-driven communication:** React to incoming data
  - `receive_frames` in `telemetry.py` handles each message as it arrives
- **Threading:** Concurrent acquisition and monitoring
  - `client.py`, `telemetry.py`
- **Queues:** Transfer data safely between threads
  - `records` in `telemetry.py`, `events` in `client.py`
- **Synchronization:** Coordinate access and shutdown
  - The `stop` event and `join()` in `client.py` and `telemetry.py`
- **State machines:** Control test execution
  - `state_machine.py`
- **Retry policies:** Handle transient failures
  - `retry.py`
- **Resource cleanup:** Close ports, sockets and threads
  - `finally` blocks and `close()` methods
- **YAML:** Configure communication parameters
  - `config.yaml`, `settings.py`
- **Mocks:** Simulate disconnected/unresponsive ECU
  - `MockTransport` in `transports.py`
- **Pytest:** Verify timeout and recovery logic
  - `tests/test_communication.py`
- **Timing:** Measure message intervals accurately
  - `sample_periodically` in `timing.py`, `monitor_health` in `telemetry.py`
