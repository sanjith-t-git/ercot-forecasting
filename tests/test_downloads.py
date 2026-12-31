"""Downloads try again when a server does not answer, and give up in the end."""
import pytest
import requests

from ercot import api, weather


class Reply:
    status_code = 200
    headers: dict = {}

    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True}


class Server:
    """Fails with each given error in turn, then answers."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return Reply()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)


@pytest.fixture
def client(monkeypatch):
    for k in ("ERCOT_API_KEY", "ERCOT_USERNAME", "ERCOT_PASSWORD"):
        monkeypatch.setenv(k, "test")
    c = api.ErcotAPI()
    monkeypatch.setattr(c, "_id_token", lambda: "token")
    return c


def test_weather_retries_after_no_answer(monkeypatch):
    server = Server(requests.ReadTimeout(), requests.ConnectionError())
    monkeypatch.setattr(weather.requests, "get", server)
    assert weather._call("https://example.test", {}) == {"ok": True}
    assert server.calls == 3


def test_weather_gives_up(monkeypatch):
    server = Server(*[requests.ReadTimeout() for _ in range(20)])
    monkeypatch.setattr(weather.requests, "get", server)
    with pytest.raises(requests.ReadTimeout):
        weather._call("https://example.test", {})
    assert server.calls == 6


def test_ercot_retries_after_no_answer(monkeypatch, client):
    server = Server(requests.ReadTimeout(), requests.ConnectionError())
    monkeypatch.setattr(client.session, "get", server)
    assert client.get("report") == {"ok": True}
    assert server.calls == 3


def test_ercot_retries_after_sign_in_timeout(monkeypatch, client):
    sign_in = Server(requests.ReadTimeout())
    monkeypatch.setattr(client, "_id_token", sign_in)
    monkeypatch.setattr(client.session, "get", Server())
    assert client.get("report") == {"ok": True}
    assert sign_in.calls == 2


def test_ercot_gives_up(monkeypatch, client):
    server = Server(*[requests.ReadTimeout() for _ in range(20)])
    monkeypatch.setattr(client.session, "get", server)
    with pytest.raises(requests.ReadTimeout):
        client.get("report")
    assert server.calls == client.MAX_NO_ANSWER
