import csv
import json
from pathlib import Path

from models import ElectricalReport, Measurement

# csv
def save_measurements(
    measurements: list[Measurement],
    path: str
) -> None:

    output = Path(path)
    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with output.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "name",
            "value",
            "unit",
            "lower",
            "upper",
            "passed",
            "timestamp"
        ])

        for m in measurements:
            writer.writerow([
                m.name,
                m.value,
                m.unit,
                m.lower,
                m.upper,
                m.passed,
                m.timestamp.isoformat()
            ])

# json
def save_report(report: ElectricalReport, path: str) -> None:
    data = {
        "serial_number": report.serial_number,
        "overall_pass": report.passed,
        "measurements": [
            {
                "name": m.name,
                "value": m.value,
                "unit": m.unit,
                "lower": m.lower,
                "upper": m.upper,
                "passed": m.passed,
                "timestamp": m.timestamp.isoformat()
            }
            for m in report.measurements
        ]
    }

    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)