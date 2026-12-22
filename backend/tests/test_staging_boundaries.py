import datetime
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import make_url
from sqlalchemy.exc import OperationalError

from app.db import session
from app.main import app as api
from app.origin_guard import OriginGuard

ORIGIN = "https://staging.example.com"


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    for key in ("APP_ENV", "COPILOT_PUBLIC_ORIGIN", "COPILOT_DB_CA_FILE"):
        monkeypatch.delenv(key, raising=False)


def browser_app():
    app = FastAPI()
    app.add_middleware(OriginGuard)

    @app.api_route("/probe", methods=["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"])
    def probe():
        return {"reached": True}

    return app


@pytest.mark.parametrize("mode", ["staging", "production"])
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_mutations_require_one_exact_origin(monkeypatch, mode, method):
    monkeypatch.setenv("APP_ENV", mode)
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", ORIGIN)
    with TestClient(browser_app()) as client:
        for origin in (
            None,
            "null",
            "http://staging.example.com",
            ORIGIN + ".evil.test",
            ORIGIN + "/",
        ):
            headers = {} if origin is None else {"Origin": origin}
            headers.update(
                {"Host": "staging.example.com", "X-Forwarded-Host": "staging.example.com"}
            )
            response = client.request(method, "/probe", headers=headers)
            assert response.status_code == 403
            assert response.json() == {"detail": "Request origin is not allowed"}
        assert client.request(method, "/probe", headers={"Origin": ORIGIN}).status_code == 200
        assert (
            client.request(
                method, "/probe", headers=[("Origin", ORIGIN), ("Origin", ORIGIN)]
            ).status_code
            == 403
        )


def test_reads_and_local_development_remain_available(monkeypatch):
    with TestClient(browser_app()) as client:
        assert client.post("/probe").status_code == 200
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", ORIGIN)
    with TestClient(browser_app()) as client:
        for method in ("GET", "HEAD", "OPTIONS"):
            assert client.request(method, "/probe").status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "",
        "*",
        "http://example.com",
        ORIGIN + "/",
        ORIGIN + ":443",
        "https://user:secret@example.com",
    ],
)
def test_invalid_origin_prevents_startup(monkeypatch, origin):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", origin)
    with pytest.raises(ValueError, match="canonical HTTPS origin") as error:
        with TestClient(browser_app()):
            pass
    assert "secret" not in str(error.value)


def test_unknown_mode_fails_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "stagign")
    with pytest.raises(ValueError, match="APP_ENV"):
        with TestClient(browser_app()):
            pass
    with pytest.raises(ValueError, match="APP_ENV"):
        session.create_database_engine(make_url("postgresql+psycopg://user:fake@db/app"))


@pytest.fixture
def ca_file(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic test CA")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = tmp_path / "synthetic-ca.pem"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return path


@pytest.fixture
def deployed_api(monkeypatch, ca_file):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("COPILOT_DB_CA_FILE", str(ca_file))
    monkeypatch.setenv("PGHOST", "compose")
    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-private")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    session.get_engine.cache_clear()
    # Build middleware under the test configuration, then restore the local stack.
    monkeypatch.setattr(api, "middleware_stack", None)
    yield api
    session.get_engine.cache_clear()


@pytest.mark.parametrize("mode", ["staging", "production"])
@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "invalid-synthetic-private",
        "postgresql://user@db/app",
        "postgresql://:synthetic-private@db/app",
        "postgresql://user:%20@db/app",
        "postgresql://user:synthetic-private@db/app?password=other",
        "postgresql://user:synthetic-private@db/app?user=other",
        "postgresql://user:synthetic-private@db/app?dbname=other",
    ],
)
def test_deployed_startup_requires_explicit_secret(deployed_api, monkeypatch, mode, value):
    monkeypatch.setenv("APP_ENV", mode)
    if value is not None:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(ValueError, match="DATABASE_URL secret") as error:
        with TestClient(deployed_api):
            pytest.fail("Invalid configuration reached startup")
    assert "synthetic-private" not in str(error.value)


