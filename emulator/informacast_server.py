#!/usr/bin/env python3
"""OpenAtlas InformaCast server with a custom tkinter GUI.

This server talks to the real AtlasIED IPX InformaCast client:

  * GET /InformaCast/resources/InformaCastSpeaker<MAC>.cfg  -> speaker config
  * GET /InformaCast/resources/InformaCastSIPSpeaker<MAC>.cfg
  * GET /InformaCast/admin?cmd=spkr&address=...             -> registration
  * GET /<speaker>/broadcast?start|stop|test...             -> speaker control

It sends G.711 u-law RTP audio (multicast by default) and accepts a test tone
or a WAV file, so it also works with the IPX emulator (speaker control port
8088, exposed by emulator/run.sh).

Run:
    python emulator/informacast_server.py
    python emulator/informacast_server.py --bind 0.0.0.0 --port 8081
    python emulator/informacast_server.py --headless
"""

import argparse
import array
import collections
import http.client
import http.server
import json
import math
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import wave

try:
    import tkinter as tk
    from tkinter import filedialog, ttk
except Exception:  # pragma: no cover - headless systems
    tk = None
    ttk = None

DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8081
DEFAULT_PASSWORD = "openatlas"
DEFAULT_STREAM = "239.0.1.2"
DEFAULT_RTP_PORT = 20502
DEFAULT_VOLUME = 10
DEFAULT_PRIORITY = 1
PAYLOAD_TYPE_PCMU = 0
SAMPLES_PER_PACKET = 160
SAMPLE_RATE = 8000
HERE = os.path.dirname(os.path.abspath(__file__))
TTS_SCRIPT = os.path.join(HERE, "tts.ps1")

# ---------------------------------------------------------------------------
# G.711 u-law helpers
# ---------------------------------------------------------------------------


