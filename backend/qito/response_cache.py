"""Bounded, generation-local cache of contract-validated responses."""
import copy
import hashlib
import json
import threading
from collections import OrderedDict

VALIDATOR_VERSION = "2"


class ResponseCache:
    def __init__(self, capacity=64):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.capacity = capacity
        self._items = OrderedDict()
        self._flights: dict = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return copy.deepcopy(self._items[key])

    def put(self, key, value):
        with self._lock:
            self._store(key, value)

    def _store(self, key, value):
        self._items[key] = copy.deepcopy(value)
        self._items.move_to_end(key)
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def invalidate(self, key):
        with self._lock:
            self._items.pop(key, None)

    def clear(self):
        with self._lock:
            self._items.clear()

    def run_once(self, key, producer, check=lambda: None):
        """Return (value, shared); identical concurrent work is executed once."""
        while True:
            check()
            with self._lock:
                if key in self._items:
                    self._items.move_to_end(key)
                    return copy.deepcopy(self._items[key]), True
                flight = self._flights.get(key)
                if flight is None:
                    flight = threading.Event()
                    self._flights[key] = flight
                    leader = True
                else:
                    leader = False
            if not leader:
                while not flight.wait(0.05):
                    check()
                continue
            try:
                value = producer()
                with self._lock:
                    self._store(key, value)
                return value, False
            finally:
                with self._lock:
                    self._flights.pop(key, None)
                flight.set()


def request_key(prompt, provider, model, tokens, *, task="", schema=None, settings=(), scope=()):
    schema_hash = ""
    if schema is not None:
        schema_hash = hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()
    return (provider, model, tokens, hashlib.sha256(prompt.encode()).hexdigest(),
            task, schema_hash, VALIDATOR_VERSION, tuple(settings), tuple(scope))