def test_deployed_startup_checks_ca(deployed_api, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:synthetic-private@db/app")
    monkeypatch.delenv("COPILOT_DB_CA_FILE")
    with pytest.raises(ValueError, match="verified database TLS"):
        with TestClient(deployed_api):
            pytest.fail("Missing CA reached startup")


def test_deployed_outage_affects_readiness_only(deployed_api, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:synthetic%40private@db/app")
    attempts = []

    def unavailable(*args, **kwargs):
        attempts.append(True)
        raise OperationalError("", {}, Exception("synthetic-private"))

    monkeypatch.setattr("sqlalchemy.engine.Engine.connect", unavailable)
    with TestClient(deployed_api) as client:
        assert session.get_engine().url.password == "synthetic@private"
        assert client.get("/api/health").status_code == 200
        assert not attempts
        response = client.get("/api/ready")
        assert response.status_code == 503
        assert "synthetic-private" not in response.text
        assert attempts


@pytest.mark.parametrize("mode", ["staging", "production"])
def test_driver_receives_non_overridable_verified_tls(monkeypatch, ca_file, mode):
    monkeypatch.setenv("APP_ENV", mode)
    monkeypatch.setenv("COPILOT_DB_CA_FILE", str(ca_file))
    captured = {}

    def capture(url, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(session, "create_engine", capture)
    session.create_database_engine(
        make_url(
            "postgresql+psycopg://user:fake@db.example.com/app?sslrootcert=ignored&gssencmode=prefer"
        )
    )
    args = captured["connect_args"]
    assert args["sslmode"] == "verify-full"
    assert args["sslrootcert"] == str(ca_file)
    assert args["gssencmode"] == "disable"
    assert args["connect_timeout"] == 3
    assert captured["hide_parameters"]


@pytest.mark.parametrize(
    "query",
    [
        "sslmode=disable",
        "sslmode=require",
        "sslmode=verify-ca",
        "host=other",
        "hostaddr=127.0.0.1",
        "service=other",
        "servicefile=other",
    ],
)
def test_tls_downgrade_and_connection_overrides_rejected(monkeypatch, ca_file, query):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_DB_CA_FILE", str(ca_file))
    with pytest.raises(ValueError, match="verified database TLS") as error:
        session.create_database_engine(make_url(f"postgresql+psycopg://user:secret@db/app?{query}"))
    assert "secret" not in str(error.value)


def test_missing_and_invalid_ca_fail_before_connection(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "staging")
    invalid = tmp_path / "bad.pem"
    invalid.write_text("not a certificate")
    for path in ("", "relative.pem", str(tmp_path / "missing.pem"), str(invalid), str(tmp_path)):
        monkeypatch.setenv("COPILOT_DB_CA_FILE", path)
        with pytest.raises(ValueError, match="verified database TLS"):
            session.create_database_engine(make_url("postgresql+psycopg://user:secret@db/app"))


@pytest.mark.parametrize("host", [None, "/tmp", "%2Ftmp", "db,other"])
def test_socket_and_multiple_hosts_cannot_bypass_tls(monkeypatch, ca_file, host):
    from sqlalchemy import URL

    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_DB_CA_FILE", str(ca_file))
    with pytest.raises(ValueError, match="verified database TLS"):
        session.create_database_engine(URL.create("postgresql+psycopg", host=host, database="app"))


@pytest.mark.parametrize(
    "host",
    [
        "db..example",
        "db.-test",
        "db-.example",
        "a" * 64 + ".test",
        ".".join(["b" * 63] * 4),
        "db:0",
        "db:65536",
    ],
)
def test_invalid_database_endpoint_rejected_offline_and_at_runtime(monkeypatch, ca_file, host):
    from check_environment import valid_database_url

    value = f"postgresql+psycopg://user:synthetic@{host}/app"
    assert not valid_database_url(value)
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_DB_CA_FILE", str(ca_file))
    with pytest.raises(ValueError, match="verified database TLS"):
        session.create_database_engine(make_url(value))


@pytest.mark.parametrize("trusted,matching", [(True, True), (False, True), (True, False)])
def test_real_driver_checks_ca_and_hostname(monkeypatch, tmp_path, ca_file, trusted, matching):
    """A local synthetic PostgreSQL SSL negotiation; no real DB or external calls."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic TLS server")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost" if matching else "other.invalid")]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = tmp_path / "server.pem", tmp_path / "server.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    startup = threading.Event()
    errors = []
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)

        def serve():
            try:
                connection, _ = listener.accept()
                with connection:
                    connection.settimeout(5)
                    request = b""
                    while len(request) < 8:
                        chunk = connection.recv(8 - len(request))
                        assert chunk, "Client closed before SSL negotiation"
                        request += chunk
                    assert request == b"\x00\x00\x00\x08\x04\xd2\x16\x2f"
                    connection.sendall(b"S")
                    try:
                        with context.wrap_socket(connection, server_side=True) as secured:
                            # libpq checks the hostname after the TLS handshake, before
                            # sending its PostgreSQL startup message (and any credentials).
                            if secured.recv(1):
                                startup.set()
                    except ssl.SSLError:
                        pass  # The negative cases deliberately reject the certificate.
                    except ConnectionResetError as error:
                        # Windows can reset the socket when libpq rejects the test CA.
                        if trusted or getattr(error, "winerror", None) != 10054:
                            raise
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        monkeypatch.setenv("APP_ENV", "staging")
        monkeypatch.setenv("COPILOT_DB_CA_FILE", str(cert_path if trusted else ca_file))
        url = make_url(f"postgresql+psycopg://user:fake@localhost:{listener.getsockname()[1]}/app")
        engine = session.create_database_engine(url)
        try:
            # Successful TLS is followed by deliberate close: this is not a SQL server.
            with pytest.raises(OperationalError) as failure:
                engine.connect()
            if not trusted:
                assert "certificate verify failed" in str(failure.value.orig).lower()
        finally:
            engine.dispose()
            thread.join(6)
        assert not thread.is_alive()
        assert not errors
        assert startup.is_set() == (trusted and matching)


@pytest.mark.parametrize("mode", ["staging", "production"])
@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", "", "same-origin, cross-site"])
def test_conflicting_browser_metadata_blocks_writes(monkeypatch, mode, site):
    monkeypatch.setenv("APP_ENV", mode)
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", ORIGIN)
    with TestClient(browser_app()) as client:
        headers = {"Origin": ORIGIN, "Sec-Fetch-Site": site}
        assert client.post("/probe", headers=headers).status_code == 403
        assert client.get("/probe", headers=headers).status_code == 200


def test_fetch_metadata_cannot_replace_origin_or_repeat(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("COPILOT_PUBLIC_ORIGIN", ORIGIN)
    site = ("Sec-Fetch-Site", "same-origin")
    with TestClient(browser_app()) as client:
        assert client.post("/probe", headers=[site]).status_code == 403
        headers = [("Origin", ORIGIN), site]
        assert client.post("/probe", headers=headers).status_code == 200
        assert client.post("/probe", headers=[*headers, site]).status_code == 403
