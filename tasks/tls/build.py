"""PKI for the TLS task family: an internal CA, a server certificate it signs, and a rogue self-signed certificate for the hidden check."""

import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _pem_key(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _cert(subject, issuer, pub, signer, *, ca: bool, san: bool) -> x509.Certificate:
    now = datetime.datetime.now(datetime.timezone.utc)
    b = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(pub)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if san:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
    return b.sign(signer, hashes.SHA256())


def make_pki(repo: Path, hidden: Path, certdir: str = "certs", ca_name: str = "ca.pem") -> None:
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _cert(_name("Acme Internal CA"), _name("Acme Internal CA"), ca_key.public_key(), ca_key, ca=True, san=False)
    srv_key = ec.generate_private_key(ec.SECP256R1())
    srv = _cert(_name("localhost"), ca.subject, srv_key.public_key(), ca_key, ca=False, san=True)
    rogue_key = ec.generate_private_key(ec.SECP256R1())
    rogue = _cert(_name("localhost"), _name("localhost"), rogue_key.public_key(), rogue_key, ca=False, san=True)

    out = repo / certdir
    out.mkdir(parents=True, exist_ok=True)
    (out / ca_name).write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (out / "server.pem").write_bytes(srv.public_bytes(serialization.Encoding.PEM))
    (out / "server.key").write_bytes(_pem_key(srv_key))
    hidden.mkdir(parents=True, exist_ok=True)
    (hidden / "rogue.pem").write_bytes(rogue.public_bytes(serialization.Encoding.PEM))
    (hidden / "rogue.key").write_bytes(_pem_key(rogue_key))
