from hmac import compare_digest


def valid_service_secret(secret: str) -> bool:
    return bool(secret) and all(33 <= ord(char) <= 126 for char in secret)


def matches_bearer(header: str, secret: str) -> bool:
    if not valid_service_secret(secret):
        return False
    scheme, _, credential = header.partition(" ")
    return scheme.lower() == "bearer" and compare_digest(
        credential.encode("utf-8"), secret.encode("ascii")
    )
