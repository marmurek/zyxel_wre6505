"""Minimal read-only TFTP server (RFC 1350, octet mode) for one directory.

Usage: python3 tftpd.py <root-dir> [listen-ip]

Serves files from <root-dir> to the Ralink U-Boot TFTP client. Binding UDP
port 69 requires root unless net.ipv4.ip_unprivileged_port_start <= 69.
"""
import os, socket, struct, sys
root = sys.argv[1]
listen_ip = sys.argv[2] if len(sys.argv) > 2 else "192.168.1.5"
srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind((listen_ip, 69))
print("listening", flush=True)
while True:
    pkt, peer = srv.recvfrom(1500)
    if len(pkt) < 4 or struct.unpack("!H", pkt[:2])[0] != 1:
        continue
    name = pkt[2:].split(b"\0")[0].decode(errors="replace")
    path = os.path.join(root, os.path.basename(name))
    print("RRQ", peer, name, flush=True)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((listen_ip, 0)); s.settimeout(2)
    if not os.path.isfile(path):
        s.sendto(struct.pack("!HH", 5, 1) + b"File not found\0", peer); s.close(); continue
    data = open(path, "rb").read()
    blk, off, ok = 1, 0, True
    while ok:
        chunk = data[off:off + 512]
        for _ in range(10):
            s.sendto(struct.pack("!HH", 3, blk & 0xFFFF) + chunk, peer)
            try:
                a, _p = s.recvfrom(100)
                if len(a) >= 4 and struct.unpack("!HH", a[:4]) == (4, blk & 0xFFFF):
                    break
            except socket.timeout:
                pass
        else:
            print("timeout at block", blk, flush=True); ok = False; break
        if len(chunk) < 512:
            break
        blk += 1; off += 512
    print("done", name, off + len(chunk) if ok else "FAILED", flush=True)
    s.close()
