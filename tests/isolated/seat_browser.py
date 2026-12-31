"""Trust only the short-lived public key of the loopback seat rehearsal."""
from base64 import b64encode
from hashlib import sha256
import re


def certificate_flag(proxy, origin):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    cert = x509.load_pem_x509_certificate(proxy.ca_path.with_name("leaf.pem").read_bytes())
    key = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return "--ignore-certificate-errors-spki-list=" + b64encode(sha256(key).digest()).decode("ascii")
