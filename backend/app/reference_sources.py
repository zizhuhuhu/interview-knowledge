"""Allow-listed reference fetching with snapshot caching (P2).

Only configured technical documentation hosts are reachable. Every redirect is
re-validated, private/loopback/link-local targets are refused, and the fetched
text is stored as a snapshot that versions cite by id.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ReferenceSnapshot, utcnow

ALLOWED_HOSTS = frozenset({"docs.oracle.com", "redis.io", "dev.mysql.com"})
MAX_BYTES = 400_000
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 8.0
SNAPSHOT_TTL = timedelta(days=30)


class ReferenceRejected(RuntimeError):
    """The URL is not allow-listed or resolves to a non-public address."""


@dataclass(frozen=True)
class FetchedReference:
    snapshot_id: str
    url: str
    title: str
    version: str
    text: str


def _public_address(host: str) -> None:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as error:
        raise ReferenceRejected(f"域名无法解析: {host}") from error
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
        ):
            raise ReferenceRejected(f"拒绝访问内部地址: {address}")


def validate_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ReferenceRejected("只允许 https 参考链接")
    host = (parts.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ReferenceRejected(f"域名不在白名单: {host}")
    _public_address(host)
    return url


def html_to_text(payload: str) -> str:
    payload = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", payload)
    payload = re.sub(r"(?is)<br\s*/?>", "\n", payload)
    payload = re.sub(r"(?is)</(p|div|li|tr|h[1-6])>", "\n", payload)
    payload = re.sub(r"(?s)<[^>]+>", " ", payload)
    payload = (
        payload.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", payload)).strip()


def fetch_text(url: str) -> tuple[str, str]:
    """Return (final_url, text). Redirects are followed manually and re-checked."""

    current = validate_url(url)
    with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            response = client.get(current, headers={"User-Agent": "zhixu-learning/1.0"})
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location", "")
                if not location:
                    raise ReferenceRejected("重定向缺少目标地址")
                current = validate_url(str(httpx.URL(current).join(location)))
                continue
            response.raise_for_status()
            body = response.text
            if len(body.encode("utf-8", "ignore")) > MAX_BYTES:
                body = body.encode("utf-8", "ignore")[:MAX_BYTES].decode("utf-8", "ignore")
            return current, html_to_text(body)
    raise ReferenceRejected("重定向次数超过限制")


def upsert_snapshot(
    session: Session, *, url: str, version: str, title: str, text: str
) -> ReferenceSnapshot:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = session.scalar(
        select(ReferenceSnapshot).where(
            ReferenceSnapshot.url == url, ReferenceSnapshot.version == version
        )
    )
    if existing is not None:
        existing.content_hash = digest
        existing.excerpt = text[:4000]
        existing.fetched_at = utcnow()
        existing.expires_at = utcnow() + SNAPSHOT_TTL
        existing.fetch_status = "READY"
        existing.title = title or existing.title
        session.flush()
        return existing
    snapshot = ReferenceSnapshot(
        url=url,
        version=version,
        title=title[:300],
        content_hash=digest,
        excerpt=text[:4000],
        fetch_status="READY",
        fetched_at=utcnow(),
        expires_at=utcnow() + SNAPSHOT_TTL,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def collect_references(
    session: Session, urls: list[tuple[str, str]], *, version: str
) -> list[FetchedReference]:
    """Fetch each (url, title) once. Failures are skipped, never fabricated."""

    collected: list[FetchedReference] = []
    for url, title in urls:
        cached = session.scalar(
            select(ReferenceSnapshot).where(
                ReferenceSnapshot.url == url, ReferenceSnapshot.version == version
            )
        )
        if (
            cached is not None
            and cached.fetch_status == "READY"
            and (cached.expires_at is None or cached.expires_at > utcnow())
        ):
            collected.append(
                FetchedReference(
                    snapshot_id=cached.id,
                    url=cached.url,
                    title=cached.title,
                    version=cached.version,
                    text=cached.excerpt,
                )
            )
            continue
        try:
            final_url, text = fetch_text(url)
        except (ReferenceRejected, httpx.HTTPError, OSError):
            continue
        snapshot = upsert_snapshot(
            session, url=final_url, version=version, title=title, text=text
        )
        collected.append(
            FetchedReference(
                snapshot_id=snapshot.id,
                url=snapshot.url,
                title=snapshot.title,
                version=snapshot.version,
                text=snapshot.excerpt,
            )
        )
    return collected
