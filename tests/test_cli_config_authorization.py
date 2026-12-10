# type: ignore
import subprocess
from unittest.mock import AsyncMock, Mock

import pytest
from nebius.aio import request
from nebius.aio.token.federation_bearer import auth as federation_auth


@pytest.fixture(autouse=True)
def short_auth_timeout(monkeypatch):
    """Limit this module's tests without changing other modules."""
    monkeypatch.setattr(request, "DEFAULT_AUTH_TIMEOUT", 5.0)


@pytest.mark.asyncio()
@pytest.mark.parametrize(
    "endpoint",
    [
        "http://127.0.0.1:9|invalid",
        "https://example.test/invalid|path",
        "https:///oauth2",
        "https:/example.test",
        "file://example.test",
        "file:/tmp/idp",
        "https://example.test:abc",
        "https://example.test:65536",
        "https://%",
        "https://idp%00.example.test",
        "https://idp%25.example.test",
        "https://192.168.1.256",
        "https://idp].example.test",
        "https://[example.test]",
        "https://[127.0.0.1]",
        "https://[::1]example.test",
        "https://idp[::1]",
        "https://example.test/%zz",
        "https://example.test/#%zz",
        "https://example.test/\n",
    ],
)
async def test_federation_rejects_invalid_urls(monkeypatch, endpoint) -> None:
    get_code = AsyncMock()
    run = Mock()
    monkeypatch.setattr(federation_auth, "get_code", get_code)
    monkeypatch.setattr(federation_auth.sys, "platform", "linux")
    monkeypatch.setattr(federation_auth, "is_wsl", lambda: True)
    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(ValueError, match="HTTP or HTTPS URL"):
        await federation_auth.authorize("client", endpoint, "", no_browser_open=True)
    get_code.assert_not_called()

    with pytest.raises(ValueError, match="HTTP or HTTPS URL"):
        await federation_auth.open_browser(endpoint)
    run.assert_not_called()


@pytest.mark.asyncio()
async def test_wsl_browser_passes_url_as_one_argument(monkeypatch) -> None:
    run = Mock()
    monkeypatch.setattr(federation_auth.sys, "platform", "linux")
    monkeypatch.setattr(federation_auth, "is_wsl", lambda: True)
    monkeypatch.setattr(subprocess, "run", run)

    url = "https://example.test/oauth2/authorize?client_id=a%26b&state=c"
    await federation_auth.open_browser(url)

    run.assert_called_once_with(["rundll32.exe", "url.dll,FileProtocolHandler", url], check=True)


@pytest.mark.parametrize("endpoint", ["example.test:8443/path?return=https://example.com", "[::1]:8443", "http:8443"])
def test_federation_host_without_scheme_uses_https(endpoint) -> None:
    assert federation_auth.https_url(endpoint) == f"https://{endpoint}"


@pytest.mark.asyncio()
async def test_env_and_token_file_auth(monkeypatch, tmp_path) -> None:
    """Verify EnvBearer and FileBearer via Config + SDK on a compute call."""
    import grpc
    import grpc.aio
    from nebius.aio.cli_config import Config
    from nebius.api.nebius.compute.v1 import (
        DiskServiceClient,
        ListDisksResponse,
    )
    from nebius.api.nebius.compute.v1 import (
        ListDisksRequest as V1List,
    )
    from nebius.base.options import INSECURE
    from nebius.sdk import SDK

    from .grpc_service import add_service

    class Compute:
        def __init__(self, expected_token: str) -> None:
            self.expected_token = expected_token

        async def List(self, request, context):  # noqa: N802 — GRPC method
            headers = dict(context.invocation_metadata() or [])
            auth = headers.get("authorization", "")
            assert self.expected_token in auth
            return ListDisksResponse(items=[])

    async def run_case(expected_token: str, cfg_yaml: str) -> None:
        srv = grpc.aio.server()
        port = srv.add_insecure_port("[::]:0")
        add_service(srv, DiskServiceClient, Compute(expected_token))
        await srv.start()
        try:
            home = (tmp_path / "home_env").resolve()
            monkeypatch.setenv("HOME", str(home))
            cfg_dir = home / ".nebius"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            cfg_file = cfg_dir / "config.yaml"
            cfg_file.write_text(cfg_yaml)

            sdk = SDK(
                user_agent_prefix="nebius-python-sdk-tests/1.0",
                domain=f"localhost:{port}",
                options=[(INSECURE, True)],
                config_reader=Config(
                    config_file=cfg_file,
                    profile="test",
                    no_env=True,
                ),
            )
            try:
                client = DiskServiceClient(sdk)
                await client.list(V1List())
            finally:
                await sdk.close()
        finally:
            await srv.stop(0)

    # Env token case: ensure get_token() reads env when no_env not set
    env_home = (tmp_path / "env_home").resolve()
    monkeypatch.setenv("HOME", str(env_home))
    monkeypatch.setenv("NEBIUS_IAM_TOKEN", "envtok")
    cfg_env_dir = env_home / ".nebius"
    cfg_env_dir.mkdir(parents=True, exist_ok=True)
    (cfg_env_dir / "config.yaml").write_text(
        """
default: test
profiles:
  test:
    auth-type: service account
    endpoint: some.endpoint
""".strip(),
    )
    sdk1 = SDK(
        user_agent_prefix="nebius-python-sdk-tests/1.0",
        domain="localhost:0",
        options=[(INSECURE, True)],
        config_reader=Config(
            config_file=cfg_env_dir / "config.yaml",
            profile="test",
        ),
    )
    try:
        tok = await sdk1.get_token(timeout=2.0, options=None)
        assert tok.token == "envtok"
    finally:
        await sdk1.close()

    # Token-file case
    tok_dir = tmp_path / "tok"
    tok_dir.mkdir(parents=True, exist_ok=True)
    tok_file = tok_dir / "tok.txt"
    tok_file.write_text("filetok\n")
    cfg_yaml_file = f"""
default: test
profiles:
  test:
    token-file: {tok_file}
    endpoint: some.endpoint
""".strip()
    await run_case("filetok", cfg_yaml_file)


