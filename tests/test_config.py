import pytest
from fastapi.testclient import TestClient

from config import (
    ConfigurationError,
    get_connect_timeout,
    get_database_url,
)
from main import app


def test_missing_database_url_is_rejected():
    with pytest.raises(ConfigurationError, match="DATABASE_URL is not set"):
        get_database_url()


def test_blank_database_url_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "   ")
    with pytest.raises(ConfigurationError):
        get_database_url()


def test_invalid_database_url_error_does_not_echo_the_value(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "not a url secretpw")
    with pytest.raises(ConfigurationError) as excinfo:
        get_database_url()
    assert "secretpw" not in str(excinfo.value)


def test_valid_database_url_is_returned(monkeypatch):
    url = "postgresql://user:pw@localhost:5432/db"
    monkeypatch.setenv("DATABASE_URL", url)
    assert get_database_url() == url


def test_connect_timeout_default():
    assert get_connect_timeout() == 5


@pytest.mark.parametrize("value", ["1", "10", "60"])
def test_connect_timeout_valid_values(monkeypatch, value):
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", value)
    assert get_connect_timeout() == int(value)


@pytest.mark.parametrize("value", ["0", "61", "-1", "abc", "1.5"])
def test_connect_timeout_invalid_values(monkeypatch, value):
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", value)
    with pytest.raises(ConfigurationError):
        get_connect_timeout()


def test_app_fails_fast_at_startup_without_configuration():
    with pytest.raises(ConfigurationError):
        with TestClient(app):
            pass


def test_app_starts_with_valid_configuration(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://user:pw@localhost:5432/db"
    )
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_request_time_configuration_error_is_a_generic_500(client):
    response = client.get("/observations/AV-1")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
