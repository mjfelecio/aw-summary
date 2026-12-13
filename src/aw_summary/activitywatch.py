"""Bounded read-only access to the ActivityWatch loopback API."""

import json
import re
from dataclasses import dataclass

import requests
from aw_client import ActivityWatchClient

from .intervals import Span, instant
from .privacy import BROWSERS

ENDPOINT = "http://127.0.0.1:5600"
WATCHER_TYPES = {"currentwindow": "window", "afkstatus": "afk", "web.tab.current": "browser"}
SAFE_EVENT_ENDPOINT = re.compile(r"buckets/(?:[A-Za-z0-9_.~-]|%[A-F0-9]{2})+/events")
SAFE_BUCKET = re.compile(r'[^"\\/\x00-\x1f\x7f]+')
SAFE_VERSION = re.compile(r"v?[0-9]+(?:\.[0-9]+){1,3}(?:[-+][A-Za-z0-9.-]{1,40})?")


class RetrievalError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ReadClient(ActivityWatchClient):
    """Use the pinned client's API methods without constructing its writer queue.

    In aw-client 0.5.15 the read methods depend only on _get and _post.
    Recheck this transport seam when updating the dependency.
    """

    def __init__(self, session: requests.Session):
        self.session = session
        self.session.trust_env = False

    def _request(self, method, endpoint, params=None, data=None):
        try:
            response = self.session.request(
                method,
                f"{ENDPOINT}/api/0/{endpoint}",
                params=params,
                json=data,
                timeout=(2, 15),
                allow_redirects=False,
            )
        except requests.Timeout:
            raise RetrievalError(
                "server_timeout", "ActivityWatch did not respond in time"
            ) from None
        except requests.ConnectionError:
            raise RetrievalError(
                "server_unavailable", "ActivityWatch could not be reached on 127.0.0.1:5600"
            ) from None
        except requests.RequestException:
            raise RetrievalError(
                "request_failed", "The local ActivityWatch request failed"
            ) from None
        if response.status_code != 200:
            raise RetrievalError(
                "api_error", f"The local ActivityWatch API returned HTTP {response.status_code}"
            )
        return response

    def _get(self, endpoint, params=None):
        if endpoint not in {"info", "buckets/"} and not SAFE_EVENT_ENDPOINT.fullmatch(endpoint):
            raise RetrievalError("invalid_endpoint", "Unsupported read endpoint")
        return self._request("GET", endpoint, params)

    def _post(self, endpoint, data, params=None):
        if endpoint != "query/" or params:
            raise RetrievalError(
                "invalid_endpoint", "Only the uncached query endpoint is supported"
            )
        return self._request("POST", endpoint, {"cache": "false"}, data)

    def _delete(self, endpoint, data=None):
        raise RetrievalError("invalid_endpoint", "Deletion is unavailable in this client")


@dataclass(frozen=True)
class Bucket:
    id: str
    watcher: str
    device: str | None
    family: str | None


def browser_family(bucket: str, client: object) -> str | None:
    for candidate in (client, bucket):
        if not isinstance(candidate, str):
            continue
        name = candidate.removeprefix("aw-watcher-web-").split("_", 1)[0]
        name = name.split("-synced-from-", 1)[0]
        if name in BROWSERS:
            return name
    return None


def inventory(client: ReadClient) -> tuple[str | None, list[Bucket], list[dict]]:
    info = client.get_info()
    raw_buckets = client.get_buckets()
    if not isinstance(info, dict) or not isinstance(raw_buckets, dict):
        raise RetrievalError("invalid_response", "Unexpected ActivityWatch discovery response")
    version = info.get("version")
    if not isinstance(version, str) or not SAFE_VERSION.fullmatch(version):
        version = None
    buckets = []
    warnings = []
    for bucket, metadata in sorted(raw_buckets.items()):
        if not isinstance(metadata, dict) or not isinstance(metadata.get("type"), str):
            warnings.append({"code": "invalid_bucket_metadata", "affects": ["watcher_inventory"]})
            continue
        watcher = WATCHER_TYPES.get(metadata["type"])
        if watcher is None:
            continue
        if not SAFE_BUCKET.fullmatch(bucket):
            raise RetrievalError("invalid_bucket_metadata", "Unsupported characters in a bucket ID")
        host = metadata.get("hostname")
        host = host if isinstance(host, str) and host.strip() and host != "unknown" else None
        family = browser_family(bucket, metadata.get("client")) if watcher == "browser" else None
        buckets.append(Bucket(bucket, watcher, host, family))
    if not buckets:
        warnings.append(
            {"code": "no_supported_buckets", "affects": ["coverage", "activity", "browser"]}
        )
    return version, buckets, warnings


def device_groups(buckets: list[Bucket]) -> list[list[Bucket]]:
    devices: dict[tuple[bool, str], list[Bucket]] = {}
    for bucket in buckets:
        # A bucket with no device metadata cannot be reconciled with any other watcher.
        key = (bucket.device is None, bucket.device if bucket.device is not None else bucket.id)
        devices.setdefault(key, []).append(bucket)
    return [devices[key] for key in sorted(devices)]


def records(client: ReadClient, buckets: list[Bucket], bounds: Span) -> dict[str, list]:
    if not buckets or bounds[0] >= bounds[1]:
        return {}
    fragments = [f"query_bucket({json.dumps(bucket.id, ensure_ascii=False)})" for bucket in buckets]
    query = "RETURN = [" + ", ".join(fragments) + "];"
    [start, end] = map(instant, bounds)
    result = client.query(query, [(start, end)], cache=False)
    if not (
        isinstance(result, list)
        and len(result) == 1
        and isinstance(result[0], list)
        and len(result[0]) == len(buckets)
        and all(isinstance(items, list) for items in result[0])
    ):
        raise RetrievalError("invalid_response", "Unexpected ActivityWatch query response")
    return {bucket.id: items for bucket, items in zip(buckets, result[0], strict=True)}


def latest(client: ReadClient, bucket: Bucket) -> list[dict] | None:
    from urllib.parse import quote

    # Keep raw JSON for this single-record probe so malformed records can be diagnosed.
    response = client._get(f"buckets/{quote(bucket.id, safe='')}/events", {"limit": "1"}).json()
    return response if isinstance(response, list) and len(response) <= 1 else None
