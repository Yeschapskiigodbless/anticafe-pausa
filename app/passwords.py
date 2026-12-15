"""Argon2id for new passwords; verify legacy Werkzeug hashes during migration."""
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from werkzeug.security import check_password_hash as legacy_verify

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

def generate_password_hash(password):
    return _hasher.hash(password)

def check_password_hash(encoded, password):
    if not encoded or len(password) > 128:
        return False
    try:
        if encoded.startswith('$argon2id$'):
            return _hasher.verify(encoded, password)
        if encoded.startswith(('scrypt:', 'pbkdf2:')):
            return legacy_verify(encoded, password)
    except (VerificationError, InvalidHashError, ValueError):
        return False
    return False

def needs_rehash(encoded):
    return not encoded.startswith('$argon2id$') or _hasher.check_needs_rehash(encoded)
