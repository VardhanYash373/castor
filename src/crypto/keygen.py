import os
import hashlib

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization


def _default_keys_dir() -> str:
    return os.path.join(os.getcwd(), "keys")


def generate_key_pair(keys_dir: str = None) -> tuple[str, str]:
    if keys_dir is None:
        keys_dir = _default_keys_dir()

    os.makedirs(keys_dir, exist_ok=True)

    private_key = ec.generate_private_key(ec.SECP256R1())

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    priv_path = os.path.join(keys_dir, "private.pem")
    pub_path = os.path.join(keys_dir, "public.pem")

    with open(priv_path, "wb") as f:
        f.write(private_pem)
    with open(pub_path, "wb") as f:
        f.write(public_pem)

    print(f"[keygen] Private key -> {priv_path}")
    print(f"[keygen] Public key  -> {pub_path}")

    return priv_path, pub_path


def generate_private_key_file(path: str) -> tuple[str, str]:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    private_key = ec.generate_private_key(ec.SECP256R1())

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(private_pem)

    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()

    return public_key_fingerprint(private_key.public_key()), public_pem


def load_private_key(path: str):
    with open(path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def load_public_key(path: str):
    with open(path, "rb") as f:
        return serialization.load_pem_public_key(f.read())


def load_public_key_from_pem(pem) -> object:
    data = pem.encode() if isinstance(pem, str) else pem
    return serialization.load_pem_public_key(data)


def public_key_fingerprint(public_key) -> str:
    der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return hashlib.sha256(der).hexdigest()


def fingerprint_from_public_path(path: str) -> str:
    return public_key_fingerprint(load_public_key(path))


def fingerprint_from_private_path(path: str) -> str:
    return public_key_fingerprint(load_private_key(path).public_key())


if __name__ == "__main__":
    generate_key_pair()

