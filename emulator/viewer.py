#!/usr/bin/env python3
"""Show the IPX LCD framebuffer in a host window.

The guest fbsend program connects to this viewer and sends changed rows of the
1920x480 16bpp Xvfb screen, plus scroll-shift frames for the startup banner.
This is much faster than the guest x11vnc server.
"""
import argparse
import os
import socket
import struct
import threading
import tkinter as tk

from PIL import Image, ImageTk
import time

W, H, BPP = 1920, 480, 16
ROW_BYTES = W * BPP // 8
FRAME_BYTES = ROW_BYTES * H

MSG_END = 0xFFFF
MSG_HEARTBEAT = 0xFFFE
MSG_SHIFT = 0xFFFD
MSG_RECT = 0xFFFC


class Viewer:
    def __init__(self, port, snapshot=""):
        self.port = port
        self.snapshot = snapshot
        self.last_snapshot = 0.0
        self.snapshot_event = threading.Event()
        self.frame = bytearray(FRAME_BYTES)
        self.lock = threading.Lock()
        self.dirty = threading.Event()
        self.connected = threading.Event()
        self.stop = threading.Event()
        self.has_frame = False
        self.first_frame = False
        self.server = None
        self.last_draw_size = (0, 0)

        self.root = tk.Tk()
        self.root.title("AtlasIED IPX LCD")
        self.root.configure(bg="black")
        self.label = tk.Label(
            self.root,
            bg="black",
            fg="white",
            text="Waiting for the IPX display...",
            font=("Segoe UI", 16),
        )
        self.label.pack(fill=tk.BOTH, expand=True)
        self.photo = None
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        max_w = max(320, sw - 120)
        max_h = max(120, sh - 160)
        scale = min(max_w / W, max_h / H, 1.0)
        self.root.geometry("%dx%d" % (int(W * scale), int(H * scale)))
        self.root.minsize(320, 80)

        self.thread = threading.Thread(target=self.reader, daemon=True)
        self.thread.start()
        if self.snapshot:
            self.snapshot_thread = threading.Thread(
                target=self.snapshot_loop, daemon=True)
            self.snapshot_thread.start()
        self.root.after(16, self.update)

    def reader(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(1)
        srv.settimeout(0.5)
        self.server = srv
        print("viewer: listening on 127.0.0.1:%d" % self.port, flush=True)
        while not self.stop.is_set():
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            print("viewer: connected from %s:%d" % addr, flush=True)
            self.connected.set()
            try:
                self.handle(conn)
            except Exception as exc:
                if not self.stop.is_set():
                    print("viewer: connection error: %s" % exc, flush=True)
            finally:
                conn.close()
                self.connected.clear()
                if not self.stop.is_set():
                    print("viewer: disconnected", flush=True)

    @staticmethod
    def recv_exact(conn, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return bytes(buf)

    @classmethod
    def decode_row(cls, conn, width=W):
        raw_len = width * 2
        sz = struct.unpack("<H", cls.recv_exact(conn, 2))[0]
        if sz & 0x8000:
            n = sz & 0x7FFF
            if n != raw_len:
                raise ValueError("bad raw row length %d for width %d" % (n, width))
            return cls.recv_exact(conn, n)
        if sz == 0 or sz % 4:
            raise ValueError("bad compressed row size %d" % sz)
        comp = cls.recv_exact(conn, sz)
        parts = []
        total = 0
        for o in range(0, sz, 4):
            cnt = comp[o] | (comp[o + 1] << 8)
            if cnt == 0:
                raise ValueError("zero run")
            total += cnt
            if total > width:
                raise ValueError("row too long")
            parts.append(comp[o + 2:o + 4] * cnt)
        if total != width:
            raise ValueError("bad row pixels %d" % total)
        return b"".join(parts)

    def handle(self, conn):
        magic, w, h, bpp = struct.unpack("<4sHHH", self.recv_exact(conn, 10))
        if magic != b"IPXC" or w != W or h != H or bpp != BPP:
            raise ValueError("bad header %r %dx%d %dbpp" % (magic, w, h, bpp))
        pending = []
        while not self.stop.is_set():
            start, count = struct.unpack("<HH", self.recv_exact(conn, 4))
            if start == MSG_END and count == 0:
                if pending:
                    with self.lock:
                        for op in pending:
                            kind = op[0]
                            if kind == "shift":
                                dx = op[1]
                                shift_bytes = dx * 2
                                keep = ROW_BYTES - shift_bytes
                                zeros = bytes(shift_bytes)
                                for y in range(H):
                                    off = y * ROW_BYTES
                                    self.frame[off:off + keep] = \
                                        self.frame[off + shift_bytes:off + ROW_BYTES]
                                    self.frame[off + keep:off + ROW_BYTES] = zeros
                            elif kind == "rect":
                                _, y0, nrows, x, width, rows = op
                                wb = width * 2
                                off = y0 * ROW_BYTES + x * 2
                                for data in rows:
                                    self.frame[off:off + wb] = data
                                    off += ROW_BYTES
                            else:
                                _, start_row, rows = op
                                off = start_row * ROW_BYTES
                                for data in rows:
                                    self.frame[off:off + ROW_BYTES] = data
                                    off += ROW_BYTES
                    pending.clear()
                self.has_frame = True
                self.dirty.set()
                if self.snapshot:
                    self.snapshot_event.set()
                continue
            if start == MSG_HEARTBEAT and count == 0:
                continue
            if start == MSG_SHIFT:
                if count == 0 or count >= W:
                    raise ValueError("bad shift %d" % count)
                pending.append(("shift", count))
                continue
            if start == MSG_RECT:
                if count == 0 or count > H:
                    raise ValueError("bad rect rows %d" % count)
                x, y0, width = struct.unpack("<HHH", self.recv_exact(conn, 6))
                if width == 0 or x + width > W or y0 + count > H:
                    raise ValueError("bad rect x=%d y=%d w=%d rows=%d" % (
                        x, y0, width, count))
                rows = [self.decode_row(conn, width) for _ in range(count)]
                pending.append(("rect", y0, count, x, width, rows))
                continue
            if start >= H or count == 0 or start + count > H:
                raise ValueError("bad block %d+%d" % (start, count))
            rows = [self.decode_row(conn, W) for _ in range(count)]
            pending.append(("rows", start, rows))

    def snapshot_loop(self):
        while not self.stop.is_set():
            self.snapshot_event.wait(0.2)
            if self.stop.is_set():
                break
            if not self.snapshot_event.is_set():
                continue
            self.snapshot_event.clear()
            now = time.time()
            if now - self.last_snapshot < 0.5:
                continue
            self.last_snapshot = now
            try:
                with self.lock:
                    raw = bytes(self.frame)
                img = Image.frombuffer("RGB", (W, H), raw, "raw", "BGR;16", 0, 1)
                tmp = self.snapshot + ".tmp"
                img.save(tmp, "PNG")
                os.replace(tmp, self.snapshot)
            except Exception:
                pass

    def size_changed(self):
        lw = self.label.winfo_width()
        lh = self.label.winfo_height()
        return (lw, lh) != self.last_draw_size

    def update(self):
        if self.stop.is_set():
            return
        if self.has_frame and (self.dirty.is_set() or self.size_changed()):
            self.dirty.clear()
            with self.lock:
                raw = bytes(self.frame)
            img = Image.frombuffer("RGB", (W, H), raw, "raw", "BGR;16", 0, 1)
            lw = self.label.winfo_width()
            lh = self.label.winfo_height()
            if lw < 2 or lh < 2:
                lw, lh = W, H
            scale = min(lw / W, lh / H)
            tw = max(1, int(W * scale))
            th = max(1, int(H * scale))
            if (tw, th) != (W, H):
                img = img.resize((tw, th), Image.Resampling.BILINEAR)
            if self.photo is None or self.size_changed():
                self.photo = ImageTk.PhotoImage(img)
                self.label.config(image=self.photo, text="")
                self.last_draw_size = (lw, lh)
            else:
                self.photo.paste(img)
            if not self.first_frame:
                self.first_frame = True
                print("viewer: first frame received", flush=True)
        self.root.after(16, self.update)

    def close(self):
        self.stop.set()
        self.snapshot_event.set()
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=1779)
    parser.add_argument("--snapshot", default="")
    args = parser.parse_args()
    Viewer(args.port, args.snapshot).run()


if __name__ == "__main__":
    main()
