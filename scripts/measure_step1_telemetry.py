"""Local telemetry cost, with real run sinks; no provider calls."""
import contextvars
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from backend.ai import diagnostics, progress, runs
from backend.qito.timing import record


def measure(workers=4, iterations=10000):
    def trial(enabled):
        with diagnostics.run():
            run = runs.Run("benchmark", "local")
            token = progress.bind(run)
            try:
                def work():
                    for _ in range(iterations):
                        if enabled:
                            record("benchmark", 0.1)

                start = time.perf_counter_ns()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = [pool.submit(contextvars.copy_context().run, work)
                               for _ in range(workers)]
                    for future in futures:
                        future.result()
                elapsed = time.perf_counter_ns() - start
                if enabled:
                    assert run.qito["timing_counts"]["benchmark"] == workers * iterations
                return elapsed / (workers * iterations)
            finally:
                progress._sink.reset(token)

    samples = [trial(True) - trial(False) for _ in range(5)]
    return {"workers": workers, "events_per_trial": workers * iterations,
            "median_incremental_ns_per_event": statistics.median(samples), "samples_ns": samples}


if __name__ == "__main__":
    print(json.dumps([measure(1), measure(4)], indent=2))