@pytest.mark.asyncio()
async def test_service_account_variants(monkeypatch, tmp_path) -> None:
    """Test service-account credential variants.

    Cover inline PEM, credentials-file, and federated-credentials-file input.
    """
    import grpc
    import grpc.aio
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from nebius.aio.cli_config import Config
    from nebius.api.nebius.compute.v1 import (
        DiskServiceClient,
        ListDisksResponse,
    )
    from nebius.api.nebius.compute.v1 import (
        ListDisksRequest as V1List,
    )
    from nebius.api.nebius.iam.v1 import (
        CreateTokenResponse,
        TokenExchangeServiceClient,
    )
    from nebius.base.options import INSECURE
    from nebius.sdk import SDK

    from .grpc_service import add_service

    class Compute:
        async def List(self, request, context):  # noqa: N802 — GRPC method
            headers = dict(context.invocation_metadata() or [])
            assert "satok" in headers.get("authorization", "")
            return ListDisksResponse(items=[])

    class TokenExchange:
        async def Exchange(self, request, context):  # noqa: N802 — GRPC method
            return CreateTokenResponse(access_token="satok", token_type="Bearer", expires_in=3600)

    srv = grpc.aio.server()
    port = srv.add_insecure_port("[::]:0")
    add_service(srv, DiskServiceClient, Compute())
    add_service(srv, TokenExchangeServiceClient, TokenExchange())
    await srv.start()
    try:
        home = (tmp_path / "sa_home").resolve()
        monkeypatch.setenv("HOME", str(home))
        cfg_dir = home / ".nebius"
        cfg_dir.mkdir(parents=True, exist_ok=True)

        # Generate a test RSA key and PEM in PKCS8 format
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")

        # 1) Inline private key
        pem_block = "\n".join(["      " + ln for ln in pem.strip().splitlines()])
        cfg_inline = (
            "default: test\n"
            "profiles:\n"
            "  test:\n"
            "    auth-type: service account\n"
            "    service-account-id: sa-123\n"
            "    public-key-id: pk-abc\n"
            "    private-key: |-\n" + pem_block + f"\n    endpoint: localhost:{port}\n"
        )
        (cfg_dir / "config.yaml").write_text(cfg_inline)
        sdk = SDK(
            user_agent_prefix="nebius-python-sdk-tests/1.0",
            domain=f"localhost:{port}",
            options=[(INSECURE, True)],
            config_reader=Config(
                config_file=cfg_dir / "config.yaml",
                profile="test",
                no_env=True,
            ),
        )
        try:
            client = DiskServiceClient(sdk)
            await client.list(V1List())
        finally:
            await sdk.close()

        # 2) Credentials file path
        import json as _json

        creds_file = cfg_dir / "sa.json"
        creds_file.write_text(
            _json.dumps(
                {
                    "subject-credentials": {
                        "type": "JWT",
                        "alg": "RS256",
                        "private-key": pem,
                        "kid": "pk-abc",
                        "iss": "sa-123",
                        "sub": "sa-123",
                    },
                },
            ),
        )
        cfg_creds = f"""
default: test
profiles:
  test:
    auth-type: service account
    service-account-credentials-file-path: {creds_file}
    endpoint: localhost:{port}
""".strip()
        (cfg_dir / "config.yaml").write_text(cfg_creds)
        sdk2 = SDK(
            user_agent_prefix="nebius-python-sdk-tests/1.0",
            domain=f"localhost:{port}",
            options=[(INSECURE, True)],
            config_reader=Config(
                config_file=cfg_dir / "config.yaml",
                profile="test",
                no_env=True,
            ),
        )
        try:
            client = DiskServiceClient(sdk2)
            await client.list(V1List())
        finally:
            await sdk2.close()

        # 3) Federated subject credentials file path
        fc_file = cfg_dir / "fc.txt"
        fc_file.write_text("federated-creds")
        cfg_fc = f"""
default: test
profiles:
  test:
    auth-type: service account
    service-account-id: sa-123
    federated-subject-credentials-file-path: {fc_file}
    endpoint: localhost:{port}
""".strip()
        (cfg_dir / "config.yaml").write_text(cfg_fc)
        sdk3 = SDK(
            user_agent_prefix="nebius-python-sdk-tests/1.0",
            domain=f"localhost:{port}",
            options=[(INSECURE, True)],
            config_reader=Config(
                config_file=cfg_dir / "config.yaml",
                profile="test",
                no_env=True,
            ),
        )
        try:
            client = DiskServiceClient(sdk3)
            await client.list(V1List())
        finally:
            await sdk3.close()
    finally:
        await srv.stop(0)


