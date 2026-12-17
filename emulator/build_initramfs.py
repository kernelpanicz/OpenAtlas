#!/usr/bin/env python3
"""Build an ARM initramfs that emulates the AtlasIED IPX filesystem.

Inputs come from an unpacked firmware tree (or a release Filesystem.tgz) and
extracted Debian armel .deb data.tar files.  Output is a newc cpio.gz image
for qemu-system-arm.

Usage:
  build_initramfs.py <filesystem-root> <deb-data-tar-dir> <out.cpio.gz>

"""
import gzip
import io
import math
import os
import struct
import sys
import tarfile
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
VNC = os.environ.get("IPX_EMU_VNC", "0") == "1"
DEBUG = os.environ.get("IPX_EMU_DEBUG", "0") == "1"
VIEWER_PORT = os.environ.get("IPX_VIEWER_PORT", "1779")

# ---------------------------------------------------------------- cpio utils

def tone_wav(freq, seconds=0.3, rate=16000):
    """Return a small mono 16-bit WAV tone for generated audio prompts."""
    count = int(rate * seconds)
    frames = bytearray()
    for i in range(count):
        fade = min(1.0, i / 160.0, (count - 1 - i) / 160.0)
        sample = int(12000 * fade * math.sin(2.0 * math.pi * freq * i / rate))
        frames += struct.pack("<h", sample)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return out.getvalue()


CPIO_MAGIC = b"070701"


def cpio_entry(name, mode, data=b"", nlink=1, ino=0, rdev=(0, 0)):
    name_b = name.encode() + b"\0"
    fields = [
        ino, mode, 0, 0, nlink, int(time.time()), len(data),
        0, 0, rdev[0], rdev[1], len(name_b), 0,
    ]
    hdr = CPIO_MAGIC + b"".join(b"%08x" % f for f in fields)
    out = hdr + name_b
    out += b"\0" * ((4 - len(out) % 4) % 4)
    out += data
    out += b"\0" * ((4 - len(out) % 4) % 4)
    return out


class Image:
    def __init__(self):
        self.entries = {}  # path -> (kind, mode, payload)

    @staticmethod
    def norm(name):
        name = name.replace("\\", "/")
        while name.startswith("./"):
            name = name[2:]
        name = name.lstrip("/")
        if name in ("", "."):
            return None
        return name

    def add(self, name, kind, mode, payload=b""):
        n = self.norm(name)
        if n is None:
            return
        self.entries[n] = (kind, mode, payload)
        parts = n.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            d = "/".join(parts[:i])
            if d not in self.entries:
                self.entries[d] = ("dir", 0o755, b"")

    def add_tar(self, tf, keep):
        for m in tf.getmembers():
            n = self.norm(m.name)
            if n is None or not keep(n):
                continue
            if m.isdir():
                self.add(n, "dir", m.mode & 0o7777)
            elif m.issym():
                self.add(n, "sym", 0o777, m.linkname.encode())
            elif m.islnk():
                target = self.norm(m.linkname)
                ent = self.entries.get(target)
                if ent and ent[0] == "file":
                    self.add(n, "file", m.mode & 0o7777, ent[2])
            elif m.isfile():
                self.add(n, "file", m.mode & 0o7777, tf.extractfile(m).read())

    def write(self, path, data, mode=0o644):
        self.add(path, "file", mode, data)

    def symlink(self, path, target):
        self.add(path, "sym", 0o777, target.encode())

    def read(self, path):
        e = self.entries.get(self.norm(path))
        return e[2] if e and e[0] == "file" else None

    def build(self):
        out = bytearray()
        ino = 1
        for name in sorted(self.entries):
            kind, mode, payload = self.entries[name]
            if kind == "dir":
                out += cpio_entry(name, 0o040000 | mode, b"", 2, ino)
            elif kind == "sym":
                out += cpio_entry(name, 0o120000 | 0o777, payload, 1, ino)
            else:
                out += cpio_entry(name, 0o100000 | mode, payload, 1, ino)
            ino += 1
        out += cpio_entry("TRAILER!!!", 0, b"", 1, 0)
        return bytes(out)


# ------------------------------------------------------------------ firmware

FIRMWARE_ROOTS = ("AtlasIED", "boot", "etc", "lib", "mnt", "usr")
FIRMWARE_SKIP = ("lib/firmware/", "boot/", "usr/local/")

