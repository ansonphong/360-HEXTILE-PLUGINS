"""The APP library gate is the only HTTP response safe to resend."""

import asyncio
import io
import json
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))

import hextile_client  # noqa: E402
from hextile_client import Client, HextileClientError  # noqa: E402


LIBRARY_LOADING = b'{"detail":{"code":"library_loading"}}'
ROUTE = "/api/workflows/run"


def http_error(status, body):
    return urllib.error.HTTPError(ROUTE, status, "Unavailable", {}, io.BytesIO(body))


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=100.0)

    def sleep(seconds):
        clock.now += seconds

    clock.monotonic = lambda: clock.now
    clock.sleep = Mock(side_effect=sleep)
    monkeypatch.setattr(hextile_client, "time", clock)
    return clock


def test_resends_same_post_after_library_gate(clock):
    response = io.BytesIO(b'{"accepted":true}')
    response.status = 200
    opener = Mock(side_effect=[http_error(503, LIBRARY_LOADING), response])
    client = Client(opener=opener)

    assert client.post_json(ROUTE, {"prompt": "test"}) == {"accepted": True}
    assert opener.call_count == 2
    first, second = (call.args[0] for call in opener.call_args_list)
    assert first.full_url == second.full_url
    assert first.get_method() == second.get_method() == "POST"
    assert first.data == second.data
    assert json.loads(second.data) == {"prompt": "test"}
    clock.sleep.assert_called_once()


@pytest.mark.parametrize("last_attempt_times_out", [False, True])
def test_library_gate_stops_at_overall_deadline(clock, last_attempt_times_out):
    timeouts = []

    def opener(req, *, timeout):
        timeouts.append(timeout)
        clock.now += min(10.0, timeout)
        if timeout < 10.0 and last_attempt_times_out:
            raise urllib.error.URLError(TimeoutError("timed out"))
        raise http_error(503, LIBRARY_LOADING)

    client = Client(opener=opener, timeout=12.0)

    with pytest.raises(HextileClientError, match="still loading its library") as caught:
        client.get_json(ROUTE)

    assert caught.value.status_code == 503
    assert caught.value.code == "library_loading"
    assert clock.now == pytest.approx(130.0)
    assert timeouts[:2] == [12.0, 12.0]
    assert len(timeouts) == 3
    assert timeouts[2] == pytest.approx(10.0 - sum(call.args[0] for call in clock.sleep.call_args_list))


@pytest.mark.parametrize(("status", "body"), [
    (503, b'{"detail":"Service unavailable"}'),
    (503, b'{"code":"library_loading"}'),
    (503, b'not JSON'),
    (503, b'{"detail":{"code":"library_load_failed"}}'),
    (500, LIBRARY_LOADING),
])
def test_other_http_failures_surface_without_resend(clock, status, body):
    opener = Mock(side_effect=http_error(status, body))
    client = Client(opener=opener)

    with pytest.raises(HextileClientError, match=f"HTTP {status}") as caught:
        client.get_json(ROUTE)

    assert caught.value.status_code == status
    assert caught.value.body == body.decode()
    opener.assert_called_once()
    clock.sleep.assert_not_called()


def test_cancellation_after_library_gate_propagates(clock):
    opener = Mock(side_effect=[http_error(503, LIBRARY_LOADING), asyncio.CancelledError()])

    with pytest.raises(asyncio.CancelledError):
        Client(opener=opener).get_json(ROUTE)

    assert opener.call_count == 2


def test_long_operation_first_attempt_keeps_its_own_timeout(clock):
    response = io.BytesIO(b'{"ok":true}')
    response.status = 200
    opener = Mock(return_value=response)
    client = Client(opener=opener)

    assert client.post_json(ROUTE, {}, timeout=hextile_client.LONG_OPERATION_TIMEOUT_S) == {"ok": True}
    assert opener.call_args.kwargs["timeout"] == hextile_client.LONG_OPERATION_TIMEOUT_S


def test_write_timeout_after_gate_keeps_its_real_error(clock):
    calls = []

    def opener(req, *, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            clock.now += 10.0
            raise http_error(503, LIBRARY_LOADING)
        clock.now += timeout
        raise urllib.error.URLError(TimeoutError("timed out"))

    client = Client(opener=opener, timeout=60.0)
    with pytest.raises(HextileClientError) as caught:
        client.post_json(ROUTE, {"prompt": "x"})
    assert caught.value.code != "library_loading"
    assert len(calls) == 2
