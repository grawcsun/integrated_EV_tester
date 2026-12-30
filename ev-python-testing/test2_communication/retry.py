import time
from collections.abc import Callable
from transports import InstrumentTimeout

def retry_operation(
    operation: Callable[[], str],
    attempts: int = 3,
    delay: float = 0.2
) -> str:

    for attempt in range(attempts):
        try:
            return operation()

        except InstrumentTimeout:
            if attempt == attempts - 1:
                raise

            time.sleep(delay)

    raise RuntimeError("Unexpected retry state")