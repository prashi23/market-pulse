import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

from market_pulse import db
from market_pulse.seed import write_seed


@dataclass
class Text:
    text: str
    type: str = "text"


@dataclass
class Response:
    content: list[Any]
    stop_reason: str = "end_turn"


class FakeMessages:
    def __init__(self, outputs: list[Any]):
        self.outputs = list(outputs)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        out = self.outputs.pop(0)
        if isinstance(out, Response):
            return out
        return Response([Text(json.dumps(out))])


class FakeClient:
    def __init__(self, outputs: list[Any]):
        self.messages = FakeMessages(outputs)
        self.beta = type("Beta", (), {"messages": self.messages})()


@dataclass
class FakeValkey:
    store: dict = field(default_factory=dict)
    hashes: dict = field(default_factory=dict)

    def get(self, k):
        return self.store.get(k)

    def setex(self, k, ttl, v):
        self.store[k] = v

    def hset(self, name, k, v):
        self.hashes.setdefault(name, {})[k] = v

    def hget(self, name, k):
        return self.hashes.get(name, {}).get(k)

    def hgetall(self, name):
        return dict(self.hashes.get(name, {}))


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("data")
    write_seed(path, end=date(2026, 12, 3))
    return path


@pytest.fixture
def con(data_dir):
    return db.connect(data_dir)
