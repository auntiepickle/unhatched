#!/usr/bin/env python3
"""Exercise the Hatch's own Spotify Connect endpoint (/spotify_info) without a Spotify account.

  info      GET the device info a Spotify app reads, and check its shape.
  garbage   POST malformed login requests; the device must refuse them and stay up.
  fakelogin POST a login request that is well formed (key exchange, MAC and layout are right) but carries
            made-up credentials for a user that does not exist. The device accepts the request, connects to
            Spotify and is refused there: this runs the whole login path short of a real account.

Usage: zeroconf_selftest.py <host> info|garbage|fakelogin
No secrets are read or sent. Needs the `cryptography` package for fakelogin.
"""
import base64, hashlib, hmac, json, os, sys, urllib.parse, urllib.request

# Oakley group 1 (768 bit), generator 2: the group Spotify's zeroconf login uses.
P = int("FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
        "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A63A3620FFFFFFFFFFFFFFFF", 16)


def get_info(host):
    with urllib.request.urlopen(f"http://{host}/spotify_info?action=getInfo", timeout=10) as r:
        return json.loads(r.read().decode())


def post(host, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(f"http://{host}/spotify_info", data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def varint(n):
    return bytes([n]) if n < 0x80 else bytes([(n & 0x7F) | 0x80, n >> 7])


def fake_blob(info, user):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    device_id = info["deviceID"]
    dev_pub = int.from_bytes(base64.b64decode(info["publicKey"]), "big")
    x = int.from_bytes(os.urandom(95), "big")
    my_pub = pow(2, x, P).to_bytes(96, "big")
    shared = pow(dev_pub, x, P).to_bytes(96, "big")

    # Inner layer: [1 byte][len, bytes][1 byte][auth type][1 byte][len, auth data], padded to 16.
    auth = os.urandom(64)
    plain = b"I" + varint(len(user)) + user.encode() + b"P" + varint(1) + b"Q" + varint(len(auth)) + auth
    plain += b"\0" * (-len(plain) % 16)
    raw = bytearray(plain)
    for j in range(16, len(raw)):
        raw[j] ^= raw[j - 16]
    secret = hashlib.sha1(device_id.encode()).digest()
    base = hashlib.pbkdf2_hmac("sha1", secret, user.encode(), 256, 20)
    key = hashlib.sha1(base).digest() + b"\x00\x00\x00\x14"
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    inner = base64.b64encode(enc.update(bytes(raw)) + enc.finalize())

    # Outer layer: iv + AES-128-CTR(inner) + HMAC-SHA1.
    base_key = hashlib.sha1(shared).digest()[:16]
    checksum_key = hmac.new(base_key, b"checksum", hashlib.sha1).digest()
    encryption_key = hmac.new(base_key, b"encryption", hashlib.sha1).digest()[:16]
    iv = os.urandom(16)
    c = Cipher(algorithms.AES(encryption_key), modes.CTR(iv)).encryptor()
    encrypted = c.update(inner) + c.finalize()
    mac = hmac.new(checksum_key, encrypted, hashlib.sha1).digest()
    return base64.b64encode(iv + encrypted + mac).decode(), base64.b64encode(my_pub).decode()


def main():
    host, what = sys.argv[1], sys.argv[2]
    info = get_info(host)
    need = ["status", "deviceID", "publicKey", "remoteName", "version"]
    missing = [k for k in need if k not in info]
    print("info:", {k: (v if k != "publicKey" else f"<{len(base64.b64decode(v))} bytes>") for k, v in info.items()})
    if missing or len(base64.b64decode(info["publicKey"])) != 96:
        sys.exit(f"FAIL: info incomplete {missing}")
    if what == "info":
        print("OK")
        return
    if what == "garbage":
        key96 = base64.b64encode(os.urandom(96)).decode()
        cases = {
            "empty": {},
            "short blob": {"action": "addUser", "userName": "x", "blob": "AAAA", "clientKey": key96},
            "bad key": {"action": "addUser", "userName": "x", "blob": base64.b64encode(os.urandom(300)).decode(), "clientKey": "AAAA"},
            "random blob (MAC must fail)": {"action": "addUser", "userName": "x", "blob": base64.b64encode(os.urandom(300)).decode(), "clientKey": key96},
            "not base64": {"action": "addUser", "userName": "x", "blob": "!" * 400, "clientKey": "?" * 128},
            "oversized": {"action": "addUser", "userName": "x" * 600, "blob": "A" * 1200, "clientKey": key96},
        }
        for name, fields in cases.items():
            print(f"{name}: HTTP {post(host, fields)}")
        get_info(host)
        print("OK: device still answers")
        return
    if what == "fakelogin":
        user = "hatch-selftest-" + os.urandom(4).hex()
        blob, key = fake_blob(info, user)
        print("POST:", post(host, {"action": "addUser", "userName": user, "blob": blob, "clientKey": key,
                                   "deviceName": "selftest", "tokenType": "default"}))
        return
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
