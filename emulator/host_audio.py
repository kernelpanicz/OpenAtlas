#!/usr/bin/env python3
"""Host audio output for the IPX emulator.

The guest kernel has no sound card driver, so the guest's /usr/bin/aplay
sends each WAV file over TCP to this server (10.0.2.2 is the host in QEMU
user networking).  This server plays the WAV on the host speakers.
"""
import argparse
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

DEFAULT_PORT = int(os.environ.get("IPX_AUDIO_PORT", "1777"))
MAX_WAV_BYTES = 200 * 1024 * 1024


def log(message):
    stamp = time.strftime("%H:%M:%S")
    print("[%s] %s" % (stamp, message), flush=True)


def read_wav(conn):
    """Read one RIFF/WAVE file from the socket.

    The RIFF size gives the total length, so the guest does not need to
    close its write side before playback starts.
    """
    conn.settimeout(15)
    data = bytearray()
    while len(data) < 12:
        chunk = conn.recv(65536)
        if not chunk:
            return bytes(data)
        data += chunk

    total = None
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        riff_size = struct.unpack("<I", data[4:8])[0]
        total = riff_size + 8
        if total < 44 or total > MAX_WAV_BYTES:
            total = None

    if total is not None:
        while len(data) < total:
            chunk = conn.recv(min(65536, total - len(data)))
            if not chunk:
                break
            data += chunk
        return bytes(data[:total])

    while len(data) < MAX_WAV_BYTES:
        chunk = conn.recv(65536)
        if not chunk:
            break
        data += chunk
    return bytes(data)


def play_wav(wav_path):
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(
            wav_path,
            winsound.SND_FILENAME | winsound.SND_NODEFAULT,
        )
        return

    for player in (
        ["paplay", wav_path],
        ["aplay", "-q", wav_path],
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", wav_path],
    ):
        if shutil.which(player[0]):
            subprocess.run(player, check=True)
            return
    raise RuntimeError("no audio player found on the host")


def handle_client(conn, addr, play_lock):
    try:
        wav = read_wav(conn)
        if not wav:
            log("empty connection from %s:%s" % addr)
            return
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            log("ignored %d non-WAV bytes from %s:%s" % (len(wav), addr[0], addr[1]))
            return

        path = None
        try:
            fd, path = tempfile.mkstemp(suffix=".wav", prefix="ipx_audio_")
            with os.fdopen(fd, "wb") as f:
                f.write(wav)
            with play_lock:
                log("playing %d bytes WAV from %s:%s" % (len(wav), addr[0], addr[1]))
                try:
                    play_wav(path)
                    log("playback finished")
                except Exception as exc:
                    log("playback failed: %s" % exc)
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
    except Exception as exc:
        log("audio connection error: %s" % exc)
    finally:
        try:
            conn.close()
        except OSError:
            pass


def main():
    parser = argparse.ArgumentParser(description="Play guest WAV audio on the host speakers.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((args.host, args.port))
    except OSError as exc:
        log("cannot listen on %s:%d: %s" % (args.host, args.port, exc))
        sys.exit(1)
    server.listen(8)
    log("host audio player listening on %s:%d" % (args.host, args.port))

    play_lock = threading.Lock()
    while True:
        try:
            conn, addr = server.accept()
        except KeyboardInterrupt:
            break
        thread = threading.Thread(target=handle_client, args=(conn, addr, play_lock), daemon=True)
        thread.start()

    server.close()


if __name__ == "__main__":
    main()
