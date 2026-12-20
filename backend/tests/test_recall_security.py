import json
import socket
import httpx
import pytest

from app.core.config import get_settings
from tests.helpers import register_and_login


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, raw_text: str | None = None):
        self.status_code = status_code
        self._payload = payload
        self._raw_text = raw_text

    def json(self):
        if self._raw_text is not None:
            return json.loads(self._raw_text)
        return self._payload


def _setup_product(client, email: str = "recallsec@example.com"):
    headers, _ = register_and_login(client, email)
    prod = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Cordless Kettle",
            "brand": "Breville",
            "model_number": "BKE820",
        },
    )
    assert prod.status_code == 201
    return headers


def _set_recall_env(monkeypatch, *, url: str = "", key: str = "", source_name: str = "Configured Official Recall Feed"):
    monkeypatch.setenv("RECALL_API_URL", url)
    monkeypatch.setenv("RECALL_API_KEY", key)
    monkeypatch.setenv("RECALL_SOURCE_NAME", source_name)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _restore_recall_settings():
    yield
    get_settings.cache_clear()


def test_recall_missing_configuration_returns_unavailable(client, monkeypatch):
    headers = _setup_product(client, "recallmissing@example.com")
    _set_recall_env(monkeypatch, url="", key="")

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["status"] == "unavailable"
    assert data["source_name"] is None
    assert data["alerts"] == []
    assert client.get("/api/v1/health").json()["integrations"]["recall_configured"] is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://www.saferproducts.gov/RestWebServices/Recall",
        "ftp://www.saferproducts.gov/recalls",
        "https://user:pass@www.saferproducts.gov/RestWebServices/Recall",
        "https://evil-unverified-site.example.com/recalls",
        "not-a-url",
        "   ",
    ],
)
def test_recall_rejects_invalid_http_and_unapproved_urls_without_network_call(client, monkeypatch, bad_url):
    headers = _setup_product(client, "recallbadurl@example.com")
    _set_recall_env(monkeypatch, url=bad_url, key="secret-recall-key-do-not-leak")

    def _forbid_network(*args, **kwargs):
        raise AssertionError("httpx.Client must NOT be called for invalid/unapproved URLs")

    monkeypatch.setattr(httpx, "Client", _forbid_network)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["status"] == "unavailable"
    assert data["source_name"] is None
    assert data["alerts"] == []
    assert bad_url.strip() not in json.dumps(data) if bad_url.strip() else True
    assert "secret-recall-key-do-not-leak" not in json.dumps(data)
    assert client.get("/api/v1/health").json()["integrations"]["recall_configured"] is False


@pytest.mark.parametrize(
    "private_url",
    [
        "https://localhost/recalls",
        "https://api.localhost/recalls",
        "https://internal-service.local/recalls",
        "https://metadata.google.internal/computeMetadata/v1",
        "https://127.0.0.1/recalls",
        "https://10.0.0.12/recalls",
        "https://172.16.0.4/recalls",
        "https://192.168.1.10/recalls",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/recalls",
        "https://intranet/recalls",
    ],
)
def test_recall_rejects_private_and_local_addresses_preventing_ssrf(client, monkeypatch, private_url):
    headers = _setup_product(client, "recallssrf@example.com")
    _set_recall_env(monkeypatch, url=private_url)

    def _forbid_network(*args, **kwargs):
        raise AssertionError("httpx.Client must NOT be called for local/private addresses")

    monkeypatch.setattr(httpx, "Client", _forbid_network)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["status"] == "unavailable"
    assert data["alerts"] == []
    assert private_url not in json.dumps(data)


def test_recall_blocks_dns_rebinding_to_private_ip(client, monkeypatch):
    headers = _setup_product(client, "recalldns@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall")

    def _fake_getaddrinfo(host, port, type=None):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    def _forbid_network(*args, **kwargs):
        raise AssertionError("httpx.Client must NOT connect when DNS resolves to private/link-local IP")

    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo)
    monkeypatch.setattr(httpx, "Client", _forbid_network)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["status"] == "unavailable"
    assert data["alerts"] == []


