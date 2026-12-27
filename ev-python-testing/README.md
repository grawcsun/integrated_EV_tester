## Test 1: Testing the low-voltage output of a hypothetical automotive DC/DC converter. The converter should produce approximately 12 V under specified conditions.

**Automotive DC/DC Converter:** In EVs, this essentially replaces a traditional gas car's alternator (generate electricity from engine rotation)!! It functions by taking high voltage (400 V to 800 V) from the main traction battery and converts it into a stable low voltage.
**Low-Voltage Output:** Most standard vehicle accessories (e.g. headlights, infotainment screens, windshield wipers, control modules) run on a 12 V system (usually kept between 13.5 V to 14.5 V to keep the auxiliary 12 V battery charged).
**Under Specified Conditions:** Testing requires controlled parameters (like a specific high-voltage input level, ambient temperature, and an applied electrical load) to ensure the converter remains stable and accurate under real-world driving demands.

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

