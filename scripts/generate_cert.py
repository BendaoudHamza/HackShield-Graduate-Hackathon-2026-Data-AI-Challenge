"""Create a self-signed TLS certificate for local HTTPS (certs/ is git-ignored).

  python scripts/generate_cert.py            # localhost + this machine's LAN IP
  python scripts/generate_cert.py --host vericlaim.local

For a real deployment use a certificate from a CA (e.g. Let's Encrypt) behind a reverse proxy.
"""
import argparse
import datetime as dt
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

CERTS = Path(__file__).resolve().parent.parent / "certs"


def lan_ip() -> str | None:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", action="append", default=[])
    ap.add_argument("--days", type=int, default=365)
    a = ap.parse_args()
    CERTS.mkdir(exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    names = [x509.DNSName("localhost")] + [x509.DNSName(h) for h in a.host]
    ips = {"127.0.0.1"} | ({lan_ip()} - {None})
    names += [x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(ips)]
    subj = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VeriClaim local")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subj).issuer_name(subj).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=a.days))
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    (CERTS / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                      serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (CERTS / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"certificate written to {CERTS} for: {', '.join(str(n.value) for n in names)}")


if __name__ == "__main__":
    main()