@pytest.mark.asyncio()
async def test_federation_auth_flow(monkeypatch, tmp_path) -> None:
    """End-to-end federation flow against a local HTTP server, no browser open."""
    import asyncio
    import io
    import socket

    import aiohttp
    import grpc
    import grpc.aio
    from aiohttp import web
    from nebius.aio.cli_config import Config
    from nebius.api.nebius.compute.v1 import (
        DiskServiceClient,
        ListDisksResponse,
    )
    from nebius.api.nebius.compute.v1 import (
        ListDisksRequest as V1List,
    )
    from nebius.base.options import INSECURE
    from nebius.sdk import SDK

    from .grpc_service import add_service

    async def unexpected_browser_open(url: str) -> None:
        pytest.fail("The no-browser option must prevent automatic browser launch.")

    monkeypatch.setattr(federation_auth, "open_browser", unexpected_browser_open)
    code_value = "authcode"
    token_value = "tok123"

    async def handle_authorize(request: web.Request) -> web.StreamResponse:
        q = request.rel_url.query
        state = q.get("state", "")
        redirect = q.get("redirect_uri", "")
        assert state and redirect
        location = f"{redirect}?code={code_value}&state={state}"
        raise web.HTTPFound(location=location)

    async def handle_token(request: web.Request) -> web.Response:
        data = await request.post()
        if data.get("code") != code_value:
            return web.Response(status=400, text="wrong code")
        return web.json_response({"access_token": token_value, "expires_in": 3600})

    app = web.Application()
    app.router.add_get("/oauth2/authorize", handle_authorize)
    app.router.add_post("/oauth2/token", handle_token)
    runner = web.AppRunner(app)
    await runner.setup()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    http_port = sock.getsockname()[1]
    sock.close()
    site = web.TCPSite(runner, "127.0.0.1", http_port)
    await site.start()
    try:
        fed_url = f"http://127.0.0.1:{http_port}"

        class Compute:
            async def List(self, request, context):  # noqa: N802 — GRPC method
                headers = dict(context.invocation_metadata() or [])
                assert token_value in headers.get("authorization", "")
                return ListDisksResponse(items=[])

        srv = grpc.aio.server()
        port = srv.add_insecure_port("[::]:0")
        add_service(srv, DiskServiceClient, Compute())
        await srv.start()
        try:
            home = (tmp_path / "fed_home").resolve()
            monkeypatch.setenv("HOME", str(home))
            cfg_dir = home / ".nebius"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            cfg_file = cfg_dir / "config.yaml"
            cfg_file.write_text(
                f"""
default: test
profiles:
  test:
    auth-type: federation
    federation-endpoint: {fed_url}
    federation-id: fid-123
    endpoint: localhost:{port}
""".strip(),
            )

            out = io.StringIO()
            sdk = SDK(
                user_agent_prefix="nebius-python-sdk-tests/1.0",
                domain=f"localhost:{port}",
                options=[(INSECURE, True)],
                config_reader=Config(
                    client_id="client-abc",
                    config_file=cfg_file,
                    profile="test",
                    no_env=True,
                ),
                federation_invitation_writer=out,
                federation_invitation_no_browser_open=True,
            )
            try:
                client = DiskServiceClient(sdk)

                async def follow_link() -> None:
                    import re

                    for _ in range(200):
                        s = out.getvalue()
                        m = re.search(r"https?://[^\s]+", s)
                        if m:
                            url = m.group(0)
                            async with aiohttp.ClientSession() as session:
                                async with session.get(url, allow_redirects=False) as authorize:
                                    assert authorize.status == 302
                                    callback_url = authorize.headers["Location"]
                                async with session.get(callback_url, allow_redirects=False) as callback:
                                    assert callback.status == 302
                                    assert callback.headers["Location"] == ("https://auth.nebius.com/ui/success")
                                    assert callback.headers["Referrer-Policy"] == "no-referrer"
                            return
                        await asyncio.sleep(0.05)
                    pytest.fail("The SDK did not print an authorization URL.")

                await asyncio.gather(client.list(V1List()), follow_link())
            finally:
                await sdk.close()
        finally:
            await srv.stop(0)
    finally:
        await runner.cleanup()
