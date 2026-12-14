"""Self-signed TLS certificate generator for local HTTPS sensor access.

Modern mobile browsers (Android Chrome & iOS Safari) require a secure HTTPS
context to expose DeviceMotion / DeviceOrientation sensors on LAN IP addresses.
"""

from __future__ import annotations

import datetime
import ipaddress
import socket
from pathlib import Path
from typing import List, Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def get_primary_lan_ip() -> str:
    """Return the PC's primary LAN IPv4 address used to reach the local network."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip and not hostname_ip.startswith("127."):
            return hostname_ip
    except OSError:
        pass
    return "127.0.0.1"


def get_all_lan_ips() -> List[str]:
    """Collect all local IPv4 addresses so the TLS cert stays valid across adapters."""
    ips = {"127.0.0.1", get_primary_lan_ip()}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = info[4][0]
            if addr:
                ips.add(addr)
    except OSError:
        pass
    return sorted(ips)


def _cert_covers_ips(cert_path: Path, expected_ips: List[str]) -> bool:
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        now = datetime.datetime.now(datetime.timezone.utc)
        if cert.not_valid_after_utc <= now + datetime.timedelta(days=1):
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        cert_ips = {str(ip) for ip in san.value.get_values_for_type(x509.IPAddress)}
        return all(ip in cert_ips for ip in expected_ips)
    except Exception:
        return False


def ensure_tls_cert(cert_dir: Path) -> Tuple[Path, Path]:
    """Create or refresh a self-signed cert covering localhost and current LAN IPs."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "cert.pem"
    key_path = cert_dir / "key.pem"
    lan_ips = get_all_lan_ips()

    if cert_path.exists() and key_path.exists() and _cert_covers_ips(cert_path, lan_ips):
        return cert_path, key_path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "AC Tilt Wheel Controller"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Local Racing Controller"),
        ]
    )

    san_entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
    for ip_str in lan_ips:
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path
