"""Linux Bluetooth connection setup, including Python builds without BlueZ headers."""

import contextlib
import errno
import os
import select
import socket
import struct
import sys

# Linux uapi and BlueZ lib/bluetooth/l2cap.h
AF_BLUETOOTH = getattr(socket, "AF_BLUETOOTH", 31)
BTPROTO_L2CAP = getattr(socket, "BTPROTO_L2CAP", 0)
SOL_BLUETOOTH, BT_SECURITY = 274, 4
SOL_L2CAP, L2CAP_OPTIONS = 6, 1
AACP_PSM = 0x1001


def sockaddr(mac, psm):
    """Native family, little-endian PSM and bdaddr, zero CID and BR/EDR type."""
    addr = bytes.fromhex(mac.replace(":", ""))
    if len(addr) != 6:
        raise ValueError("Invalid Bluetooth address")
    return struct.pack("=H", AF_BLUETOOTH) + struct.pack("<H6s4x", psm, addr[::-1])


def connect_linux(sock, local, peer):
    # python-build-standalone lacks CPython's Bluetooth address tuple conversion.
    # Only bind/connect need native addresses. Keep IO and ownership in socket.socket.
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    for operation, endpoint in ((libc.bind, sockaddr(local, 0)), (libc.connect, sockaddr(peer, AACP_PSM))):
        operation.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        operation.restype = ctypes.c_int
        if operation(sock.fileno(), endpoint, len(endpoint)) == 0:
            continue
        error = ctypes.get_errno()
        if operation == libc.connect and error == errno.EINPROGRESS:
            if not select.select([], [sock], [], sock.gettimeout())[1]:
                raise TimeoutError("AirPods connection timed out")
            error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if not error:
                continue
        raise OSError(error, os.strerror(error))


@contextlib.contextmanager
def channel(local, peer):
    if sys.platform != "linux":
        raise RuntimeError("AirPods Bluetooth commands require Linux.")
    with socket.socket(AF_BLUETOOTH, socket.SOCK_SEQPACKET, BTPROTO_L2CAP) as sock:
        sock.settimeout(6)
        sock.setsockopt(SOL_BLUETOOTH, BT_SECURITY, bytes((2, 0)))
        options = bytearray(sock.getsockopt(SOL_L2CAP, L2CAP_OPTIONS, 12))
        struct.pack_into("=H", options, 2, 2582)
        sock.setsockopt(SOL_L2CAP, L2CAP_OPTIONS, options)
        if hasattr(socket, "BTPROTO_L2CAP"):
            sock.bind((local, 0))
            sock.connect((peer, AACP_PSM))
        else:
            connect_linux(sock, local, peer)
        yield sock
