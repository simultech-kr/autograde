"""Verify real TLS certificate handling without accessing a school endpoint."""
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import socket
import ssl

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
import pytest

from autograde.operations_probe import probe_health
from test_operations_probe import endpoint


def _tls_server(tmp_path, monkeypatch, *, starts=-1, ends=8, wrong_host=False, include_localhost=False):
    """Trust only this test's temporary CA in addition to the usual platform roots."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'private-fixture-ca')])
    ca = (x509.CertificateBuilder().issuer_name(issuer).subject_name(issuer)
          .serial_number(x509.random_serial_number()).public_key(ca_key.public_key())
          .not_valid_before(now - timedelta(days=30)).not_valid_after(now + timedelta(days=30))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(
              digital_signature=False, content_commitment=False, key_encipherment=False,
              data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
              encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    root_file = tmp_path / 'ca.pem'
    root_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    monkeypatch.setenv('SSL_CERT_FILE', str(root_file))

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'private-fixture-server')])
    address = ipaddress.ip_address('127.0.0.2' if wrong_host else '127.0.0.1')
    names = [x509.IPAddress(address)]
    if include_localhost:
        names.append(x509.DNSName("localhost"))
    expires = now + timedelta(days=ends)
    leaf = (x509.CertificateBuilder().issuer_name(issuer).subject_name(subject)
            .serial_number(x509.random_serial_number()).public_key(key.public_key())
            .not_valid_before(now + timedelta(days=starts)).not_valid_after(expires)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    cert_file, key_file = tmp_path / 'leaf.pem', tmp_path / 'leaf.key'
    cert_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    return context, int(expires.timestamp())


@pytest.mark.parametrize('status,code', [(200, 'ok'), (404, 'not_found')])
def test_tls_expiry_comes_from_verified_leaf_even_on_http_error(tmp_path, monkeypatch, status, code):
    tls, expires = _tls_server(tmp_path, monkeypatch)
    body = {'status': 'ready', 'tls_not_after': 0, 'detail': 'private-fixture-payload'}
    with endpoint(tls=tls, status=status, body=body) as (origin, requests):
        result = probe_health(origin + '/readyz', 'ready')
    assert [(method, path) for method, path, _ in requests] == [('GET', '/readyz')]
    assert result == {'state': 'ok' if status == 200 else 'error', 'code': code,
                      'http_status': status, 'tls_not_after': expires}
    assert type(result['tls_not_after']) is int
    assert 'private-fixture' not in json.dumps(result)


@pytest.mark.parametrize('options,host,code', [
    ({'starts': -8, 'ends': -1}, '127.0.0.1', 'tls_expired'),
    ({'starts': 1}, '127.0.0.1', 'tls_not_yet_valid'),
    ({'wrong_host': True}, '127.0.0.1', 'tls_name_mismatch'),
    ({}, 'private-fixture.invalid', 'tls_name_mismatch'),
])
def test_tls_verification_blocks_http_and_does_not_expose_certificate(tmp_path, monkeypatch, options, host, code):
    tls, _ = _tls_server(tmp_path, monkeypatch, **options)
    with endpoint(tls=tls, body={'status': 'ready'}) as (origin, requests):
        # DNS and IP mismatches use separate OpenSSL verification codes.
        if host != '127.0.0.1':
            resolve = socket.getaddrinfo
            monkeypatch.setattr(socket, 'getaddrinfo', lambda name, port, **kw: resolve('127.0.0.1', port, **kw))
        result = probe_health(origin.replace('127.0.0.1', host) + '/readyz', 'ready')
    assert requests == []
    assert result == {'state': 'error', 'code': code, 'http_status': None}
    assert 'private-fixture' not in json.dumps(result)