def _linear_to_ulaw(sample):
    bias = 0x84
    clip = 32635
    if sample < 0:
        sign = 0x80
        sample = -sample
    else:
        sign = 0
    if sample > clip:
        sample = clip
    sample += bias
    exponent = 7
    mask = 0x4000
    while exponent > 0 and not (sample & mask):
        mask >>= 1
        exponent -= 1
    mantissa = (sample >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


_ULAW_TABLE = bytes(_linear_to_ulaw(s) for s in range(-32768, 32768))


def pcm16_to_ulaw(samples):
    table = _ULAW_TABLE
    return bytes(table[s + 32768] for s in samples)


def load_wav_ulaw(path):
    """Decode a PCM WAV file and resample it to 8 kHz mono G.711 u-law."""
    with wave.open(path, "rb") as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        rate = w.getframerate()
        frames = w.getnframes()
        raw = w.readframes(frames)
    if channels < 1 or width not in (1, 2, 4):
        raise ValueError("WAV must be 8/16/32-bit PCM")
    if width == 1:
        mono = [(b - 128) * 256 for b in raw]
    elif width == 2:
        arr = array.array("h")
        arr.frombytes(raw)
        if sys.byteorder != "little":
            arr.byteswap()
        mono = list(arr)
    else:
        arr = array.array("i")
        arr.frombytes(raw)
        if sys.byteorder != "little":
            arr.byteswap()
        mono = [x >> 16 for x in arr]
    if channels > 1:
        mono = [
            sum(mono[i : i + channels]) // channels
            for i in range(0, len(mono) - channels + 1, channels)
        ]
    if not mono:
        raise ValueError("WAV has no audio")
    if rate != SAMPLE_RATE:
        out_len = max(1, int(round(len(mono) * SAMPLE_RATE / float(rate))))
        resampled = []
        last = len(mono) - 1
        step = float(rate) / SAMPLE_RATE
        for i in range(out_len):
            pos = i * step
            i0 = int(pos)
            if i0 >= last:
                resampled.append(mono[last])
            else:
                frac = pos - i0
                a = mono[i0]
                b = mono[i0 + 1]
                resampled.append(int(a + (b - a) * frac))
        mono = resampled
    chunks = []
    silence = 0xFF  # u-law zero
    for i in range(0, len(mono), SAMPLES_PER_PACKET):
        part = pcm16_to_ulaw(mono[i : i + SAMPLES_PER_PACKET])
        if len(part) < SAMPLES_PER_PACKET:
            part += bytes([silence]) * (SAMPLES_PER_PACKET - len(part))
        chunks.append(part)
    return chunks


def tone_chunk(freq, start_index, amplitude=12000.0):
    table = _ULAW_TABLE
    omega = 2.0 * math.pi * float(freq) / SAMPLE_RATE
    out = bytearray(SAMPLES_PER_PACKET)
    for n in range(SAMPLES_PER_PACKET):
        s = int(amplitude * math.sin(omega * (start_index + n)))
        if s > 32767:
            s = 32767
        elif s < -32768:
            s = -32768
        out[n] = table[s + 32768]
    return bytes(out)


def write_tone_wav(path, freq, rate=8000, amplitude=12000.0, seconds=0.5):
    """Write a PCM WAV tone for the host audio monitor (looped)."""
    freq = float(freq)
    cycles = max(1, int(round(freq * seconds)))
    count = max(1, int(round(rate * cycles / freq)))
    frames = bytearray()
    omega = 2.0 * math.pi * freq / rate
    for i in range(count):
        s = int(amplitude * math.sin(omega * i))
        frames += struct.pack("<h", s)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


# ---------------------------------------------------------------------------
# Text to speech (Windows SAPI through tts.ps1; espeak fallback elsewhere)
# ---------------------------------------------------------------------------


def _powershell_exe():
    return (
        shutil.which("powershell.exe")
        or shutil.which("powershell")
        or shutil.which("pwsh")
    )


def list_tts_voices():
    """Return [{name, culture}] from the local SAPI voices."""
    ps = _powershell_exe()
    if not ps or not os.path.isfile(TTS_SCRIPT):
        return []
    try:
        res = subprocess.run(
            [
                ps,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                TTS_SCRIPT,
                "-ListVoices",
            ],
            capture_output=True,
            timeout=20,
        )
    except Exception:
        return []
    out = res.stdout.decode("utf-8", "replace")
    voices = []
    for line in out.splitlines():
        line = line.strip()
        if "|" not in line:
            continue
        name, culture = line.split("|", 1)
        name = name.strip()
        if name:
            voices.append({"name": name, "culture": culture.strip()})
    return voices


def synthesize_tts(text, voice="", rate=0):
    """Render text to a temporary WAV file and return its path."""
    text = (text or "").strip()
    if not text:
        raise ValueError("TTS text is empty")
    tmpdir = tempfile.gettempdir()
    fd, text_path = tempfile.mkstemp(prefix="openatlas_tts_", suffix=".txt", dir=tmpdir)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    fd, wav_path = tempfile.mkstemp(prefix="openatlas_tts_", suffix=".wav", dir=tmpdir)
    os.close(fd)
    try:
        ps = _powershell_exe()
        if ps and os.path.isfile(TTS_SCRIPT):
            try:
                rate_i = max(-10, min(10, int(rate)))
            except (TypeError, ValueError):
                rate_i = 0
            cmd = [
                ps,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                TTS_SCRIPT,
                "-TextFile",
                text_path,
                "-OutFile",
                wav_path,
                "-Rate",
                str(rate_i),
            ]
            if voice:
                cmd += ["-Voice", voice]
            res = subprocess.run(cmd, capture_output=True, timeout=60)
            if res.returncode != 0 or not os.path.isfile(wav_path) or os.path.getsize(wav_path) < 44:
                err = (res.stderr or res.stdout).decode("utf-8", "replace").strip()
                raise RuntimeError("TTS failed: %s" % (err[:200] or "PowerShell error"))
        else:
            espeak = shutil.which("espeak-ng") or shutil.which("espeak")
            if not espeak:
                raise RuntimeError("Text to speech needs Windows PowerShell or espeak")
            try:
                rate_i = max(-10, min(10, int(rate)))
            except (TypeError, ValueError):
                rate_i = 0
            cmd = [espeak, "-w", wav_path, "-s", str(max(80, 175 + rate_i * 18)), text]
            res = subprocess.run(cmd, capture_output=True, timeout=60)
            if res.returncode != 0 or not os.path.isfile(wav_path) or os.path.getsize(wav_path) < 44:
                raise RuntimeError("TTS engine failed")
        return wav_path
    except Exception:
        try:
            os.unlink(wav_path)
        except OSError:
            pass
        raise
    finally:
        try:
            os.unlink(text_path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Shared state, HTTP server and RTP sender
# ---------------------------------------------------------------------------


class Speaker:
    def __init__(self, mac, ip, port, reg_interval, fields):
        self.mac = mac
        self.ip = ip
        self.port = port
        self.reg_interval = reg_interval
        self.fields = fields
        self.first_seen = time.time()
        self.last_seen = self.first_seen
        self.heartbeats = 1

    def age(self):
        return time.time() - self.last_seen

    def online(self):
        limit = max(30.0, 3.0 * max(1, self.reg_interval))
        return self.age() <= limit

    def command_target(self, host_override, port_override):
        host = host_override.strip() or self.ip
        port = port_override or self.port
        if not host_override.strip():
            # QEMU slirp: the speaker connects from the host loopback, and
            # the host reaches its control server through IPX_SPEAKER_PORT.
            if self.ip in ("127.0.0.1", "::1") or self.ip.startswith("10.0.2."):
                host = "127.0.0.1"
                if not port_override:
                    try:
                        port = int(os.environ.get("IPX_SPEAKER_PORT", "8088"))
                    except ValueError:
                        port = 8088
        return host, port


class Broadcaster:
    """Owns the RTP multicast stream for the active broadcast."""

    def __init__(self, state):
        self.state = state
        self.lock = threading.Lock()
        self.thread = None
        self.stop_event = threading.Event()
        self.active = False
        self.generation = 0
        self.targets = []
        self.source_desc = ""
        self.stream = DEFAULT_STREAM
        self.rtp_port = DEFAULT_RTP_PORT

    def is_active(self):
        with self.lock:
            return self.active

    def status(self):
        with self.lock:
            if not self.active:
                return "Idle"
            return "LIVE: %s -> %d speaker(s) on %s:%d" % (
                self.source_desc,
                len(self.targets),
                self.stream,
                self.rtp_port,
            )

    def _run(self, gen, stop_event, stream, rtp_port, ttl, payload_iter, loop):
        state = self.state
        seq = random.randint(0, 0xFFFF)
        timestamp = random.randint(0, 0xFFFFFFFF)
        ssrc = random.getrandbits(32)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, ttl)
        except OSError:
            pass
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
        except OSError:
            pass
        packets = 0
        finished = False
        next_t = time.monotonic()
        try:
            while not stop_event.is_set():
                try:
                    payload = next(payload_iter)
                except StopIteration:
                    if loop and not stop_event.is_set():
                        payload_iter = state._payload_factory()
                        continue
                    finished = True
                    break
                header = struct.pack(
                    "!BBHII",
                    0x80,
                    PAYLOAD_TYPE_PCMU,
                    seq & 0xFFFF,
                    timestamp & 0xFFFFFFFF,
                    ssrc,
                )
                try:
                    sock.sendto(header + payload, (stream, rtp_port))
                except OSError as exc:
                    state.log("RTP send error: %s" % exc, "WARN")
                    if state._fail_fast():
                        break
                packets += 1
                seq = (seq + 1) & 0xFFFF
                timestamp = (timestamp + len(payload)) & 0xFFFFFFFF
                next_t += len(payload) / float(SAMPLE_RATE)
                delay = next_t - time.monotonic()
                if delay > 0:
                    stop_event.wait(delay)
                elif delay < -0.5:
                    next_t = time.monotonic()
        finally:
            sock.close()
            with self.lock:
                if self.generation == gen:
                    self.active = False
            if finished and not stop_event.is_set():
                state.log("Audio finished: %s" % self.source_desc, "INFO")
                state._audio_finished(gen)

    def start(
        self,
        targets,
        source_desc,
        payload_factory,
        stream,
        rtp_port,
        ttl,
        loop,
    ):
        self.stop(send_stop=False)
        stop_event = threading.Event()
        with self.lock:
            self.generation += 1
            gen = self.generation
            self.stop_event = stop_event
            self.active = True
            self.targets = list(targets)
            self.source_desc = source_desc
            self.stream = stream
            self.rtp_port = rtp_port
            self._payload_factory = payload_factory
        self.thread = threading.Thread(
            target=self._run,
            args=(
                gen,
                stop_event,
                stream,
                rtp_port,
                ttl,
                payload_factory(),
                loop,
            ),
            name="rtp-sender",
            daemon=True,
        )
        self.thread.start()

    def stop(self, send_stop=True):
        with self.lock:
            old_thread = self.thread
            self.stop_event.set()
            was_active = self.active
            self.active = False
            targets = list(self.targets)
        if old_thread is not None and old_thread is not threading.current_thread():
            old_thread.join(timeout=1.5)
        with self.lock:
            self.thread = None
        return was_active, targets


class HostAudioMonitor:
    """Play broadcast audio on this PC for emulated speakers.

    The emulated IPX has no DSP/multicast audio path, so the server plays the
    same audio locally while the emulated speaker accepts the broadcast.
    """

    def __init__(self, state):
        self.state = state
        self.lock = threading.Lock()
        self.proc = None
        self.temp_file = None
        self.playing = False
        self._winsound = None
        if sys.platform == "win32":
            try:
                import winsound
                self._winsound = winsound
            except Exception:
                self._winsound = None

    def is_playing(self):
        with self.lock:
            return self.playing

    def play(self, path, loop=False, temp_file=None):
        self.stop()
        with self.lock:
            self.temp_file = temp_file
        if self._winsound is not None:
            flags = self._winsound.SND_FILENAME | self._winsound.SND_ASYNC
            if loop:
                flags |= self._winsound.SND_LOOP
            try:
                self._winsound.PlaySound(path, flags)
                with self.lock:
                    self.playing = True
                self.state.log(
                    "Host audio monitor: playing %s%s"
                    % (os.path.basename(path), " (loop)" if loop else ""),
                    "INFO",
                )
                return True
            except Exception as exc:
                self.state.log("Host audio monitor failed: %s" % exc, "WARN")
                self.stop()
                return False
        # Non-Windows fallback: ffplay / paplay / aplay.
        candidates = []
        ffplay = shutil.which("ffplay")
        if ffplay:
            cmd = [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet"]
            if loop:
                cmd += ["-loop", "0"]
            candidates.append(cmd + [path])
        for exe_name in ("paplay", "aplay"):
            exe = shutil.which(exe_name)
            if exe:
                candidates.append([exe, path])
        for cmd in candidates:
            try:
                self.proc = subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                with self.lock:
                    self.playing = True
                self.state.log(
                    "Host audio monitor: playing %s%s"
                    % (os.path.basename(path), " (loop)" if loop else ""),
                    "INFO",
                )
                return True
            except Exception:
                self.proc = None
        self.state.log("Host audio monitor: no audio player found", "WARN")
        self.stop()
        return False

    def stop(self):
        with self.lock:
            ws = self._winsound
            proc = self.proc
            temp = self.temp_file
            self.proc = None
            self.temp_file = None
            was = self.playing
            self.playing = False
        if ws is not None:
            try:
                ws.PlaySound(None, 0)
            except Exception:
                pass
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        if temp:
            try:
                os.unlink(temp)
            except OSError:
                pass
        return was


class InformaCastState:
    def __init__(
        self,
        bind=DEFAULT_BIND,
        port=DEFAULT_PORT,
        password=DEFAULT_PASSWORD,
        speaker_host="",
        speaker_port=0,
        fail_fast=False,
    ):
        self.bind = bind
        self.port = port
        self.password = password
        self.speaker_host = speaker_host
        self.speaker_port = int(speaker_port or 0)
        self.fail_fast = bool(fail_fast)
        self.lock = threading.RLock()
        self.speakers = {}
        self.logs = collections.deque(maxlen=1000)
        self.log_seq = 0
        self.broadcaster = Broadcaster(self)
        self.audio_monitor = HostAudioMonitor(self)
        self._stop_lock = threading.Lock()
        self._last_stop_gen = -1
        self.started_at = time.time()
        self.httpd = None
        self.http_thread = None

    # -- logging ----------------------------------------------------------
    def log(self, msg, level="INFO"):
        stamp = time.strftime("%H:%M:%S")
        line = "%s [%s] %s" % (stamp, level, msg)
        print(line, flush=True)
        with self.lock:
            self.log_seq += 1
            self.logs.append((self.log_seq, line))

    def next_logs(self, since_seq):
        with self.lock:
            return [(seq, line) for seq, line in self.logs if seq > since_seq]

    def _fail_fast(self):
        return self.fail_fast

    # -- speaker registry -------------------------------------------------
    def register_speaker(self, mac, ip, port, reg_interval, fields):
        mac = (mac or "").strip().upper()
        if not mac:
            mac = "UNKNOWN"
        now = time.time()
        with self.lock:
            sp = self.speakers.get(mac)
            if sp is None:
                sp = Speaker(mac, ip, port, reg_interval, fields)
                self.speakers[mac] = sp
                is_new = True
            else:
                sp.ip = ip
                sp.port = port
                sp.reg_interval = reg_interval
                sp.fields = fields
                sp.last_seen = now
                sp.heartbeats += 1
                is_new = False
        if is_new:
            self.log(
                "Speaker registered: %s at %s:%d (interval %ss)"
                % (mac, ip, port, reg_interval),
                "OK",
            )
        elif sp.heartbeats <= 3 or sp.heartbeats % 10 == 0:
            self.log(
                "Heartbeat %s from %s (interval %ss)"
                % (mac, ip, reg_interval),
                "INFO",
            )
        return sp

    def select_speakers(self, macs):
        with self.lock:
            if macs:
                return [self.speakers[m] for m in macs if m in self.speakers]
            return list(self.speakers.values())

    def snapshot(self):
        with self.lock:
            speakers = []
            for sp in self.speakers.values():
                host, port = sp.command_target(self.speaker_host, self.speaker_port)
                speakers.append(
                    {
                        "mac": sp.mac,
                        "ip": sp.ip,
                        "port": sp.port,
                        "command_host": host,
                        "command_port": port,
                        "reg_interval": sp.reg_interval,
                        "age": round(sp.age(), 1),
                        "online": sp.online(),
                        "heartbeats": sp.heartbeats,
                        "fields": sp.fields,
                    }
                )
            return {
                "bind": self.bind,
                "port": self.port,
                "speakers": speakers,
                "broadcast": {
                    "active": self.broadcaster.is_active(),
                    "status": self.broadcaster.status(),
                    "monitor": self.audio_monitor.is_playing(),
                },
                "started_at": self.started_at,
            }

    # -- XML responses ----------------------------------------------------
    def config_xml(self, host):
        host = (host or ("%s:%d" % (self.bind, self.port))).strip()
        url = "http://%s/InformaCast/admin?cmd=spkr" % host
        return (
            "<InformaCastSpeakerConfiguration>\n"
            '  <Servers registration-interval="10" capture-keepalive-seconds="2">\n'
            '    <InformaCast url="%s"/>\n'
            "  </Servers>\n"
            "</InformaCastSpeakerConfiguration>\n" % url
        )

    def registration_xml(self, mac):
        return (
            "<InformaCastIPSpeakerResponse>\n"
            '  <Ready address="%s" password="%s"/>\n'
            "</InformaCastIPSpeakerResponse>\n"
            % (mac, self.password)
        )

    # -- speaker HTTP commands -------------------------------------------
    def _send_to_speaker(self, sp, path):
        host, port = sp.command_target(self.speaker_host, self.speaker_port)
        conn = None
        try:
            conn = http.client.HTTPConnection(host, port, timeout=8)
            conn.request("GET", path, headers={"Connection": "close"})
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", "replace").strip()
            return resp.status, body
        except Exception as exc:
            return None, str(exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    @staticmethod
    def _body_summary(body):
        text = " ".join(body.split())
        return text[:220] + ("..." if len(text) > 220 else "")

    def send_command(self, sp, path, label):
        status, body = self._send_to_speaker(sp, path)
        if status == 200 and "<Error" not in body:
            self.log("%s ok on %s -> %s" % (label, sp.mac, self._body_summary(body)), "OK")
            return True
        if status is None:
            self.log("%s failed on %s: %s" % (label, sp.mac, body), "ERROR")
        else:
            self.log(
                "%s error on %s (HTTP %s): %s"
                % (label, sp.mac, status, self._body_summary(body)),
                "ERROR",
            )
        return False

    def _is_emulator_speaker(self, sp):
        # QEMU slirp forwards guest connections to the host loopback, and the
        # speaker registers from 127.0.0.1 (or 10.0.2.x on some setups).
        return sp.ip in ("127.0.0.1", "::1") or sp.ip.startswith("10.0.2.")

    @staticmethod
    def _cleanup_temp(path):
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass

    def start_broadcast(
        self,
        macs,
        source,
        wav_path,
        tone_freq,
        stream,
        rtp_port,
        volume,
        priority,
        ttl,
        loop,
        tts_text="",
        tts_voice="",
        tts_rate=0,
        banner_enabled=False,
        banner_text="",
        banner_speed=5,
        banner_reps=1,
    ):
        targets = self.select_speakers(macs)
        if not targets:
            self.log("Start broadcast: no speakers registered", "WARN")
            return False

        temp_tts = None
        monitor_source = wav_path if source == "wav" else None
        monitor_temp = None
        freq = None
        if source == "wav":
            try:
                chunks = load_wav_ulaw(wav_path)
            except Exception as exc:
                self.log("Cannot load WAV %s: %s" % (wav_path, exc), "ERROR")
                return False
            source_desc = "WAV %s (%.1fs)" % (
                os.path.basename(wav_path),
                len(chunks) * SAMPLES_PER_PACKET / float(SAMPLE_RATE),
            )
            monitor_source = wav_path

            def factory():
                return iter(list(chunks))

        elif source == "tts":
            tts_text = (tts_text or "").strip()
            if not tts_text:
                self.log("Start broadcast: TTS text is empty", "ERROR")
                return False
            self.log(
                "Synthesizing speech with %s..." % (tts_voice or "default voice"),
                "INFO",
            )
            try:
                temp_tts = synthesize_tts(tts_text, tts_voice, tts_rate)
                chunks = load_wav_ulaw(temp_tts)
            except Exception as exc:
                self.log("Text to speech failed: %s" % exc, "ERROR")
                self._cleanup_temp(temp_tts)
                return False
            short = tts_text if len(tts_text) <= 36 else tts_text[:35] + "..."
            source_desc = 'TTS "%s" (%.1fs)' % (
                short,
                len(chunks) * SAMPLES_PER_PACKET / float(SAMPLE_RATE),
            )
            monitor_source = temp_tts
            monitor_temp = temp_tts

            def factory():
                return iter(list(chunks))

        else:
            freq = float(tone_freq)
            source_desc = "tone %d Hz" % int(round(freq))

            def factory():
                idx = 0
                while True:
                    yield tone_chunk(freq, idx)
                    idx += SAMPLES_PER_PACKET

        # Stop any previous broadcast first. The speaker ignores a second
        # identical stop request, so send at most one stop per broadcast.
        self.audio_monitor.stop()
        prev_gen = self.broadcaster.generation
        was_active, old_targets = self.broadcaster.stop(send_stop=True)
        if was_active:
            claim = False
            with self._stop_lock:
                if self._last_stop_gen != prev_gen:
                    self._last_stop_gen = prev_gen
                    claim = True
            if claim:
                for sp in old_targets:
                    path = self._stop_path(
                        self.broadcaster.stream, self.broadcaster.rtp_port
                    )
                    self.send_command(sp, path, "Stop broadcast (previous)")

        self.log(
            "Starting broadcast: %s -> %s on %s:%d vol=%s prio=%s ttl=%s"
            % (
                source_desc,
                ", ".join(sp.mac for sp in targets),
                stream,
                rtp_port,
                volume,
                priority,
                ttl,
            ),
            "INFO",
        )
        ok_targets = []
        for sp in targets:
            path = self._start_path(
                stream, rtp_port, volume, priority
            )
            if self.send_command(sp, path, "Start broadcast"):
                ok_targets.append(sp)
        if not ok_targets:
            self.log("No speaker accepted the broadcast start command", "ERROR")
            self._cleanup_temp(temp_tts)
            return False

        # Optional text + audio: show the message on the LCD while audio runs.
        if banner_enabled:
            btext = (banner_text or "").strip()
            if not btext and source == "tts":
                btext = (tts_text or "").strip()
            if btext:
                self.log("Text + audio banner: %r" % btext, "INFO")
                self._send_short_text_to(
                    ok_targets, btext, banner_speed, banner_reps, priority
                )
            else:
                self.log("Text + audio banner skipped: banner text is empty", "WARN")

        self.broadcaster.start(
            ok_targets,
            source_desc,
            factory,
            stream,
            rtp_port,
            ttl,
            loop,
        )

        # Emulated speakers have no working DSP/multicast path: play the same
        # audio on this PC so the broadcast is audible.
        emu_targets = [sp for sp in ok_targets if self._is_emulator_speaker(sp)]
        if emu_targets:
            monitor_path = monitor_source
            if source == "tone":
                fd, monitor_path = tempfile.mkstemp(
                    prefix="openatlas_tone_", suffix=".wav", dir=tempfile.gettempdir()
                )
                os.close(fd)
                try:
                    write_tone_wav(monitor_path, freq)
                    monitor_temp = monitor_path
                except Exception as exc:
                    self.log("Cannot make monitor tone: %s" % exc, "WARN")
                    self._cleanup_temp(monitor_path)
                    monitor_path = None
                    monitor_temp = None
            if monitor_path:
                ok_mon = self.audio_monitor.play(
                    monitor_path, loop=bool(loop), temp_file=monitor_temp
                )
                if not ok_mon:
                    self._cleanup_temp(monitor_temp)
            temp_tts = None  # owned by the monitor, or already cleaned up
        self._cleanup_temp(temp_tts)
        return True

    def _start_path(self, stream, rtp_port, volume, priority):
        return (
            "/broadcast?start&stream=%s&port=%d&vol=%d&prio=%d"
            "&audioFormat=ULAW_8KHZ&inTransition=false&password=%s"
            % (
                urllib.parse.quote(str(stream), safe=""),
                int(rtp_port),
                int(volume),
                int(priority),
                urllib.parse.quote(self.password, safe=""),
            )
        )

    def _stop_path(self, stream, rtp_port):
        return "/broadcast?stop&stream=%s&port=%d&password=%s" % (
            urllib.parse.quote(str(stream), safe=""),
            int(rtp_port),
            urllib.parse.quote(self.password, safe=""),
        )

    def stop_broadcast(self, macs=None):
        self.audio_monitor.stop()
        gen = self.broadcaster.generation
        was_active, old_targets = self.broadcaster.stop(send_stop=True)
        stream = self.broadcaster.stream
        rtp_port = self.broadcaster.rtp_port
        if not was_active:
            # A finished broadcast was already stopped automatically. Do not
            # send another stop: the speaker ignores duplicate stops.
            self.log("Stop broadcast: no active broadcast", "INFO")
            return True
        targets = list(old_targets)
        if not targets:
            return True
        claim = False
        with self._stop_lock:
            if self._last_stop_gen != gen:
                self._last_stop_gen = gen
                claim = True
        if not claim:
            self.log("Stop broadcast already sent for this broadcast", "INFO")
            return True
        path = self._stop_path(stream, rtp_port)
        any_ok = False
        for sp in targets:
            if self.send_command(sp, path, "Stop broadcast"):
                any_ok = True
        return any_ok

    def _audio_finished(self, gen):
        with self.broadcaster.lock:
            if self.broadcaster.generation != gen:
                return
            targets = list(self.broadcaster.targets)
            stream = self.broadcaster.stream
            rtp_port = self.broadcaster.rtp_port

        def worker():
            self.audio_monitor.stop()
            claim = False
            with self._stop_lock:
                if self._last_stop_gen != gen:
                    self._last_stop_gen = gen
                    claim = True
            if not claim:
                return
            path = self._stop_path(stream, rtp_port)
            for sp in targets:
                self.send_command(sp, path, "Auto stop broadcast")

        threading.Thread(target=worker, daemon=True).start()

    def _short_text_path(self, text, scroll_speed, repetitions, priority):
        return (
            "/broadcast?test&shortText=%s&scrollSpeed=%d&repetitions=%d"
            "&prio=%d&password=%s"
            % (
                urllib.parse.quote(text, safe=""),
                int(scroll_speed),
                int(repetitions),
                int(priority),
                urllib.parse.quote(self.password, safe=""),
            )
        )

    def _send_short_text_to(self, targets, text, scroll_speed, repetitions, priority):
        path = self._short_text_path(text, scroll_speed, repetitions, priority)
        self.log(
            "Sending text banner %r to %s"
            % (text, ", ".join(sp.mac for sp in targets)),
            "INFO",
        )
        any_ok = False
        for sp in targets:
            if self.send_command(sp, path, "Text banner"):
                any_ok = True
        return any_ok

    def send_short_text(self, macs, text, scroll_speed, repetitions, priority):
        text = (text or "").strip()
        if not text:
            self.log("Send banner: empty text", "WARN")
            return False
        targets = self.select_speakers(macs)
        if not targets:
            self.log("Send banner: no speakers registered", "WARN")
            return False
        return self._send_short_text_to(targets, text, scroll_speed, repetitions, priority)

    # -- HTTP server lifecycle -------------------------------------------
    def start_http(self):
        state = self

        class Handler(http.server.BaseHTTPRequestHandler):
            server_version = "OpenAtlas-InformaCast/1.0"

            def log_message(self, fmt, *args):
                pass

            def _send(self, code, body, content_type="text/xml; charset=utf-8"):
                data = body.encode("utf-8") if isinstance(body, str) else body
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_HEAD(self):
                self.do_GET(head_only=True)

            def do_GET(self, head_only=False):
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                host = self.headers.get("Host") or ("%s:%d" % (state.bind, state.port))
                peer = self.client_address[0]

                if path.startswith("/InformaCast/resources/") and path.endswith(".cfg"):
                    m = re.search(r"([0-9A-Fa-f]{12})", os.path.basename(path))
                    mac = m.group(1).upper() if m else "unknown"
                    state.log("Config request for %s (%s) from %s" % (mac, path, peer), "INFO")
                    body = state.config_xml(host)
                    if head_only:
                        data = body.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/xml; charset=utf-8")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                    else:
                        self._send(200, body)
                    return

                if path.rstrip("/") == "/InformaCast/admin":
                    cmd = (query.get("cmd") or [""])[0].lower()
                    if cmd == "spkr":
                        mac = (query.get("address") or ["UNKNOWN"])[0].upper()
                        try:
                            port = int((query.get("port") or ["8080"])[0])
                        except ValueError:
                            port = 8080
                        try:
                            interval = int((query.get("regInterval") or ["60"])[0])
                        except ValueError:
                            interval = 60
                        fields = {
                            k: v[0] for k, v in query.items() if k not in ("cmd",)
                        }
                        state.register_speaker(mac, peer, port, interval, fields)
                        body = state.registration_xml(mac)
                        if head_only:
                            data = body.encode("utf-8")
                            self.send_response(200)
                            self.send_header("Content-Type", "text/xml; charset=utf-8")
                            self.send_header("Content-Length", str(len(data)))
                            self.end_headers()
                        else:
                            self._send(200, body)
                        return
                    state.log("InformaCast admin request from %s: %s" % (peer, self.path), "INFO")
                    self._send(
                        200,
                        "<InformaCastIPSpeakerResponse><Ready/></InformaCastIPSpeakerResponse>\n",
                    )
                    return

                if path in ("/", "/status", "/openatlas/status"):
                    snap = state.snapshot()
                    body = json.dumps(snap, indent=2)
                    if head_only:
                        data = body.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                    else:
                        self._send(200, body, "application/json")
                    return

                if path == "/favicon.ico":
                    self._send(204, b"", "image/x-icon")
                    return

                state.log("Unknown HTTP request from %s: %s" % (peer, self.path), "WARN")
                self._send(
                    404,
                    "<InformaCastIPSpeakerResponse><Error url=\"%s\" description=\"Not found\"/></InformaCastIPSpeakerResponse>\n"
                    % path,
                )

        class Server(http.server.ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.httpd = Server((self.bind, self.port), Handler)
        self.http_thread = threading.Thread(
            target=self.httpd.serve_forever, name="informacast-http", daemon=True
        )
        self.http_thread.start()
        self.log(
            "InformaCast HTTP server listening on http://%s:%d/"
            % (self.bind, self.port),
            "OK",
        )

    def stop_http(self):
        self.audio_monitor.stop()
        self.broadcaster.stop(send_stop=False)
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None


# ---------------------------------------------------------------------------
# Custom tkinter GUI
# ---------------------------------------------------------------------------

BG = "#0b1220"
PANEL = "#111c33"
PANEL_ALT = "#0f172a"
BORDER = "#24324d"
FG = "#e6edf7"
MUTED = "#8fa3bf"
ACCENT = "#38bdf8"
ACCENT_DARK = "#0ea5e9"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"


class InformaCastGUI:
    def __init__(self, root, state):
        self.root = root
        self.state = state
        self._log_seq = 0
        self._last_tree_sig = None
        self._refresh_job = None
        self._closing = False
        self._status_hold_until = 0.0

        root.title("OpenAtlas InformaCast Server")
        root.geometry("1140x930+30+10")
        root.minsize(980, 780)
        self._voice_map = {}
        self._voices_loaded = False
        root.configure(bg=BG)
        self._build_style()
        self._build_ui()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(200, self._refresh)

    def _build_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background=BG, foreground=FG, font=("Segoe UI", 10))
        style.configure("Root.TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL, relief="flat")
        style.configure("CardInner.TFrame", background=PANEL)
        style.configure(
            "Title.TLabel", background=PANEL, foreground=FG, font=("Segoe UI Semibold", 19)
        )
        style.configure("Sub.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("CardTitle.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI Semibold", 11))
        style.configure("Field.TLabel", background=PANEL, foreground=FG, font=("Segoe UI", 9))
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Status.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure(
            "TCheckbutton", background=PANEL, foreground=FG, activebackground=PANEL,
            activeforeground=FG, selectcolor=PANEL_ALT, focuscolor=PANEL
        )
        style.map("TCheckbutton", background=[("active", PANEL)])
        style.configure(
            "TRadiobutton", background=PANEL, foreground=FG, activebackground=PANEL,
            activeforeground=FG, selectcolor=PANEL_ALT, focuscolor=PANEL
        )
        style.map("TRadiobutton", background=[("active", PANEL)])
        style.configure(
            "TEntry", fieldbackground=PANEL_ALT, foreground=FG, insertcolor=FG,
            bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=5
        )
        style.configure(
            "TSpinbox", fieldbackground=PANEL_ALT, foreground=FG, insertcolor=FG,
            bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=4,
            arrowcolor=FG
        )
        style.configure(
            "TCombobox", fieldbackground=PANEL_ALT, background=PANEL_ALT, foreground=FG,
            bordercolor=BORDER, arrowcolor=FG, padding=4
        )
        style.configure(
            "TScale", background=PANEL, troughcolor=PANEL_ALT, bordercolor=BORDER,
            lightcolor=ACCENT, darkcolor=ACCENT
        )
        style.configure(
            "Treeview", background=PANEL_ALT, fieldbackground=PANEL_ALT, foreground=FG,
            rowheight=27, bordercolor=BORDER, borderwidth=0, font=("Consolas", 9)
        )
        style.configure(
            "Treeview.Heading", background=PANEL, foreground=MUTED,
            font=("Segoe UI Semibold", 9), relief="flat", padding=(6, 6)
        )
        style.map(
            "Treeview",
            background=[("selected", "#1e3a8a")],
            foreground=[("selected", "#ffffff")],
        )
        style.map("Treeview.Heading", background=[("active", PANEL)])
        style.configure(
            "Accent.TButton", background=ACCENT, foreground="#06111f",
            font=("Segoe UI Semibold", 10), borderwidth=0, padding=(14, 8)
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#7dd3fc"), ("disabled", "#1e3a5f")],
            foreground=[("disabled", MUTED)],
        )
        style.configure(
            "Danger.TButton", background="#3b1622", foreground="#fecaca",
            font=("Segoe UI Semibold", 10), borderwidth=0, padding=(14, 8)
        )
        style.map(
            "Danger.TButton",
            background=[("active", "#5b1f2f"), ("disabled", PANEL_ALT)],
            foreground=[("disabled", MUTED)],
        )
        style.configure(
            "Ghost.TButton", background=PANEL_ALT, foreground=FG,
            font=("Segoe UI", 9), borderwidth=0, padding=(10, 6)
        )
        style.map("Ghost.TButton", background=[("active", "#1b2a47")])
        style.configure("Vertical.TScrollbar", background=PANEL_ALT, troughcolor=PANEL,
                        bordercolor=PANEL, arrowcolor=FG)

    def _card(self, parent, **kw):
        frame = ttk.Frame(parent, style="Card.TFrame", padding=12, **kw)
        return frame

    def _build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Header ---------------------------------------------------------
        header = ttk.Frame(self.root, style="Card.TFrame", padding=(18, 10))
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        header.columnconfigure(1, weight=1)
        logo = tk.Canvas(header, width=42, height=42, bg=PANEL, highlightthickness=0)
        logo.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 12))
        logo.create_oval(3, 3, 39, 39, outline=ACCENT, width=2)
        logo.create_arc(10, 10, 32, 32, start=210, extent=120, style="arc", outline=ACCENT, width=3)
        logo.create_line(21, 21, 21, 11, fill=ACCENT, width=2)
        logo.create_line(21, 21, 29, 25, fill=ACCENT, width=2)
        logo.create_oval(18, 18, 24, 24, fill=ACCENT, outline="")
        title_box = ttk.Frame(header, style="Card.TFrame")
        title_box.grid(row=0, column=1, sticky="w")
        ttk.Label(title_box, text="OpenAtlas  ·  InformaCast Server", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            title_box,
            text="AtlasIED IPX speaker registration, text banners, and multicast RTP audio",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(2, 0))
        self.lbl_server = tk.Label(
            header,
            text="●  SERVER ONLINE",
            bg="#0f2a22",
            fg=GREEN,
            font=("Segoe UI Semibold", 9),
            padx=12,
            pady=6,
        )
        self.lbl_server.grid(row=0, column=2, sticky="e")
        self.lbl_endpoint = ttk.Label(
            header,
            text="http://%s:%d/" % (self.state.bind, self.state.port),
            style="Muted.TLabel",
        )
        self.lbl_endpoint.grid(row=1, column=2, sticky="e", pady=(4, 0))

        # Main area ------------------------------------------------------
        main = ttk.Frame(self.root, style="Root.TFrame")
        main.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 6))
        main.columnconfigure(0, weight=5, minsize=380)
        main.columnconfigure(1, weight=6, minsize=460)
        main.rowconfigure(0, weight=1)

        # Left: speakers ------------------------------------------------
        left = ttk.Frame(main, style="Root.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        speakers_card = self._card(left)
        speakers_card.grid(row=0, column=0, sticky="nsew")
        speakers_card.columnconfigure(0, weight=1)
        speakers_card.rowconfigure(1, weight=1)
        head = ttk.Frame(speakers_card, style="Card.TFrame")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        head.columnconfigure(1, weight=1)
        ttk.Label(head, text="SPEAKER REGISTRY", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
        self.lbl_speaker_count = ttk.Label(head, text="0 registered", style="Muted.TLabel")
        self.lbl_speaker_count.grid(row=0, column=1, sticky="e")
        tree_box = ttk.Frame(speakers_card, style="Card.TFrame")
        tree_box.grid(row=1, column=0, sticky="nsew")
        tree_box.columnconfigure(0, weight=1)
        tree_box.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_box,
            columns=("mac", "ip", "seen", "state"),
            show="headings",
            selectmode="extended",
            height=11,
        )
        self.tree.heading("mac", text="DEVICE (MAC)")
        self.tree.heading("ip", text="ADDRESS")
        self.tree.heading("seen", text="LAST SEEN")
        self.tree.heading("state", text="STATE")
        self.tree.column("mac", width=150, anchor="w")
        self.tree.column("ip", width=125, anchor="w")
        self.tree.column("seen", width=80, anchor="e")
        self.tree.column("state", width=105, anchor="center")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.tag_configure("online", foreground=FG)
        self.tree.tag_configure("offline", foreground=MUTED)
        self.tree.tag_configure("live", foreground=GREEN)
        hint = ttk.Label(
            speakers_card,
            text="Tip: select speakers for a targeted broadcast. Leave empty to target all registered speakers.",
            style="Muted.TLabel",
            wraplength=360,
            justify="left",
        )
        hint.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.lbl_selection = ttk.Label(
            speakers_card, text="Target: all speakers", style="Status.TLabel"
        )
        self.lbl_selection.grid(row=3, column=0, sticky="w", pady=(4, 0))

        # Right: controls ----------------------------------------------
        right = ttk.Frame(main, style="Root.TFrame")
        right.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=0)
        right.rowconfigure(1, weight=1)

        broadcast_card = self._card(right)
        broadcast_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        broadcast_card.columnconfigure(1, weight=1)
        broadcast_card.columnconfigure(3, weight=1)
        ttk.Label(broadcast_card, text="LIVE BROADCAST", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8)
        )
        self.var_source = tk.StringVar(value="tone")
        src_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        src_row.grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 4))
        ttk.Radiobutton(
            src_row, text="Test tone", variable=self.var_source, value="tone",
            command=self._update_source_state
        ).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(
            src_row, text="WAV file", variable=self.var_source, value="wav",
            command=self._update_source_state
        ).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(
            src_row, text="Text to speech", variable=self.var_source, value="tts",
            command=self._update_source_state
        ).pack(side="left")

        tts_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        tts_row.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(2, 0))
        tts_row.columnconfigure(1, weight=1)
        ttk.Label(tts_row, text="Speak text", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        self.var_tts_text = tk.StringVar(value="Attention please. This is a test announcement.")
        self.entry_tts = ttk.Entry(tts_row, textvariable=self.var_tts_text)
        self.entry_tts.grid(row=0, column=1, columnspan=3, sticky="ew", padx=(6, 0), pady=4)
        ttk.Label(tts_row, text="Voice", style="Muted.TLabel").grid(row=1, column=0, sticky="w")
        self.var_voice = tk.StringVar(value="System default")
        self.cmb_voice = ttk.Combobox(
            tts_row, textvariable=self.var_voice, state="readonly", width=28,
            values=["System default"]
        )
        self.cmb_voice.grid(row=1, column=1, sticky="ew", padx=(6, 8), pady=(0, 4))
        ttk.Label(tts_row, text="Rate", style="Muted.TLabel").grid(row=1, column=2, sticky="e")
        self.var_tts_rate = tk.StringVar(value="0")
        self.spin_tts_rate = ttk.Spinbox(
            tts_row, from_=-10, to=10, width=4, textvariable=self.var_tts_rate
        )
        self.spin_tts_rate.grid(row=1, column=3, sticky="e", padx=(4, 0), pady=(0, 4))

        tone_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        tone_row.grid(row=3, column=0, columnspan=4, sticky="w", pady=2)
        ttk.Label(tone_row, text="Tone frequency (Hz)", style="Field.TLabel").pack(side="left")
        self.var_freq = tk.StringVar(value="440")
        self.spin_freq = ttk.Spinbox(
            tone_row, from_=100, to=4000, increment=10, width=5, textvariable=self.var_freq
        )
        self.spin_freq.pack(side="left", padx=(6, 0))
        ttk.Label(tone_row, text="100 - 8000 Hz, continuous until Stop", style="Muted.TLabel").pack(
            side="left", padx=(10, 0)
        )

        wav_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        wav_row.grid(row=4, column=0, columnspan=4, sticky="ew", pady=2)
        wav_row.columnconfigure(2, weight=1)
        ttk.Label(wav_row, text="WAV file", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        self.var_wav = tk.StringVar(value="")
        self.entry_wav = ttk.Entry(wav_row, textvariable=self.var_wav)
        self.entry_wav.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(6, 6), pady=2)
        self.btn_browse = ttk.Button(
            wav_row, text="Browse…", style="Ghost.TButton", command=self._browse_wav
        )
        self.btn_browse.grid(row=0, column=3, sticky="e", pady=2)

        loop_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        loop_row.grid(row=5, column=0, columnspan=4, sticky="w", pady=(2, 4))
        self.var_loop = tk.BooleanVar(value=False)
        ttk.Checkbutton(loop_row, text="Loop WAV / TTS", variable=self.var_loop).pack(side="left")
        ttk.Label(loop_row, text="   (tone runs until Stop)", style="Muted.TLabel").pack(side="left")

        grid_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        grid_row.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(2, 2))
        grid_row.columnconfigure(1, weight=3)
        grid_row.columnconfigure(3, weight=2)
        ttk.Label(grid_row, text="Multicast group", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        self.var_stream = tk.StringVar(value=DEFAULT_STREAM)
        ttk.Entry(grid_row, textvariable=self.var_stream, width=11).grid(row=0, column=1, sticky="ew", padx=(4, 8))
        ttk.Label(grid_row, text="RTP port", style="Field.TLabel").grid(row=0, column=2, sticky="w")
        self.var_rtp_port = tk.StringVar(value=str(DEFAULT_RTP_PORT))
        ttk.Entry(grid_row, textvariable=self.var_rtp_port, width=6).grid(row=0, column=3, sticky="ew", padx=(4, 8))
        ttk.Label(grid_row, text="TTL", style="Field.TLabel").grid(row=0, column=4, sticky="w")
        self.var_ttl = tk.StringVar(value="16")
        ttk.Spinbox(grid_row, from_=1, to=127, width=4, textvariable=self.var_ttl).grid(row=0, column=5, sticky="e", padx=(4, 0))

        vol_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        vol_row.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(4, 2))
        vol_row.columnconfigure(1, weight=1)
        ttk.Label(vol_row, text="Volume", style="Field.TLabel").grid(row=0, column=0, sticky="w")
        self.var_volume = tk.IntVar(value=DEFAULT_VOLUME)
        ttk.Scale(
            vol_row, from_=1, to=10, orient="horizontal", variable=self.var_volume
        ).grid(row=0, column=1, sticky="ew", padx=8)
        self.lbl_volume = ttk.Label(vol_row, text="10", style="Muted.TLabel", width=2)
        self.lbl_volume.grid(row=0, column=2, sticky="w")
        self.var_volume.trace_add("write", lambda *_: self.lbl_volume.configure(text=str(self.var_volume.get())))
        ttk.Label(vol_row, text="  Priority", style="Field.TLabel").grid(row=0, column=3, sticky="e")
        self.var_priority = tk.StringVar(value=str(DEFAULT_PRIORITY))
        ttk.Spinbox(vol_row, from_=1, to=10, width=3, textvariable=self.var_priority).grid(
            row=0, column=4, sticky="e", padx=(4, 0)
        )

        tb_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        tb_row.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(4, 2))
        tb_row.columnconfigure(2, weight=1)
        self.var_banner_during = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            tb_row, text="Show text banner with audio", variable=self.var_banner_during
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        self.var_banner_during_text = tk.StringVar(value="")
        ttk.Entry(tb_row, textvariable=self.var_banner_during_text).grid(
            row=0, column=2, columnspan=2, sticky="ew", padx=(8, 0), pady=2
        )
        ttk.Label(
            broadcast_card,
            text="Text + audio: tick the box and type banner text (empty = use TTS text).",
            style="Muted.TLabel",
        ).grid(row=9, column=0, columnspan=4, sticky="w")

        btn_row = ttk.Frame(broadcast_card, style="Card.TFrame")
        btn_row.grid(row=10, column=0, columnspan=4, sticky="ew", pady=(10, 2))
        self.btn_start = ttk.Button(
            btn_row, text="▶  Start Broadcast", style="Accent.TButton", command=self._on_start
        )
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(
            btn_row, text="■  Stop Broadcast", style="Danger.TButton", command=self._on_stop
        )
        self.btn_stop.pack(side="left", padx=(8, 0))
        self.lbl_broadcast = ttk.Label(
            broadcast_card, text="Broadcast: Idle", style="Status.TLabel"
        )
        self.lbl_broadcast.grid(row=11, column=0, columnspan=4, sticky="w", pady=(6, 0))

        banner_card = self._card(right)
        banner_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        banner_card.columnconfigure(1, weight=1)
        ttk.Label(banner_card, text="TEXT BANNER  (SHORT TEXT TEST)", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=5, sticky="w", pady=(0, 8)
        )
        ttk.Label(banner_card, text="Message", style="Field.TLabel").grid(row=1, column=0, sticky="w")
        self.var_text = tk.StringVar(value="HELLO FROM OPENATLAS")
        self.entry_text = ttk.Entry(banner_card, textvariable=self.var_text)
        self.entry_text.grid(row=1, column=1, columnspan=3, sticky="ew", padx=(6, 6), pady=4)
        self.entry_text.bind("<Return>", lambda *_: self._on_banner())
        opts = ttk.Frame(banner_card, style="Card.TFrame")
        opts.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(2, 0))
        ttk.Label(opts, text="Scroll speed", style="Muted.TLabel").pack(side="left")
        self.var_speed = tk.StringVar(value="5")
        ttk.Spinbox(opts, from_=0, to=10, width=4, textvariable=self.var_speed).pack(side="left", padx=(4, 12))
        ttk.Label(opts, text="Repetitions", style="Muted.TLabel").pack(side="left")
        self.var_reps = tk.StringVar(value="1")
        ttk.Spinbox(opts, from_=1, to=99, width=4, textvariable=self.var_reps).pack(side="left", padx=(4, 12))
        ttk.Label(opts, text="Priority", style="Muted.TLabel").pack(side="left")
        self.var_text_prio = tk.StringVar(value="1")
        ttk.Spinbox(opts, from_=1, to=10, width=4, textvariable=self.var_text_prio).pack(side="left", padx=(4, 0))
        self.btn_banner = ttk.Button(
            banner_card, text="Send Test Banner", style="Accent.TButton", command=self._on_banner
        )
        self.btn_banner.grid(row=1, column=4, sticky="e", pady=4)

        # Log card -------------------------------------------------------
        log_card = self._card(self.root)
        log_card.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 10))
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(1, weight=1)
        log_head = ttk.Frame(log_card, style="Card.TFrame")
        log_head.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        log_head.columnconfigure(1, weight=1)
        ttk.Label(log_head, text="ACTIVITY LOG", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(log_head, text="Clear", style="Ghost.TButton", command=self._clear_log).grid(row=0, column=2, sticky="e")
        log_box = ttk.Frame(log_card, style="Card.TFrame")
        log_box.grid(row=1, column=0, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.txt_log = tk.Text(
            log_box, height=5, bg=PANEL_ALT, fg=FG, insertbackground=FG,
            relief="flat", borderwidth=0, font=("Consolas", 9), wrap="word",
            padx=8, pady=6, state="disabled"
        )
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        log_sb = ttk.Scrollbar(log_box, orient="vertical", command=self.txt_log.yview)
        log_sb.grid(row=0, column=1, sticky="ns")
        self.txt_log.configure(yscrollcommand=log_sb.set)
        self.txt_log.tag_configure("ERROR", foreground=RED)
        self.txt_log.tag_configure("WARN", foreground=AMBER)
        self.txt_log.tag_configure("OK", foreground=GREEN)

        # Status bar -----------------------------------------------------
        self.status_bar = ttk.Frame(self.root, style="Card.TFrame", padding=(16, 7))
        self.status_bar.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.status_bar.columnconfigure(0, weight=1)
        self.lbl_status = ttk.Label(
            self.status_bar, text="Ready. Waiting for IPX speakers to register…", style="Status.TLabel"
        )
        self.lbl_status.grid(row=0, column=0, sticky="w")
        self.lbl_pw = ttk.Label(
            self.status_bar, text="Password: %s" % self.state.password, style="Status.TLabel"
        )
        self.lbl_pw.grid(row=0, column=1, sticky="e")

        self._update_source_state()
        self._load_voices_async()

    # -- UI events -------------------------------------------------------
    def _load_voices_async(self):
        def worker():
            voices = list_tts_voices()
            if self._closing:
                return
            try:
                self.root.after(0, lambda: self._set_voices(voices))
            except Exception:
                pass
        threading.Thread(target=worker, name="tts-voices", daemon=True).start()

    def _set_voices(self, voices):
        if self._closing:
            return
        self._voices_loaded = True
        self._voice_map = {"System default": ""}
        values = ["System default"]
        for v in voices or []:
            label = "%s (%s)" % (v["name"], v["culture"]) if v.get("culture") else v["name"]
            self._voice_map[label] = v["name"]
            values.append(label)
        self.cmb_voice.configure(values=values)
        if self.var_voice.get() not in self._voice_map:
            self.var_voice.set("System default")
        self.state.log(
            "Text to speech voices: %s" % (", ".join(values[1:]) or "none found, using system default"),
            "INFO",
        )

    def _selected_voice(self):
        return self._voice_map.get(self.var_voice.get(), "")

    def _update_source_state(self):
        source = self.var_source.get()
        tone = source == "tone"
        wav = source == "wav"
        tts = source == "tts"
        self.entry_wav.configure(state="normal" if wav else "disabled")
        self.btn_browse.configure(state="normal" if wav else "disabled")
        self.spin_freq.configure(state="normal" if tone else "disabled")
        self.entry_tts.configure(state="normal" if tts else "disabled")
        self.cmb_voice.configure(state="readonly" if tts else "disabled")
        self.spin_tts_rate.configure(state="normal" if tts else "disabled")

    def _browse_wav(self):
        path = filedialog.askopenfilename(
            title="Choose a WAV file",
            filetypes=[("WAV audio", "*.wav"), ("All files", "*.*")],
        )
        if path:
            self.var_wav.set(path)
            self.var_source.set("wav")
            self._update_source_state()

    def _selected_macs(self):
        return [m for m in self.tree.selection() if m in self.state.speakers]

    def _on_tree_select(self, _event=None):
        self._update_selection_label()

    def _update_selection_label(self):
        sel = self._selected_macs()
        if sel:
            self.lbl_selection.configure(text="Target: %d selected speaker(s)" % len(sel))
        else:
            self.lbl_selection.configure(text="Target: all speakers")

    def _clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _set_status(self, text, color=MUTED, hold=0.0):
        self.lbl_status.configure(text=text, foreground=color)
        if hold:
            self._status_hold_until = time.monotonic() + hold

    def _parse_int(self, var, name, lo, hi):
        try:
            value = int(str(var.get()).strip())
        except ValueError:
            raise ValueError("%s must be a number" % name)
        if value < lo or value > hi:
            raise ValueError("%s must be between %d and %d" % (name, lo, hi))
        return value

    def _on_start(self):
        try:
            freq = float(self.var_freq.get().strip() or "440")
            if not (50 <= freq <= 8000):
                raise ValueError("Tone frequency must be between 50 and 8000 Hz")
            stream = self.var_stream.get().strip()
            parts = stream.split(".")
            if len(parts) != 4 or any(not p.isdigit() or int(p) > 255 for p in parts):
                raise ValueError("Multicast group must be an IPv4 address")
            if not (224 <= int(parts[0]) <= 239):
                raise ValueError("Multicast group must be in 224.0.0.0 - 239.255.255.255")
            rtp_port = self._parse_int(self.var_rtp_port, "RTP port", 1, 65535)
            ttl = self._parse_int(self.var_ttl, "TTL", 1, 127)
            volume = int(self.var_volume.get())
            priority = self._parse_int(self.var_priority, "Priority", 1, 10)
            source = self.var_source.get()
            wav_path = self.var_wav.get().strip()
            tts_text = self.var_tts_text.get().strip()
            tts_rate = self._parse_int(self.var_tts_rate, "Speech rate", -10, 10)
            if source == "wav" and not wav_path:
                raise ValueError("Choose a WAV file first")
            if source == "tts" and not tts_text:
                raise ValueError("Enter text to speak first")
            banner_enabled = bool(self.var_banner_during.get())
            banner_text = self.var_banner_during_text.get().strip()
            banner_speed = self._parse_int(self.var_speed, "Scroll speed", 0, 10)
            banner_reps = self._parse_int(self.var_reps, "Repetitions", 1, 99)
        except ValueError as exc:
            self.state.log("Start broadcast: %s" % exc, "ERROR")
            self._set_status(str(exc), RED, hold=4.0)
            return
        macs = self._selected_macs()
        self._set_status(
            "Synthesizing speech..." if source == "tts" else "Starting broadcast...",
            ACCENT,
        )
        self.root.update_idletasks()
        ok = self.state.start_broadcast(
            macs,
            source,
            wav_path,
            freq,
            stream,
            rtp_port,
            volume,
            priority,
            ttl,
            bool(self.var_loop.get()),
            tts_text=tts_text,
            tts_voice=self._selected_voice(),
            tts_rate=tts_rate,
            banner_enabled=banner_enabled,
            banner_text=banner_text,
            banner_speed=banner_speed,
            banner_reps=banner_reps,
        )
        if ok:
            extra = " (text + audio)" if banner_enabled else ""
            self._set_status("Broadcast started" + extra, GREEN, hold=3.0)
        else:
            self._set_status("Broadcast failed - check the activity log", RED, hold=4.0)

    def _on_stop(self):
        ok = self.state.stop_broadcast(self._selected_macs() or None)
        if ok:
            self._set_status("Broadcast stopped", ACCENT, hold=3.0)
        else:
            self._set_status("Stop command failed - check the activity log", RED, hold=4.0)

    def _on_banner(self):
        try:
            speed = self._parse_int(self.var_speed, "Scroll speed", 0, 10)
            reps = self._parse_int(self.var_reps, "Repetitions", 1, 99)
            priority = self._parse_int(self.var_text_prio, "Priority", 1, 10)
        except ValueError as exc:
            self.state.log("Send banner: %s" % exc, "ERROR")
            self._set_status(str(exc), RED, hold=4.0)
            return
        text = self.var_text.get().strip()
        if not text:
            self.state.log("Send banner: empty text", "ERROR")
            self._set_status("Enter a banner message", RED, hold=4.0)
            return
        ok = self.state.send_short_text(
            self._selected_macs(), text, speed, reps, priority
        )
        if ok:
            self._set_status("Test banner sent", GREEN, hold=3.0)
        else:
            self._set_status("Test banner failed - check the activity log", RED, hold=4.0)

    # -- periodic refresh ------------------------------------------------
    def _refresh(self):
        if self._closing:
            return
        # Log lines
        new_logs = self.state.next_logs(self._log_seq)
        if new_logs:
            self.txt_log.configure(state="normal")
            for seq, line in new_logs:
                self._log_seq = max(self._log_seq, seq)
                level = "INFO"
                for tag in ("ERROR", "WARN", "OK"):
                    if "[%s]" % tag in line:
                        level = tag
                        break
                self.txt_log.insert("end", line + "\n", (level,) if level != "INFO" else ())
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        snap = self.state.snapshot()
        speakers = snap["speakers"]
        active = snap["broadcast"]["active"]
        with self.state.lock:
            live_macs = set(sp.mac for sp in self.state.broadcaster.targets) if active else set()

        # Speaker tree
        self.tree.configure(selectmode="extended")
        selected = set(self.tree.selection())
        rows = []
        for sp in sorted(speakers, key=lambda s: s["mac"]):
            if sp["mac"] in live_macs:
                state_text, tag = "BROADCAST", "live"
            elif sp["online"]:
                state_text, tag = "ONLINE", "online"
            else:
                state_text, tag = "STALE", "offline"
            seen = "now" if sp["age"] < 1 else "%ds ago" % int(sp["age"])
            rows.append((sp["mac"], (sp["mac"], sp["ip"], seen, state_text), tag))
        sig = tuple((r[0], r[1][1], r[1][2], r[1][3]) for r in rows) + tuple(sorted(selected))
        if sig != self._last_tree_sig:
            self._last_tree_sig = sig
            existing = set(self.tree.get_children())
            wanted = set(r[0] for r in rows)
            for item in existing - wanted:
                self.tree.delete(item)
            for mac, values, tag in rows:
                if mac in existing:
                    self.tree.item(mac, values=values, tags=(tag,))
                else:
                    self.tree.insert("", "end", iid=mac, values=values, tags=(tag,))
            for mac in selected:
                if mac in wanted:
                    self.tree.selection_add(mac)
        self.lbl_speaker_count.configure(text="%d registered" % len(speakers))
        self._update_selection_label()

        # Broadcast status
        if active:
            extra = " · PC audio monitor" if snap["broadcast"].get("monitor") else ""
            self.lbl_broadcast.configure(
                text="● %s%s" % (snap["broadcast"]["status"], extra), foreground=GREEN
            )
        else:
            self.lbl_broadcast.configure(text="Broadcast: Idle", foreground=MUTED)
        if speakers and time.monotonic() >= self._status_hold_until:
            last = min(sp["age"] for sp in speakers)
            self._set_status(
                "%d speaker(s) registered · last heartbeat %s"
                % (len(speakers), ("just now" if last < 1 else "%ds ago" % int(last))),
                MUTED,
            )
        self.btn_stop.configure(state="normal" if active else "disabled")
        self.lbl_server.configure(text="●  SERVER ONLINE")
        self._refresh_job = self.root.after(300, self._refresh)

    def _on_close(self):
        if self._closing:
            return
        self._closing = True
        if self._refresh_job:
            try:
                self.root.after_cancel(self._refresh_job)
            except Exception:
                pass
        try:
            self.state.stop_http()
        finally:
            self.root.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="OpenAtlas InformaCast server for AtlasIED IPX speakers"
    )
    parser.add_argument("--bind", default=DEFAULT_BIND, help="HTTP bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP port (default 8081)")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="shared speaker command password")
    parser.add_argument(
        "--speaker-host",
        default="",
        help="override speaker command host (default: auto: emulator loopback, else speaker IP)",
    )
    parser.add_argument(
        "--speaker-port",
        type=int,
        default=0,
        help="override speaker command port (default: auto: emulator 8088, else registered port)",
    )
    parser.add_argument("--headless", action="store_true", help="run without the tkinter GUI")
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="stop RTP send loop on socket errors (used for tests)",
    )
    args = parser.parse_args(argv)

    state = InformaCastState(
        bind=args.bind,
        port=args.port,
        password=args.password,
        speaker_host=args.speaker_host,
        speaker_port=args.speaker_port,
        fail_fast=args.fail_fast,
    )
    try:
        state.start_http()
    except OSError as exc:
        print("Cannot start server on %s:%d: %s" % (args.bind, args.port, exc), file=sys.stderr)
        return 1

    if args.headless or tk is None:
        if tk is None and not args.headless:
            print("tkinter is not available; running headless", file=sys.stderr)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("\nStopping server...")
        finally:
            state.stop_http()
        return 0

    try:
        root = tk.Tk()
    except Exception as exc:
        print("Cannot open GUI: %s" % exc, file=sys.stderr)
        state.stop_http()
        return 1
    gui = InformaCastGUI(root, state)
    try:
        root.mainloop()
    finally:
        state.stop_http()
    return 0


if __name__ == "__main__":
    sys.exit(main())
