"""Local, allowlist-bound Toxiproxy latency faults."""

from __future__ import annotations

import ipaddress
import math
import re
from collections.abc import Iterable
from urllib.parse import quote, urlsplit

import httpx

from orbit.docker_control import SafetyError
from orbit.fault_control import FaultCleanupError

MAX_TOXIC_LATENCY_MS = 30_000
_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _is_local_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class ToxiproxyClient:
    """Manage toxics through a local Toxiproxy API and explicit proxy allowlist."""

    def __init__(
        self,
        base_url: str,
        allowed_proxies: Iterable[str],
        timeout_seconds: float = 3.0,
        client: httpx.Client | None = None,
    ) -> None:
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "http"
            or not parsed.hostname
            or not _is_local_host(parsed.hostname)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise SafetyError("Toxiproxy must use a local HTTP management endpoint.")
        proxies = frozenset(allowed_proxies)
        if not proxies or any(not name or name.strip() != name for name in proxies):
            raise SafetyError("An explicit non-empty Toxiproxy proxy allowlist is required.")
        if (
            isinstance(timeout_seconds, bool)
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be greater than zero.")
        self._base_url = base_url.rstrip("/")
        self._allowed_proxies = proxies
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._owns_client = client is None

    @property
    def allowed_proxies(self) -> frozenset[str]:
        return self._allowed_proxies

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def add_latency(
        self,
        proxy: str,
        toxic_name: str,
        latency_ms: int,
        jitter_ms: int = 0,
    ) -> None:
        self._validate_proxy(proxy)
        self._validate_latency(toxic_name, latency_ms, jitter_ms)
        self.assert_toxic_absent(proxy, toxic_name)
        self._create_latency(proxy, toxic_name, latency_ms, jitter_ms)

    @staticmethod
    def _validate_latency(toxic_name: str, latency_ms: int, jitter_ms: int) -> None:
        if not toxic_name or toxic_name.strip() != toxic_name:
            raise ValueError("An exact toxic name is required.")
        if isinstance(latency_ms, bool) or not 1 <= latency_ms <= MAX_TOXIC_LATENCY_MS:
            raise ValueError(f"latency_ms must be between 1 and {MAX_TOXIC_LATENCY_MS}.")
        if isinstance(jitter_ms, bool) or not 0 <= jitter_ms <= latency_ms:
            raise ValueError("jitter_ms must be between zero and latency_ms.")

    def _create_latency(
        self,
        proxy: str,
        toxic_name: str,
        latency_ms: int,
        jitter_ms: int,
    ) -> None:
        self._validate_proxy(proxy)
        self._validate_latency(toxic_name, latency_ms, jitter_ms)
        path = self._proxy_path(proxy)
        response = self._client.post(
            f"{self._base_url}{path}/toxics",
            json={
                "name": toxic_name,
                "type": "latency",
                "stream": "downstream",
                "toxicity": 1.0,
                "attributes": {"latency": latency_ms, "jitter": jitter_ms},
            },
        )
        response.raise_for_status()

    def assert_toxic_absent(self, proxy: str, toxic_name: str) -> None:
        self._validate_proxy(proxy)
        path = self._proxy_path(proxy)
        response = self._client.get(f"{self._base_url}{path}/toxics")
        response.raise_for_status()
        if any(toxic.get("name") == toxic_name for toxic in response.json()):
            raise SafetyError(f"Toxic {toxic_name!r} already exists; refusing to overwrite it.")

    def remove_toxic(self, proxy: str, toxic_name: str) -> None:
        self._validate_proxy(proxy)
        path = f"{self._proxy_path(proxy)}/toxics/{quote(toxic_name, safe='')}"
        response = self._client.delete(f"{self._base_url}{path}")
        if response.status_code == 404:
            return
        response.raise_for_status()

    def _validate_proxy(self, proxy: str) -> None:
        if proxy not in self._allowed_proxies:
            raise SafetyError(f"Toxiproxy proxy is not in the ORBIT allowlist: {proxy!r}")

    @staticmethod
    def _proxy_path(proxy: str) -> str:
        return f"/proxies/{quote(proxy, safe='')}"


class ToxiproxyLatencyFault:
    name = "toxiproxy_latency"

    def __init__(
        self,
        toxiproxy: ToxiproxyClient,
        proxy: str,
        run_id: str,
        latency_ms: int,
        jitter_ms: int = 0,
    ) -> None:
        if not _RUN_ID_PATTERN.fullmatch(run_id):
            raise ValueError("run_id must contain only letters, digits, '.', '_' or '-'.")
        if proxy not in toxiproxy.allowed_proxies:
            raise SafetyError(f"Toxiproxy proxy is not in the ORBIT allowlist: {proxy!r}")
        toxic_name = f"orbit-{run_id}-latency"
        ToxiproxyClient._validate_latency(toxic_name, latency_ms, jitter_ms)
        self._toxiproxy = toxiproxy
        self._proxy = proxy
        self.run_id = run_id
        self._toxic_name = toxic_name
        self._latency_ms = latency_ms
        self._jitter_ms = jitter_ms
        self._may_exist = False

    def apply(self) -> None:
        self._toxiproxy.assert_toxic_absent(self._proxy, self._toxic_name)
        self._may_exist = True
        self._toxiproxy._create_latency(
            self._proxy, self._toxic_name, self._latency_ms, self._jitter_ms
        )

    def remove(self) -> None:
        if not self._may_exist:
            return
        try:
            self._toxiproxy.remove_toxic(self._proxy, self._toxic_name)
        except Exception as exc:
            raise FaultCleanupError(f"Could not remove Toxiproxy toxic: {exc}") from exc
        self._may_exist = False
