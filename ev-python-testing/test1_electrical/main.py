from datetime import datetime, timezone
from pathlib import Path
from config import load_config
from drivers import connected_instrument, create_multimeter
from exceptions import InstrumentError
from models import Measurement, ElectricalReport
import argparse
import logging
from log_setup import setup_logging
from report_writer import save_measurements, save_report

# system specs & constants
CONFIG_PATH = Path(__file__).parent / "config.json"
logger = logging.getLogger("electrical_tester")
RESULTS_DIR = Path(__file__).parent.parent / "results"

# caculating electrical properties
def calculate_power(
    voltage: float,
    current: float
) -> float:
    return voltage * current

def calculate_efficiency(
    power_out: float, 
    power_in: float
) -> float:
    if power_in == 0:
        raise ValueError("Input power cannot be zero.")
    efficiency = power_out / power_in * 100
    if efficiency > 100.0:
        raise ValueError("Efficiency can not be above 100%: measurement error from wrong sign or bad calibration.")
    return efficiency

def caculate_voltage_dev(
    measured_v: float, 
    nominal_v: float
) -> float:
    return measured_v - nominal_v

def within_limits(
    value: float,
    lower: float,
    upper: float
) -> bool:
    return lower <= value <= upper

# allow command line access
def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Automated electrical tester"
    )

    parser.add_argument(
        "--serial",
        required=True,
        help="DUT serial number"
    )

    parser.add_argument(
        "--config", 
        default=CONFIG_PATH, 
        help="Path to config file"
    )

    parser.add_argument(
        "--simulate",
        action="store_true"
    )

    parser.add_argument(
        "--output-dir",
        help="result output directory"
    )

    # tracks/logs progress
    parser.add_argument(
        "--verbose",
        action="store_true", 
        help="enable verbose output"
    )

    return parser.parse_args()

def main():
    # cli arguments
    args = parse_arguments()
    print("Testing:", args.serial) 
    print("Configuration:", args.config)
    print("Simulation:", args.simulate)

    setup_logging()
    logger.info("Starting test: %s", args.serial) # for report

    # loading limits from inputted config or default config    
    config = load_config(args.config)
    v_limits = config["test_limits"]["output_voltage"]
    if args.simulate:
        config["instrument"]["driver"] = "mock"

    logger.info("Connecting to DMM")
    # creating dmm & reading measurement
    dmm = create_multimeter(config["instrument"])
    try:
        with connected_instrument(dmm) as instrument:
            out_v = instrument.read_voltage()
        logger.info("Voltage measured: %.3f V", out_v)
    except InstrumentError as exc:
        logger.exception("Measurement failed")
        print("TEST ERROR:", exc)
        return

    voltage_deviation = caculate_voltage_dev(out_v, v_limits["nominal"])

    # sample voltage measurement
    voltage_m = Measurement(
        name="Output voltage",
        value=out_v,
        unit=v_limits["unit"],
        lower=v_limits["lower"],
        upper=v_limits["upper"],
        timestamp=datetime.now(timezone.utc),
    )

    report = ElectricalReport(
        serial_number=args.serial, 
        measurements=[voltage_m]
    )

    # print & log results
    print(report.serial_number, "PASS" if report.passed else "FAIL")
    logger.info("Result: %s", "PASS" if report.passed else "FAIL") # log also

    print(f"Output Voltage Measured: {out_v}")
    print(f"Deviation from Nominal Voltage: {voltage_deviation}")

    # save results to report
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = f"{args.serial}_{stamp}"
    save_measurements(report.measurements, RESULTS_DIR / f"{base}.csv")
    save_report(report, RESULTS_DIR / f"{base}.json")
    logger.info("Results saved: %s", base)
    
if __name__ == "__main__":
    main()