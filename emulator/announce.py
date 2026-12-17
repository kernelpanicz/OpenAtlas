#!/usr/bin/env python3
"""Play an MP3 file as an announcement on the emulated AtlasIED IPX.

Usage:
  python emulator/announce.py [file.mp3]

Without an argument the script asks for the MP3 file name.  It converts
the MP3 to a 16 kHz mono WAV, uploads it to the device as the test prompt,
and triggers the device's audio output (see host_audio.py).
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import wave

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_HOST = os.environ.get("IPX_API_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("IPX_API_PORT", "7436"))
CHUNK_SIZE = 2048


class ApiError(Exception):
    pass


class ApiClient:
    """Minimal client for the device's raw WebSocket API on port 7436."""

    def __init__(self, host, port, timeout=10):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            "GET / HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ) % (host, port, key)
        self.sock.sendall(request.encode("ascii"))

        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ApiError("WebSocket handshake failed")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        status_line = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        expected = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        ).decode()
        if " 101 " not in status_line:
            raise ApiError("WebSocket handshake failed: %s" % status_line)
        if expected.encode() not in head:
            raise ApiError("WebSocket handshake key mismatch")

    def set_timeout(self, seconds):
        self.sock.settimeout(seconds)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _send_frame(self, opcode, payload):
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_exact(self, count):
        while len(self.buf) < count:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ApiError("connection closed by device")
            self.buf += chunk
        out, self.buf = self.buf[:count], self.buf[count:]
        return out

    def _recv_message(self):
        fragments = bytearray()
        while True:
            b1, b2 = self._recv_exact(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise ApiError("device closed the WebSocket")
            if opcode in (0x0, 0x1, 0x2):
                fragments += payload
                if fin:
                    return bytes(fragments)

    @staticmethod
    def _parse_response(message):
        text = message.decode("utf-8", "replace")
        head, _, body = text.partition("\n\n")
        lines = [line.rstrip("\r") for line in head.split("\n")]
        status = 0
        if lines:
            match = re.match(r"HTTP/1\.1 (\d+)", lines[0])
            if match:
                status = int(match.group(1))
        request_id = None
        for line in lines[1:]:
            match = re.match(r"X-Request-ID:(.*)", line)
            if match:
                request_id = match.group(1).strip()
        payload = None
        if body.strip():
            try:
                payload = json.loads(body)
            except ValueError:
                payload = body.strip()
        return status, request_id, payload

    def send(self, request_line, headers, body=None):
        lines = ["HTTP/1.1"]
        lines.extend(headers)
        raw = request_line + " " + "\n".join(lines) + "\n\n"
        if body is not None:
            raw += json.dumps(body)
        self._send_frame(0x1, raw.encode("utf-8"))

    def wait_for(self, request_id):
        while True:
            status, rid, payload = self._parse_response(self._recv_message())
            if rid == request_id:
                return status, payload

    def login(self, user, password):
        basic = base64.b64encode(("%s:%s" % (user, password)).encode()).decode("ascii")
        self.send(
            "POST /authentication",
            ["Content-Length: 0", "Authorization: Basic " + basic, "X-Request-ID: login"],
        )
        status, payload = self.wait_for("login")
        if status != 200 or not isinstance(payload, dict) or not payload.get("token"):
            raise ApiError("login failed (HTTP %d)" % status)
        self.token = payload["token"]
        return self.token

    def auth_headers(self, request_id, extra=None):
        headers = ["Authorization : Bearer " + self.token, "X-Request-ID: " + request_id]
        if extra:
            headers.extend(extra)
        return headers


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.path.join(local, "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
        os.path.join(os.environ.get("USERPROFILE", ""), "scoop", "shims", "ffmpeg.exe"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def resolve_mp3(typed):
    typed = typed.strip().strip('"').strip("'")
    if not typed:
        return None
    candidates = [typed]
    if not typed.lower().endswith(".mp3"):
        candidates.append(typed + ".mp3")
    bases = [os.getcwd(), PROJECT_ROOT, os.path.join(PROJECT_ROOT, "emulator")]
    for item in list(candidates):
        if not os.path.isabs(item):
            for base in bases:
                full = os.path.join(base, item)
                if os.path.isfile(full):
                    return os.path.abspath(full)
        elif os.path.isfile(item):
            return os.path.abspath(item)
    return None


def convert_to_wav(mp3_path, ffmpeg):
    fd, wav_path = tempfile.mkstemp(suffix=".wav", prefix="ipx_announce_")
    os.close(fd)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-i", mp3_path,
        "-ar", "16000", "-ac", "1", "-acodec", "pcm_s16le", wav_path,
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0 or not os.path.isfile(wav_path) or os.path.getsize(wav_path) < 44:
        error = result.stderr.decode("utf-8", "replace").strip()
        try:
            os.unlink(wav_path)
        except OSError:
            pass
        raise ApiError("ffmpeg could not convert the MP3: %s" % (error or "unknown error"))
    return wav_path


def wav_duration(path):
    with wave.open(path, "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
    return (frames / float(rate)) if rate else 0.0


def upload_file(client, device_path, filename, data):
    total = len(data)
    start = 0
    while start < total:
        end = min(start + CHUNK_SIZE, total) - 1
        chunk = data[start:end + 1]
        body = {
            "filename": filename,
            "content": base64.b64encode(chunk).decode("ascii"),
            "length": total,
        }
        client.send(
            "POST " + device_path,
            client.auth_headers(
                "audio-chunk-upload",
                ["Content-Range: bytes %d-%d / %d" % (start, end, total)],
            ),
            body,
        )
        status, payload = client.wait_for("audio-chunk-upload")
        if status not in (200, 206):
            raise ApiError("upload failed at byte %d (HTTP %d)" % (start, status))
        start = end + 1


def announce_once(client, mp3_path, ffmpeg):
    wav_path = convert_to_wav(mp3_path, ffmpeg)
    try:
        duration = wav_duration(wav_path)
        with open(wav_path, "rb") as f:
            data = f.read()
        print("Converting %s to WAV (%.1f seconds)..." % (os.path.basename(mp3_path), duration), flush=True)
        print("Uploading announcement to the device...", flush=True)
        upload_file(client, "/file//mnt/data/audio/test.wav", "test.wav", data)
        client.set_timeout(max(60.0, duration + 60.0))
        print("Playing announcement...", flush=True)
        start_time = time.time()
        client.send(
            "POST /test/audio",
            client.auth_headers("test-audio"),
        )
        status, payload = client.wait_for("test-audio")
        if status != 200:
            raise ApiError("device rejected the announcement (HTTP %d)" % status)
        elapsed = time.time() - start_time
        remaining = duration - elapsed
        if remaining > 0:
            time.sleep(remaining + 0.4)
        print("Announcement finished.", flush=True)
    finally:
        try:
            os.unlink(wav_path)
        except OSError:
            pass


def main():
    parser = argparse.ArgumentParser(description="Play an MP3 as an announcement on the emulated IPX.")
    parser.add_argument("mp3", nargs="?", help="MP3 file to play (prompted if omitted)")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--user", default="admin")
    parser.add_argument("--password", default="123456")
    args = parser.parse_args()

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("Error: ffmpeg was not found. Install ffmpeg to convert MP3 files.", file=sys.stderr)
        return 1

    client = None
    try:
        pending = args.mp3
        while True:
            if pending is not None:
                typed = pending
                pending = None
            else:
                try:
                    typed = input("Type the MP3 file name to play for the announcement: ")
                except EOFError:
                    typed = ""
            if not typed.strip():
                break
            mp3_path = resolve_mp3(typed)
            if not mp3_path:
                print("File not found: %s" % typed.strip().strip('"').strip("'"), file=sys.stderr)
                if args.mp3:
                    return 1
                continue
            if not mp3_path.lower().endswith(".mp3"):
                print("Error: the file must be an .mp3 file.", file=sys.stderr)
                if args.mp3:
                    return 1
                continue

            if client is None:
                try:
                    client = ApiClient(args.host, args.port)
                    client.login(args.user, args.password)
                except (OSError, ApiError) as exc:
                    print("Error: cannot connect to the device API at %s:%d (%s)." % (
                        args.host, args.port, exc), file=sys.stderr)
                    return 1
            try:
                announce_once(client, mp3_path, ffmpeg)
            except (OSError, ApiError) as exc:
                print("Error: %s" % exc, file=sys.stderr)
                if args.mp3:
                    return 1
                continue
            if args.mp3:
                break
            print("Type another MP3 file name, or press Enter to quit.", flush=True)
    finally:
        if client is not None:
            client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
