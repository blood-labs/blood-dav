"""RFC 7616 fixture for the local test server, independent of the Blood implementation."""
import hashlib
import re
import secrets
import threading


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Digest:
    def __init__(self, challenge, pair, *, userhash=False):
        nonce = re.search(r'\bnonce="([A-Za-z0-9_-]+)"', challenge)
        if not (nonce and challenge.startswith("Digest ") and 'realm="blood-dav"' in challenge
                and 'algorithm=SHA-256' in challenge and 'qop="auth"' in challenge):
            raise ValueError("expected a blood-dav SHA-256 challenge")
        self.nonce = nonce[1]
        self.cnonce = secrets.token_hex(12)
        self.count = 0
        self.lock = threading.Lock()
        user, password = pair.split(":", 1)
        self.ha1 = sha(f"{user}:blood-dav:{password}")
        self.name = sha(f"{user}:blood-dav") if userhash else user
        self.userhash = userhash

    def sign(self, method, target):
        with self.lock:
            self.count += 1
            nc = f"{self.count:08x}"
        a2 = sha(f"{method}:{target}")
        response = sha(f"{self.ha1}:{self.nonce}:{nc}:{self.cnonce}:auth:{a2}")
        return (f'Digest username="{self.name}", realm="blood-dav", nonce="{self.nonce}", '
                f'uri="{target}", algorithm=SHA-256, qop=auth, nc={nc}, cnonce="{self.cnonce}", '
                f'response="{response}", userhash={str(self.userhash).lower()}')
