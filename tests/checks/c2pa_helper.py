"""Create a C2PA-signed copy of a JPEG using a throwaway test certificate chain."""
import datetime
import json
from pathlib import Path


def _chain():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TraceLens Test CA"),
                         x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TraceLens Test")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TraceLens Test Signer"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TraceLens Test")])
    leaf = (x509.CertificateBuilder().subject_name(name).issuer_name(ca_name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    return pem(leaf) + pem(ca), key_pem


def sign_copy(src: Path, dst: Path) -> Path | None:
    try:
        import c2pa
        certs, key = _chain()
        info = c2pa.C2paSignerInfo(c2pa.C2paSigningAlg.ES256, certs, key, None)
        signer = c2pa.Signer.from_info(info)
        manifest = {"claim_generator_info": [{"name": "TraceLens tests", "version": "0.1"}],
                    "title": "test", "assertions": [{"label": "c2pa.actions", "data": {"actions": [
                        {"action": "c2pa.created",
                         "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture"}]}}]}
        with c2pa.Builder(json.dumps(manifest)) as b:
            b.sign_file(str(src), str(dst), signer)
        return dst
    except Exception as e:  # pragma: no cover - environment dependent
        print("C2PA signing failed:", type(e).__name__, e)
        return None
