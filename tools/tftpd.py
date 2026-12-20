"""Minimal read-only TFTP server (RFC 1350, octet mode) for one directory.

Usage: python3 tftpd.py <root-dir> [listen-ip]

Serves files from <root-dir> to the Ralink U-Boot TFTP client. Binding UDP
port 69 requires root unless net.ipv4.ip_unprivileged_port_start <= 69.
"""

import os
import socket
import struct
import sys
import time

OP_RRQ = 1
OP_DATA = 3
OP_ACK = 4
OP_ERROR = 5
BLOCK_SIZE = 512
TIMEOUT_S = 2.0
RETRIES = 10


def send_error(sock: socket.socket, peer: tuple[str, int], code: int, msg: str) -> None:
    """Send a TFTP ERROR packet."""
    sock.sendto(struct.pack("!HH", OP_ERROR, code) + msg.encode() + b"\0", peer)


def wait_for_ack(sock: socket.socket, peer: tuple[str, int], block: int) -> str:
    """Wait for the ACK of one block; return "ack", "timeout" or "error".

    Packets from other sources and ACKs of earlier blocks are ignored without
    retransmitting, so a delayed duplicate ACK does not cause every following
    block to be sent twice.
    """
    deadline = time.monotonic() + TIMEOUT_S
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout"
        sock.settimeout(remaining)
        try:
            pkt, src = sock.recvfrom(1500)
        except socket.timeout:
            return "timeout"
        if src != peer:
            send_error(sock, src, 5, "Unknown transfer ID")
            continue
        if len(pkt) < 4:
            continue
        opcode, number = struct.unpack("!HH", pkt[:4])
        if opcode == OP_ERROR:
            print("client error", number, pkt[4:].split(b"\0")[0], flush=True)
            return "error"
        if opcode == OP_ACK and number == block & 0xFFFF:
            return "ack"


def send_file(listen_ip: str, peer: tuple[str, int], data: bytes) -> bool:
    """Send data to peer from a new transfer socket; return True on success."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((listen_ip, 0))
        block, offset = 1, 0
        while True:
            chunk = data[offset : offset + BLOCK_SIZE]
            packet = struct.pack("!HH", OP_DATA, block & 0xFFFF) + chunk
            for _ in range(RETRIES):
                sock.sendto(packet, peer)
                result = wait_for_ack(sock, peer, block)
                if result == "ack":
                    break
                if result == "error":
                    return False
            else:
                print("timeout at block", block, flush=True)
                return False
            if len(chunk) < BLOCK_SIZE:
                return True
            block += 1
            offset += BLOCK_SIZE


def serve(root: str, listen_ip: str) -> None:
    """Answer read requests on port 69, one transfer at a time."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((listen_ip, 69))
        print("listening", flush=True)
        while True:
            pkt, peer = srv.recvfrom(1500)
            if len(pkt) < 4 or struct.unpack("!H", pkt[:2])[0] != OP_RRQ:
                continue
            name = pkt[2:].split(b"\0")[0].decode(errors="replace")
            # basename() keeps requests inside root.
            path = os.path.join(root, os.path.basename(name))
            print("RRQ", peer, name, flush=True)
            if not os.path.isfile(path):
                send_error(srv, peer, 1, "File not found")
                continue
            with open(path, "rb") as file:
                data = file.read()
            ok = send_file(listen_ip, peer, data)
            print("done", name, len(data) if ok else "FAILED", flush=True)


def main() -> None:
    """Parse arguments and run the server."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    serve(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "192.168.1.5")


if __name__ == "__main__":
    main()