# Symlinks from Filesystem.tgz.  Windows checkouts can unpack these as empty
# files or plain text, so use this table instead of following them on disk.
FIRMWARE_LINKS = {
    "AtlasIED/IPSpeaker": "/AtlasIED/IPSpeaker_0x1820",
    "AtlasIED/MandarkLCD": "/AtlasIED/MandarkLCD_0x1820",
    "AtlasIED/Oracle": "/AtlasIED/Oracle_0x1820",
    "AtlasIED/historian": "/AtlasIED/historian_0x1820",
    "AtlasIED/iedupdater": "/AtlasIED/iedupdater_0x1820",
    "AtlasIED/mandarkCallManager": "/AtlasIED/mandarkCallManager_0x1820",
    "AtlasIED/middleMan": "/AtlasIED/middleMan_0x1820",
    "AtlasIED/packetCapture": "/AtlasIED/packetCapture_0x1820",
    "AtlasIED/speakermon": "/AtlasIED/speakermon_0x1820",
    "AtlasIED/vlanManager": "/AtlasIED/vlanManager_0x1820",
    "boot/uImage": "/boot/uImage-3.4.112-rt143-v1.3.6.1-rc1-m3_a462",
    "etc/rc5.d/S96lldp.sh": "/etc/init.d/lldp.sh",
    "lib/firmware/css-loader": "/lib/firmware/css-loader_ba5d",
    "mnt/sub/libM5tSceAgent.so": "/mnt/sub/libM5tSceAgent.so_37c8",
    "mnt/sub/libplatform.so": "/mnt/sub/libplatform.so_56d4",
    "mnt/sub/librtp.so.1.0.0": "/mnt/sub/librtp.so.1.0.0_c708",
    "mnt/sub/libwrtp.so.1.0.0": "/mnt/sub/libwrtp.so.1.0.0_1270",
    "usr/local/lib/liblldpctl.so": "liblldpctl.so.4.8.0",
    "usr/local/lib/liblldpctl.so.4": "liblldpctl.so.4.8.0",
}

FIRMWARE_EXEC = {
    "AtlasIED/IPSpeaker_0x1820",
    "AtlasIED/MandarkLCD_0x1820",
    "AtlasIED/Oracle_0x1820",
    "AtlasIED/ai_msg",
    "AtlasIED/historian_0x1820",
    "AtlasIED/iedupdater_0x1820",
    "AtlasIED/mandarkCallManager_0x1820",
    "AtlasIED/middleMan_0x1820",
    "AtlasIED/packetCapture_0x1820",
    "AtlasIED/speakermon_0x1820",
    "AtlasIED/startup.sh",
    "AtlasIED/vlanManager_0x1820",
    "etc/init.d/lldp.sh",
    "etc/init.d/logs.sh",
    "etc/init.d/setslp",
    "mnt/sub/libM5tSceAgent.so_37c8",
    "mnt/sub/libplatform.so_56d4",
    "mnt/sub/librtp.so.1.0.0_c708",
    "mnt/sub/libwrtp.so.1.0.0_1270",
    "usr/bin/alsaLoopBack",
}


def add_unpacked_firmware(img, fs_root):
    for top in FIRMWARE_ROOTS:
        base = os.path.join(fs_root, top)
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            dirs.sort()
            files.sort()
            rel_root = os.path.relpath(root, fs_root).replace("\\", "/")
            prefix = "" if rel_root == "." else rel_root.rstrip("/") + "/"
            if prefix and prefix.startswith(FIRMWARE_SKIP):
                dirs[:] = []
                continue
            if prefix:
                img.add(prefix.rstrip("/"), "dir", 0o755)
            for fn in files:
                rel = prefix + fn
                if rel.startswith(FIRMWARE_SKIP):
                    continue
                if rel in FIRMWARE_LINKS:
                    img.symlink(rel, FIRMWARE_LINKS[rel])
                    continue
                src = os.path.join(root, fn)
                if os.path.islink(src):
                    img.symlink(rel, os.readlink(src))
                    continue
                with open(src, "rb") as f:
                    data = f.read()
                img.write(rel, data, 0o755 if rel in FIRMWARE_EXEC else 0o644)


