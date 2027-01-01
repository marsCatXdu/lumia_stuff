"""Run on a trusted local machine. Only relay.env goes to the VPS."""

import hashlib
import ipaddress
import os
import secrets
import sys
import zlib


def credentials(ip):
    ip = ipaddress.IPv4Address(ip)
    if not ip.is_global or ip.is_multicast:
        raise ValueError("A public, unicast IPv4 address is required")
    send, read, key = (secrets.token_hex(16) for _ in range(3))

    def sha(s):
        return hashlib.sha256(s.encode("ascii")).hexdigest()

    def code(role, token):
        text = f"{role}/{ip}/{token}/{key}"
        return f"{text}/{zlib.crc32(text.encode('ascii')):08x}"

    config = f"RELAY_IP={ip}\nSEND_SHA={sha(send)}\nREAD_SHA={sha(read)}\n"
    return config, code("a", send), code("w", read)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 pair.py PUBLIC_IPV4")
    try:
        env, android, lumia = credentials(sys.argv[1])
        with os.fdopen(
            os.open("relay.env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", newline="\n"
        ) as f:
            f.write(env)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print("Keep both lines private. Save them separately from the server in a password manager.")
    print("Android\n" + android + "\nLumia\n" + lumia)
    print("Copy only relay.env and the server directory to the VPS.")