def test_recall_valid_official_source_response_masks_internal_url_and_secret(client, monkeypatch):
    headers = _setup_product(client, "recallvalid@example.com")
    secret_endpoint = "https://www.saferproducts.gov/internal-proxy/v2/recalls"
    secret_key = "super-secret-recall-bearer-token"
    _set_recall_env(
        monkeypatch,
        url=secret_endpoint,
        key=secret_key,
        source_name="US CPSC Official Recall Feed",
    )

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=None: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )

    captured_kwargs = {}

    class _FakeClient:
        def __init__(self, **kwargs):
            captured_kwargs.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            assert url == secret_endpoint
            assert headers.get("Authorization") == f"Bearer {secret_key}"
            return _FakeResponse(
                200,
                payload={
                    "results": [
                        {
                            "RecallNumber": "CPSC-26-104",
                            "Title": "Breville BKE820 Kettle Thermal Switch Recall",
                            "URL": "https://www.cpsc.gov/Recalls/2026/breville-bke820",
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    serialized = json.dumps(data)

    assert captured_kwargs.get("follow_redirects") is False
    assert data["configured"] is True
    assert data["status"] == "checked"
    assert data["source_name"] == "US CPSC Official Recall Feed"
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["recall_id"] == "CPSC-26-104"
    assert data["alerts"][0]["url"] == "https://www.cpsc.gov/Recalls/2026/breville-bke820"
    assert data["alerts"][0]["source"] == "US CPSC Official Recall Feed"
    assert secret_endpoint not in serialized
    assert secret_key not in serialized


@pytest.mark.parametrize("status_code", [302, 401, 403, 404, 429, 500])
def test_recall_non_200_responses_return_unavailable(client, monkeypatch, status_code):
    headers = _setup_product(client, f"recallhttp{status_code}@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall", key="api-secret-xyz")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])

    class _ErrorClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            return _FakeResponse(status_code, payload={"error": "upstream error"})

    monkeypatch.setattr(httpx, "Client", _ErrorClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is True
    assert data["status"] == "unavailable"
    assert data["alerts"] == []
    assert "api-secret-xyz" not in json.dumps(data)
    assert "saferproducts.gov" not in json.dumps(data)


@pytest.mark.parametrize(
    "response_obj",
    [
        _FakeResponse(200, raw_text="{not valid json"),
        _FakeResponse(200, payload="just a plain string"),
        _FakeResponse(200, payload={"unexpected_key": []}),
        _FakeResponse(200, payload={"results": "not-a-list"}),
    ],
)
def test_recall_malformed_json_and_bad_structure_return_unavailable(client, monkeypatch, response_obj):
    headers = _setup_product(client, "recallmalformed@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])

    class _MalformedClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            return response_obj

    monkeypatch.setattr(httpx, "Client", _MalformedClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "unavailable"
    assert data["alerts"] == []


@pytest.mark.parametrize(
    "bad_items",
    [
        ["not-a-dict"],
        [{}],
        [{"recall_id": "CPSC-1"}],
        [{"title": "Missing ID"}],
        [{"recall_id": 123, "title": "Non-string ID"}],
        [{"recall_id": "CPSC-2", "title": "Bad URL Type", "url": 999}],
    ],
)
def test_recall_invalid_result_items_return_unavailable(client, monkeypatch, bad_items):
    headers = _setup_product(client, "recallbaditem@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])

    class _BadItemClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            return _FakeResponse(200, payload={"results": bad_items})

    monkeypatch.setattr(httpx, "Client", _BadItemClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "unavailable"
    assert data["alerts"] == []


def test_recall_timeout_sanitizes_exception_and_returns_unavailable(client, monkeypatch):
    headers = _setup_product(client, "recalltimeout@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])

    class _TimeoutClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            raise httpx.ReadTimeout("Timed out connecting to internal-upstream.secret.lan:8443")

    monkeypatch.setattr(httpx, "Client", _TimeoutClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is True
    assert data["status"] == "unavailable"
    assert data["alerts"] == []
    assert "internal-upstream.secret.lan" not in json.dumps(data)


def test_recall_rejects_unapproved_notice_urls(client, monkeypatch):
    headers = _setup_product(client, "recallbadnotice@example.com")
    _set_recall_env(monkeypatch, url="https://www.saferproducts.gov/RestWebServices/Recall")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [])

    class _MixedUrlsClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, url, params=None, headers=None):
            return _FakeResponse(
                200,
                payload=[
                    {
                        "recall_id": "BAD-1",
                        "title": "Unapproved HTTP link",
                        "url": "http://www.cpsc.gov/Recalls/insecure",
                    },
                    {
                        "recall_id": "BAD-2",
                        "title": "Third-party phishing link",
                        "url": "https://unverified-third-party.example/phish",
                    },
                    {
                        "recall_id": "BAD-3",
                        "title": "Private IP notice link",
                        "url": "https://192.168.1.50/admin",
                    },
                    {
                        "recall_id": "CPSC-OK-9",
                        "title": "Verified CPSC Notice",
                        "url": "https://www.cpsc.gov/Recalls/2026/verified-notice",
                    },
                ],
            )

    monkeypatch.setattr(httpx, "Client", _MixedUrlsClient)

    resp = client.get("/api/v1/alerts/recalls", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "checked"
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["recall_id"] == "CPSC-OK-9"
    assert data["alerts"][0]["url"] == "https://www.cpsc.gov/Recalls/2026/verified-notice"