def add_firmware(img, fs_root):
    if os.path.isdir(os.path.join(fs_root, "AtlasIED")):
        add_unpacked_firmware(img, fs_root)
    else:
        tgz = os.path.join(fs_root, "Filesystem.tgz")
        with tarfile.open(tgz) as tf:
            img.add_tar(tf, lambda n: not n.startswith(FIRMWARE_SKIP))

    # Overlay the project web UI files (Wi-Fi setup card and save fixes).
    overlay_root = os.path.join(HERE, "overlay")
    if os.path.isdir(overlay_root):
        for root, dirs, files in os.walk(overlay_root):
            dirs.sort()
            for fn in sorted(files):
                src = os.path.join(root, fn)
                rel = os.path.relpath(src, overlay_root).replace("\\", "/")
                with open(src, "rb") as f:
                    data = f.read()
                mode = 0o755 if rel.startswith("AtlasIED/www/cgi-bin/") else 0o644
                img.write(rel, data, mode)

    # Seed config with a black display and 24-hour clock.
    cfg = os.environ.get("IPX_CONFIG") or os.path.join(HERE, "config.json")
    if os.path.isfile(cfg):
        with open(cfg, "rb") as f:
            img.write("AtlasIED/config.json", f.read(), 0o666)

    # Start the device apps sooner in the emulator.  The real device waits 10 s
    # for hardware; the emulator network and filesystem are already ready.
    startup = img.read("AtlasIED/startup.sh")
    if startup and b"declare -r init_startup_timout=10" in startup:
        img.write(
            "AtlasIED/startup.sh",
            startup.replace(b"declare -r init_startup_timout=10",
                            b"declare -r init_startup_timout=2"),
            0o755,
        )

    # The release archive lacks the factory audio prompts except reg-dropped.
    # Add short generated WAV tones so the web UI play buttons work.
    audio_prompts = {
        "test.wav": 440, "tone.wav": 660, "beep.wav": 880,
        "welcome.wav": 523, "ring.wav": 700, "nightring.wav": 600,
        "logic1triggered.wav": 480, "logic2triggered.wav": 540,
        "attentionplease.wav": 620, "rebooting.wav": 400,
        "resetting.wav": 360, "myipaddressis.wav": 500,
        "emergency.wav": 950, "dot.wav": 800,
    }
    for name, freq in audio_prompts.items():
        rel = "mnt/data/audio/" + name
        if rel not in img.entries:
            img.write(rel, tone_wav(freq), 0o644)

    # Virtual audio output: the guest kernel has no sound card driver, so
    # aplay forwards the WAV file to the host player (host_audio.py) on the
    # QEMU user-networking gateway 10.0.2.2.
    audio_port = os.environ.get("IPX_AUDIO_PORT", "1777")
    img.write("usr/bin/aplay", (
        "#!/bin/busybox sh\n"
        "FILE=\"\"\n"
        "for arg in \"$@\"; do\n"
        "  case \"$arg\" in\n"
        "    -*) ;;\n"
        "    *) [ -f \"$arg\" ] && FILE=\"$arg\" ;;\n"
        "  esac\n"
        "done\n"
        "[ -n \"$FILE\" ] || exit 0\n"
        "exec /bin/busybox nc 10.0.2.2 " + audio_port + " < \"$FILE\"\n"
    ).encode(), 0o755)

    # sonames used by the service apps, pointing at the bundled libraries
    for link, target in [
        ("mnt/sub/librtp.so.1", "librtp.so.1.0.0"),
        ("mnt/sub/libwrtp.so.1", "libwrtp.so.1.0.0"),
        ("mnt/sub/libM5tSceAgent.so.1", "libM5tSceAgent.so"),
    ]:
        img.symlink(link, target)

    img.write(
        "AtlasIED/setenv.sh",
        b"export LD_LIBRARY_PATH=/mnt/sub:/AtlasIED:/lib:/usr/lib:/usr/lib/arm-linux-gnueabi\n"
        b"export TZ=GMT0\n",
        0o644,
    )

    # Static IP config so startup.sh takes the non-DHCP code path.  udhcpc is
    # still available for testing from the shell.
    img.write(
        "AtlasIED/config.xml",
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b"<IPModuleConfiguration>\n"
        b"  <Network>\n"
        b'    <ConfigItem ID="117">\n'
        b"      <Value>static</Value>\n"
        b"    </ConfigItem>\n"
        b"  </Network>\n"
        b"</IPModuleConfiguration>\n",
        0o644,
    )

    img.write("mnt/data/interfaces", (
        "auto lo\niface lo inet loopback\n\n"
        "auto eth0\niface eth0 inet dhcp\n"
    ).encode(), 0o644)

    for d in [
        "AtlasIED/pid", "AtlasIED/scripting", "AtlasIED/audio",
        "mnt/data", "mnt/logs",         "var/run", "var/log", "var/tmp", "var/lib", "var/lib/xkb", "tmp",
        "tmp/.X11-unix", "root", "etc", "etc/udhcpc", "etc/fonts",
        "proc", "sys", "dev",
    ]:
        img.add(d, "dir", 0o755)

    # Minimal system files the appliance apps expect.
    img.write("etc/passwd", (
        "root:x:0:0:root:/root:/bin/sh\n"
        "iedadmin:x:1000:1000:AtlasIED:/mnt/data:/bin/sh\n"
    ).encode(), 0o644)
    img.write("etc/group", (
        "root:x:0:\n"
        "iedadmin:x:1000:\n"
    ).encode(), 0o644)
    img.write("etc/hosts", (
        "127.0.0.1 localhost AtlasIED_IPX\n"
    ).encode(), 0o644)
    img.write("etc/nsswitch.conf", (
        "passwd: files\ngroup: files\nhosts: files dns\n"
    ).encode(), 0o644)
    img.write("etc/resolv.conf", b"nameserver 10.0.2.3\n", 0o644)


