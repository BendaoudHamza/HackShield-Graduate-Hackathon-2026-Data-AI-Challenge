import pytest


@pytest.fixture(autouse=True)
def tests_do_not_load_weights_or_network(monkeypatch):
    """Keep service unit tests independent from the optional model artifact."""
    monkeypatch.setattr("app.main.load_inference_engine", lambda _settings: None)
