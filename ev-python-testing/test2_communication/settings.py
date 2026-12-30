from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).parent / "config.yaml"

def load_settings(path: str | Path = CONFIG_PATH) -> dict:
    with Path(path).open(encoding="utf-8") as file:
        return yaml.safe_load(file)