# --------------------------------------------------------------- debian libs

def add_debs(img, deb_dir):
    for name in sorted(os.listdir(deb_dir)):
        tar_path = os.path.join(deb_dir, name, "data.tar")
        if not os.path.isfile(tar_path):
            continue
        with tarfile.open(tar_path) as tf:
            def keep(n):
                return n.startswith((
                    "lib/", "usr/lib/", "bin/", "sbin/", "usr/bin/",
                    "usr/sbin/", "etc/fonts/", "etc/X11/", "usr/share/fonts/",
                    "usr/share/X11/", "usr/share/x11vnc/",
                ))
            img.add_tar(tf, keep)

    # Debian armel keeps libraries in /lib/arm-linux-gnueabi and
    # /usr/lib/arm-linux-gnueabi.  Expose every soname at the top level too,
    # so the device binaries find them through the normal search path.
    for base in ("lib", "usr/lib"):
        multi = base + "/arm-linux-gnueabi/"
        for name in list(img.entries):
            if not name.startswith(multi):
                continue
            child = name[len(multi):]
            if "/" in child or not child:
                continue
            link = base + "/" + child
            if link not in img.entries:
                img.symlink(link, "arm-linux-gnueabi/" + child)
    if "lib/arm-linux-gnueabi/ld-linux.so.3" in img.entries:
        img.symlink("lib/ld-linux.so.3", "arm-linux-gnueabi/ld-linux.so.3")

    # MandarkLCD loads its Qt fonts from /usr/share/fonts/roboto/.  Debian
    # ships them under /usr/share/fonts/truetype/roboto/unhinted/.
    for name in list(img.entries):
        base = os.path.basename(name)
        if name.startswith("usr/share/fonts/") and base.lower().endswith(".ttf") \
                and base.startswith("Roboto"):
            img.write("usr/share/fonts/roboto/" + base, img.entries[name][2], 0o644)
    # Drop the original Roboto directory: the flattened copies above are enough
    # and save about 7 MB of guest RAM.
    for name in list(img.entries):
        if name.startswith("usr/share/fonts/truetype/roboto"):
            del img.entries[name]

    # Qt/Embedded compatibility shim: MandarkLCD was linked against
    # libQtGuiE.so.4 / libQtCoreE.so.4.  Debian Qt 4.8 gives every symbol it
    # needs except QWidget::qwsEvent(), which the shim provides.
    shim = os.path.join(HERE, "libs", "libQtGuiE.so.4")
    if os.path.isfile(shim):
        with open(shim, "rb") as f:
            img.write("usr/lib/arm-linux-gnueabi/libQtGuiE.so.4", f.read(), 0o755)
        img.symlink("usr/lib/libQtGuiE.so.4", "arm-linux-gnueabi/libQtGuiE.so.4")
        if "usr/lib/arm-linux-gnueabi/libQtCore.so.4" in img.entries:
            img.symlink("usr/lib/arm-linux-gnueabi/libQtCoreE.so.4", "libQtCore.so.4")
            img.symlink("usr/lib/libQtCoreE.so.4", "arm-linux-gnueabi/libQtCoreE.so.4")

    # Stubs for device libraries not present in the release tgz.  IPSpeaker
    # (the web API server on port 7436) links against them.  libshm.so.1 is
    # the LD_PRELOAD shim that emulates /dev/sharedmem.  libfb.so.1 is the
    # LD_PRELOAD shim that gives MandarkLCD a 1920x480 framebuffer.
    for name in ("libslp.so.1", "libdua.so.1", "libcoma.so.1", "libshm.so.1",
                 "libfb.so.1"):
        path = os.path.join(HERE, "libs", name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                img.write("usr/lib/arm-linux-gnueabi/" + name, f.read(), 0o755)
            img.symlink("usr/lib/" + name, "arm-linux-gnueabi/" + name)


# ------------------------------------------------------------------ busybox

APPLETS = [
    "sh", "ash", "mount", "umount", "awk", "logger", "sleep", "cat", "rm",
    "kill", "install", "basename", "dirname", "grep", "mkdir", "chmod",
    "ls", "ps", "sed", "tr", "cut", "head", "tail", "echo", "printf",
    "dmesg", "free", "df", "id", "env", "date", "tar", "gzip", "gunzip",
    "find", "wc", "sort", "uniq", "netstat", "ifconfig", "route",
    "hostname", "cp", "mv", "touch", "ln", "readlink", "stat", "true",
    "false", "test", "expr", "mktemp", "nohup", "sync", "poweroff",
    "reboot", "halt", "ping", "wget", "nc", "udhcpc", "syslogd", "klogd",
    "httpd", "insmod", "lsmod", "modprobe", "ip", "timeout",
]


def add_harness(img):
    bb = img.read("bin/busybox")
    if not bb:
        sys.exit("busybox missing from deb inputs")
    for a in APPLETS:
        for d in ("bin", "sbin", "usr/bin", "usr/sbin"):
            p = d + "/" + a
            if p not in img.entries:
                img.symlink(p, "/bin/busybox")

    # udhcpc runs this script after it gets a lease.
    img.write("etc/udhcpc/default.script", b"""#!/bin/busybox sh
case "$1" in
  deconfig)
    /bin/busybox ifconfig "$interface" 0.0.0.0 2>/dev/null
    ;;
  bound|renew)
    /bin/busybox ifconfig "$interface" "$ip" netmask "${subnet:-255.255.255.0}" broadcast "${broadcast:-10.0.2.255}" up
    if [ -n "$router" ]; then
      /bin/busybox route add default gw $router 2>/dev/null
    fi
    if [ -n "$dns" ]; then
      echo "nameserver $dns" > /etc/resolv.conf
    fi
    ;;
esac
""", 0o755)

    # The app calls fbset; the emulated framebuffer shim already reports the
    # 1920x480 mode, so accept the command without changing anything.
    img.write("usr/bin/fbset", b"#!/bin/busybox sh\nexit 0\n", 0o755)

    # Host viewer streamer: sends changed rows of the Xvfb screen to the host.
    fbsend = os.path.join(HERE, "libs", "fbsend")
    if os.path.isfile(fbsend):
        with open(fbsend, "rb") as f:
            img.write("usr/bin/fbsend", f.read(), 0o755)

    # Stand-in for the device's mini_httpd (not in the release tgz): reads the
    # same config file and serves /AtlasIED/www with busybox httpd.
    img.write("usr/bin/mini_httpd", b"""#!/bin/busybox sh
DIR=/AtlasIED/www
PORT=80
CGI=""
while IFS='=' read -r key val; do
  case "$key" in
    dir) DIR="$val" ;;
    port) PORT="$val" ;;
    cgipat) CGI="$val" ;;
  esac
done < "${2:-/mnt/data/mini_httpd.conf}"
exec /bin/busybox httpd -f -p "$PORT" -h "$DIR"
""", 0o755)

    init_script = b"""#!/bin/busybox sh
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox mount -t tmpfs tmpfs /tmp
# Give the RAM root filesystem room for the extracted initramfs and apps.
/bin/busybox mount -o remount,size=220M / 2>/dev/null
# Provide a fake watchdog device: the real IPX has a hardware watchdog.
/bin/busybox mount -t tmpfs tmpfs /dev
/bin/busybox mknod /dev/console c 5 1
/bin/busybox mknod /dev/null c 1 3
/bin/busybox mknod /dev/zero c 1 5
/bin/busybox mknod /dev/tty c 5 0
/bin/busybox mknod /dev/random c 1 8
/bin/busybox mknod /dev/urandom c 1 9
/bin/busybox chmod 666 /dev/random /dev/urandom
/bin/busybox touch /dev/watchdog
/bin/busybox chmod 666 /dev/watchdog
/bin/busybox mknod /dev/fb0 c 29 0 2>/dev/null
/bin/busybox touch /dev/dvf9a
/bin/busybox chmod 666 /dev/dvf9a
/bin/busybox chmod 1777 /tmp/.X11-unix
# QEMU versatilepb NIC + kernel modules
/bin/busybox insmod /lib/modules/3.16.0-6-versatile/kernel/drivers/net/mii.ko 2>/dev/null
/bin/busybox insmod /lib/modules/3.16.0-6-versatile/kernel/drivers/net/ethernet/smsc/smc91x.ko
/bin/busybox ifconfig lo 127.0.0.1 up
/bin/busybox ifconfig eth0 up
/bin/busybox mkdir -p /dev/shm
/bin/busybox mount -t tmpfs tmpfs /dev/shm 2>/dev/null
/bin/busybox chmod 1777 /dev/shm 2>/dev/null
/bin/busybox dd if=/dev/zero of=/dev/shm/sharedmem bs=1024 count=1 seek=16383 2>/dev/null
/bin/busybox chmod 666 /dev/shm/sharedmem 2>/dev/null
echo "=== AtlasIED IPX emulator boot ==="
/bin/busybox dmesg | /bin/busybox grep -iE 'smc91|eth0|firmware' | /bin/busybox tail -n 8
export USER= HOME=/root PATH=/bin:/sbin:/usr/bin:/usr/sbin
export LD_LIBRARY_PATH=/mnt/sub:/AtlasIED:/lib:/usr/lib:/usr/lib/arm-linux-gnueabi
export TERM=linux
# X display for MandarkLCD (Qt 4 X11 build)
export DISPLAY=:0
/bin/busybox mkdir -p /tmp/xvfb
/usr/bin/Xvfb :0 -screen 0 1920x480x16 -dpi 72 -fbdir /tmp/xvfb -nolisten tcp > /tmp/xvfb.log 2>&1 &
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  [ -S /tmp/.X11-unix/X0 ] && [ -f /tmp/xvfb/Xvfb_screen0 ] && break
  /bin/busybox sleep 1
done
# Xvfb writes an XWD header before the pixels; libfb.so.1 maps the pixel area.
/bin/busybox dd if=/dev/zero of=/tmp/xvfb/Xvfb_screen0 bs=1 count=1 seek=10485759 2>/dev/null
# Shared frame sequence counter for tear-free screen snapshots.
/bin/busybox dd if=/dev/zero of=/tmp/fb.seq bs=4096 count=1 2>/dev/null
/bin/busybox chmod 666 /tmp/fb.seq 2>/dev/null
# Send the Xvfb screen to the host viewer (fast path, no VNC encoding).
/usr/bin/fbsend 10.0.2.2 __VIEWER_PORT__ > /tmp/fbsend.log 2>&1 &
# Optional VNC server for the virtual X display (host port 5900).
if [ "__VNC__" = "1" ]; then
  /bin/busybox touch /tmp/xvfb/use_vnc
  /usr/bin/x11vnc -display :0 -rfbport 5900 -forever -shared -nopw -noxdamage -quiet > /tmp/x11vnc.log 2>&1 &
  /bin/busybox sleep 1
fi
cd /AtlasIED
if [ -x /AtlasIED/IPSpeaker ]; then
  mv /AtlasIED/IPSpeaker /AtlasIED/IPSpeaker.orig
  printf '#!/bin/busybox sh\nexport LD_PRELOAD=/usr/lib/libshm.so.1\nexec /AtlasIED/IPSpeaker.orig "$@"\n' > /AtlasIED/IPSpeaker
  chmod +x /AtlasIED/IPSpeaker
fi
if [ -x /AtlasIED/MandarkLCD ]; then
  mv /AtlasIED/MandarkLCD /AtlasIED/MandarkLCD.orig
  printf '#!/bin/busybox sh\nexport LD_PRELOAD=/usr/lib/libfb.so.1\nexec /AtlasIED/MandarkLCD.orig "$@"\n' > /AtlasIED/MandarkLCD
  chmod +x /AtlasIED/MandarkLCD
fi
/bin/bash /AtlasIED/startup.sh > /tmp/startup.log 2>&1 &
SPID=$!
echo "started startup.sh pid=$SPID"
if [ "__KILLTEST__" = "1" ]; then
  ( for i in $(/bin/busybox seq 1 100); do /bin/busybox grep -q 'ScrollingBanner::finished' /tmp/startup.log 2>/dev/null && break; /bin/busybox sleep 1; done
    /bin/busybox sleep 2
    echo "=== kill MandarkLCD at test ==="
    for p in /proc/[0-9]* ; do c=$(/bin/busybox cat $p/comm 2>/dev/null); case "$c" in MandarkLCD*) echo "killing $p $c"; /bin/busybox kill -9 $(/bin/busybox basename $p) 2>/dev/null;; esac; done
  ) &
fi
sleep 14
echo "=== network ==="
/bin/busybox ifconfig -a 2>&1
/bin/busybox route -n 2>&1
echo "=== listeners ==="
/bin/busybox netstat -ltn 2>&1
echo "=== memory ==="
/bin/busybox free 2>&1
echo "=== xvfb log ==="
/bin/busybox cat /tmp/xvfb.log 2>&1
echo "=== fbsend log ==="
/bin/busybox cat /tmp/fbsend.log 2>/dev/null
echo "=== x11vnc log ==="
/bin/busybox cat /tmp/x11vnc.log 2>/dev/null
echo "=== web check (guest) ==="
/bin/busybox wget -q -O /tmp/index.html http://127.0.0.1/ 2>&1 && /bin/busybox head -c 200 /tmp/index.html
echo ""
echo "=== /tmp/startup.log ==="
/bin/busybox cat /tmp/startup.log
echo "=== ps ==="
/bin/busybox ps
echo "=== pid files ==="
for p in /AtlasIED/pid/*.pid ; do echo "$p -> $(/bin/busybox cat $p)"; done
echo "=== running atlas processes ==="
for p in /proc/[0-9]* ; do c=$(/bin/busybox cat $p/comm 2>/dev/null); case "$c" in speakermon|Oracle|IPSpeaker|middleMan|iedupdater|mandarkCallManager|historian|MandarkLCD|vlanManager) echo "$p $c state=$(/bin/busybox awk '{print $3}' $p/stat 2>/dev/null)";; esac; done
if [ "__DEBUG__" = "1" ]; then
  echo "=== /AtlasIED/config.json ==="
  /bin/busybox cat /AtlasIED/config.json 2>&1
  echo "=== config files ==="
  /bin/busybox ls -la /AtlasIED /mnt/data /var/tmp 2>&1
  /bin/busybox cat /mnt/data/config_backup.json 2>&1
  /bin/busybox cat /var/tmp/config.json 2>&1
  echo "=== cpu sample 1 ==="
  for p in /proc/[0-9]* ; do echo "$p $(/bin/busybox cat $p/comm 2>/dev/null) $(/bin/busybox cat $p/stat 2>/dev/null)"; done
  /bin/busybox sleep 3
  echo "=== cpu sample 2 ==="
  for p in /proc/[0-9]* ; do echo "$p $(/bin/busybox cat $p/comm 2>/dev/null) $(/bin/busybox cat $p/stat 2>/dev/null)"; done
 fi
echo "=== emulator running ==="
while true; do /bin/busybox sleep 3600; done
"""
    init_script = init_script.replace(b"__VIEWER_PORT__", VIEWER_PORT.encode())
    init_script = init_script.replace(b"__VNC__", b"1" if VNC else b"0")
    init_script = init_script.replace(b"__DEBUG__", b"1" if DEBUG else b"0")
    init_script = init_script.replace(b"__KILLTEST__", b"1" if os.environ.get("IPX_TEST_KILL", "0") == "1" else b"0")
    img.write("init", init_script, 0o755)


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    fs_root, deb_dir, out_path = sys.argv[1:4]
    img = Image()
    add_firmware(img, fs_root)
    add_debs(img, deb_dir)
    add_harness(img)
    raw = img.build()
    with gzip.open(out_path, "wb", compresslevel=6) as g:
        g.write(raw)
    print("wrote %s (%d bytes entries, %d bytes raw, %d bytes gz)" % (
        out_path, len(img.entries), len(raw), os.path.getsize(out_path)))


if __name__ == "__main__":
    main()
