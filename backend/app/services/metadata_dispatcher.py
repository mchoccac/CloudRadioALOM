"""
External Metadata Dispatcher — Async Webhook Push (JSON/XML/TXT) with Retries & Anti-SSRF.
"""

import asyncio
import ipaddress
import json
import logging
import socket
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)


def validate_webhook_url(url: str) -> bool:
    """Reject internal/private/loopback targets to prevent SSRF."""
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").strip().lower()
        if not host or host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
            return False
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        except ValueError:
            try:
                for info in socket.getaddrinfo(host, None):
                    rip = ipaddress.ip_address(info[4][0])
                    if rip.is_private or rip.is_loopback or rip.is_link_local or rip.is_reserved:
                        return False
            except socket.gaierror:
                pass
        return True
    except Exception:
        return False


async def dispatch_webhook(
    url: str,
    payload: Dict[str, Any],
    fmt: str = "json",
    retries: int = 2,
) -> bool:
    """Send Now Playing metadata to an external HTTP webhook with strict timeout & retries."""
    if not validate_webhook_url(url):
        logger.warning(f"Blocked unsafe webhook URL: {url}")
        return False

    headers = {"User-Agent": "CloudRadioALOM-MetadataDispatcher/1.0"}
    if fmt == "xml":
        from xml.sax.saxutils import escape as _xml_escape
        body = (
            f"<nowplaying><artist>{_xml_escape(str(payload.get('artist', '')))}</artist>"
            f"<title>{_xml_escape(str(payload.get('title', '')))}</title></nowplaying>"
        )
        headers["Content-Type"] = "application/xml"
    elif fmt == "txt":
        body = f"{payload.get('artist', '')} - {payload.get('title', '')}"
        headers["Content-Type"] = "text/plain; charset=utf-8"
    else:
        body = json.dumps(payload)
        headers["Content-Type"] = "application/json"

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0)) as client:
        for attempt in range(retries + 1):
            try:
                resp = await client.post(url, content=body, headers=headers)
                if resp.status_code < 400:
                    return True
            except Exception as e:
                logger.debug(f"Webhook attempt {attempt + 1} failed for {url}: {e}")
            if attempt < retries:
                await asyncio.sleep(0.5 * (attempt + 1))
    return False


async def dispatch_tunein_air(
    partner_id: str,
    partner_key: str,
    station_id: str,
    artist: str,
    title: str,
) -> bool:
    """Send Now Playing metadata to TuneIn AIR API."""
    if not (partner_id and partner_key and station_id):
        return False
    params = {
        "partnerId": partner_id,
        "partnerKey": partner_key,
        "id": station_id,
        "title": title,
        "artist": artist,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get("https://air.radiotime.com/Playing.ashx", params=params)
            return resp.status_code < 400
    except Exception as e:
        logger.debug(f"TuneIn AIR dispatch failed: {e}")
        return False


async def dispatch_rds_text(
    host: str,
    port: int,
    text: str,
    protocol: str = "tcp",
) -> bool:
    """Send RadioText (RT=) payload asynchronously to an RDS/RBDS encoder over TCP or UDP."""
    if not host or port <= 0:
        return False
    payload = f"RT={text[:64]}\r\n".encode("utf-8", errors="replace")
    proto = protocol.lower()
    try:
        if proto == "udp":
            loop = asyncio.get_running_loop()

            class _UDPProto(asyncio.DatagramProtocol):
                pass

            transport, _ = await asyncio.wait_for(
                loop.create_datagram_endpoint(_UDPProto, remote_addr=(host, port)),
                timeout=3.0,
            )
            try:
                transport.sendto(payload)
            finally:
                transport.close()
            return True

        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=3.0,
        )
        writer.write(payload)
        await asyncio.wait_for(writer.drain(), timeout=2.0)
        writer.close()
        await writer.wait_closed()
        return True
    except Exception as e:
        logger.debug(f"RDS dispatch failed ({proto}://{host}:{port}): {e}")
        return False
