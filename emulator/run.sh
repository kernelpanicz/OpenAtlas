#!/usr/bin/env bash
# Emulate an AtlasIED IPX (armel) with QEMU and run /AtlasIED/startup.sh.
#
# Needs on Windows: Git Bash, Python 3 (with Pillow and tkinter for the
# display viewer), curl, 7-Zip (7z), tar and powershell.exe.  Everything is
# cached in $IPX_EMU_WORK (default: /tmp/ipxemu).  The firmware comes from
# Filesystem.tgz in the repository; if it is missing, the script downloads
# the official AtlasIED release.
#
# Environment:
#   IPX_HTTP_PORT   host port forwarded to guest port 80 (default 8080)
#   IPX_VNC_PORT    host port forwarded to guest VNC 5900 (default 5900)
#   IPX_API_PORT    host port forwarded to guest web API 7436 (default 7436)
#   IPX_UPDATER_PORT host port forwarded to guest updater 1764 (default 1764)
#   IPX_SPEAKER_PORT host port forwarded to guest speaker control 8080 (default 8088)
#   IPX_AUDIO_PORT  host TCP port for the guest audio output (default 1777)
#   IPX_VIEWER_PORT host TCP port for the display viewer (default 1779)
#   IPX_EMU_VIEWER  set to 0 to not start the display viewer (default 1)
#   IPX_EMU_VNC     set to 1 to also run the slow guest VNC server (default 0)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PROJECT="$(cd "$HERE/.." && pwd)"
WORK="${IPX_EMU_WORK:-/tmp/ipxemu}"
HTTP_PORT="${IPX_HTTP_PORT:-8080}"
VNC_PORT="${IPX_VNC_PORT:-5900}"
API_PORT="${IPX_API_PORT:-7436}"
UPDATER_PORT="${IPX_UPDATER_PORT:-1764}"
SPEAKER_PORT="${IPX_SPEAKER_PORT:-8088}"
AUDIO_PORT="${IPX_AUDIO_PORT:-1777}"
VIEWER_PORT="${IPX_VIEWER_PORT:-1779}"
export IPX_AUDIO_PORT="$AUDIO_PORT"
export IPX_VIEWER_PORT="$VIEWER_PORT"
export IPX_EMU_VIEWER="${IPX_EMU_VIEWER:-1}"
export IPX_EMU_VNC="${IPX_EMU_VNC:-0}"
DEB_MIRROR="https://archive.debian.org/debian"
FIRMWARE_URL="https://software.atlasied.com/AutoUpdate/Firmware/IPX/AtlasIED_IPX_Release_FS_v0x1820b1329.tgz"
DEBS=(
  pool/main/b/bash/bash_4.4-5_armel.deb
  pool/main/b/busybox/busybox-static_1.22.0-19+b3_armel.deb
  pool/main/g/glibc/libc6_2.24-11+deb9u4_armel.deb
  pool/main/g/gcc-6/libgcc1_6.3.0-18+deb9u1_armel.deb
  pool/main/g/gcc-6/libstdc++6_6.3.0-18+deb9u1_armel.deb
  pool/main/o/openssl1.0/libssl1.0.2_1.0.2u-1~deb9u1_armel.deb
  pool/main/o/openssl/libssl1.0.0_1.0.1t-1+deb8u8_armel.deb
  pool/main/n/ncurses/libtinfo5_6.0+20161126-1+deb9u2_armel.deb
  pool/main/libx/libxml2/libxml2_2.9.4+dfsg1-2.2+deb9u2_armel.deb
  pool/main/libx/libxml2/libxml2-utils_2.9.4+dfsg1-2.2+deb9u2_armel.deb
  pool/main/x/xz-utils/liblzma5_5.2.2-1.2+b1_armel.deb
  pool/main/z/zlib/zlib1g_1.2.8.dfsg-5_armel.deb
  pool/main/a/alsa-lib/libasound2_1.1.3-5_armel.deb
  pool/main/e/expat/libexpat1_2.2.0-2+deb9u3_armel.deb
  # Qt 4.8 runtime for MandarkLCD (stretch armel)
  pool/main/q/qt4-x11/libqtcore4_4.8.7+dfsg-11_armel.deb
  pool/main/q/qt4-x11/libqtgui4_4.8.7+dfsg-11_armel.deb
  pool/main/f/fontconfig/libfontconfig1_2.11.0-6.7+b1_armel.deb
  pool/main/f/fontconfig/fontconfig-config_2.11.0-6.7_all.deb
  pool/main/f/fonts-dejavu/fonts-dejavu-core_2.37-1_all.deb
  pool/main/f/freetype/libfreetype6_2.6.3-3.2+deb9u1_armel.deb
  pool/main/libp/libpng1.6/libpng16-16_1.6.28-1+deb9u1_armel.deb
  pool/main/g/glib2.0/libglib2.0-0_2.50.3-2+deb9u2_armel.deb
  pool/main/libf/libffi/libffi6_3.2.1-6_armel.deb
  pool/main/p/pcre3/libpcre3_8.39-3_armel.deb
  pool/main/n/nas/libaudio2_1.9.4-5+b1_armel.deb
  pool/main/libx/libx11/libx11-6_1.6.4-3+deb9u1_armel.deb
  pool/main/libx/libxext/libxext6_1.3.3-1+b2_armel.deb
  pool/main/libx/libxrender/libxrender1_0.9.10-1_armel.deb
  pool/main/libi/libice/libice6_1.0.9-2_armel.deb
  pool/main/libs/libsm/libsm6_1.2.2-1+b3_armel.deb
  pool/main/libx/libxcb/libxcb1_1.12-1_armel.deb
  pool/main/libx/libxau/libxau6_1.0.8-1_armel.deb
  pool/main/libx/libxdmcp/libxdmcp6_1.1.2-3_armel.deb
  pool/main/libb/libbsd/libbsd0_0.8.3-1_armel.deb
  pool/main/libx/libxt/libxt6_1.1.5-1_armel.deb
  pool/main/b/bzip2/libbz2-1.0_1.0.6-8.1_armel.deb
  pool/main/u/util-linux/libuuid1_2.29.2-1+deb9u1_armel.deb
  pool/main/libs/libselinux/libselinux1_2.6-3+b3_armel.deb
  # Xvfb (X display for MandarkLCD) and its libraries
  pool/main/x/xorg-server/xvfb_1.19.2-1+deb9u5_armel.deb
  pool/main/x/xorg-server/xserver-common_1.19.2-1+deb9u5_all.deb
  pool/main/x/x11-xkb-utils/x11-xkb-utils_7.7+3+b1_armel.deb
  pool/main/x/xkeyboard-config/xkb-data_2.19-1+deb9u1_all.deb
  pool/main/libx/libxkbfile/libxkbfile1_1.0.9-2_armel.deb
  pool/main/libg/libgcrypt20/libgcrypt20_1.7.6-2+deb9u3_armel.deb
  pool/main/libg/libgpg-error/libgpg-error0_1.26-2_armel.deb
  pool/main/m/mesa/libgl1-mesa-glx_13.0.6-1+b2_armel.deb
  pool/main/m/mesa/libglapi-mesa_13.0.6-1+b2_armel.deb
  pool/main/libd/libdrm/libdrm2_2.4.74-1_armel.deb
  pool/main/libx/libx11/libx11-xcb1_1.6.4-3+deb9u1_armel.deb
  pool/main/libx/libxcb/libxcb-dri2-0_1.12-1_armel.deb
  pool/main/libx/libxcb/libxcb-dri3-0_1.12-1_armel.deb
  pool/main/libx/libxcb/libxcb-glx0_1.12-1_armel.deb
  pool/main/libx/libxcb/libxcb-present0_1.12-1_armel.deb
  pool/main/libx/libxcb/libxcb-sync1_1.12-1_armel.deb
  pool/main/libx/libxdamage/libxdamage1_1.1.4-2+b3_armel.deb
  pool/main/libx/libxfixes/libxfixes3_5.0.3-1_armel.deb
  pool/main/libx/libxshmfence/libxshmfence1_1.2-1+b2_armel.deb
  pool/main/libx/libxxf86vm/libxxf86vm1_1.1.4-1+b2_armel.deb
  pool/main/p/pixman/libpixman-1-0_0.34.0-1_armel.deb
  pool/main/s/systemd/libsystemd0_232-25+deb9u12_armel.deb
  pool/main/l/lz4/liblz4-1_0.0~r131-2+b1_armel.deb
  pool/main/a/audit/libaudit1_2.6.7-2_armel.deb
  pool/main/libc/libcap-ng/libcap-ng0_0.7.7-3+b1_armel.deb
  pool/main/libc/libcap2/libcap2_2.25-1_armel.deb
  pool/main/libx/libxfont/libxfont2_2.0.1-3+deb9u1_armel.deb
  pool/main/libf/libfontenc/libfontenc1_1.1.3-1+b2_armel.deb
  pool/main/libx/libxaw/libxaw7_1.0.13-1+b2_armel.deb
  pool/main/libx/libxmu/libxmu6_1.1.2-2_armel.deb
  pool/main/libx/libxpm/libxpm4_3.5.12-1_armel.deb
  pool/main/libx/libx11/libx11-data_1.6.4-3+deb9u1_all.deb
  # fonts MandarkLCD expects in /usr/share/fonts/roboto
  pool/main/f/fonts-roboto/fonts-roboto-unhinted_0~20160106-2_all.deb
  # x11vnc server for the virtual X display
  pool/main/x/x11vnc/x11vnc_0.9.13-2+deb9u1_armel.deb
  pool/main/x/x11vnc/x11vnc-data_0.9.13-2+deb9u1_all.deb
  pool/main/libv/libvncserver/libvncserver1_0.9.11+dfsg-1.3~deb9u4_armel.deb
  pool/main/libv/libvncserver/libvncclient1_0.9.11+dfsg-1.3~deb9u4_armel.deb
  pool/main/o/openssl/libssl1.1_1.1.0l-1~deb9u1_armel.deb
  pool/main/g/gnutls28/libgnutls30_3.5.8-5+deb9u5_armel.deb
  pool/main/g/gmp/libgmp10_6.1.2+dfsg-1_armel.deb
  pool/main/n/nettle/libhogweed4_3.3-1+b2_armel.deb
  pool/main/n/nettle/libnettle6_3.3-1+b2_armel.deb
  pool/main/libi/libidn/libidn11_1.33-1+deb9u1_armel.deb
  pool/main/p/p11-kit/libp11-kit0_0.23.3-2_armel.deb
  pool/main/libt/libtasn1-6/libtasn1-6_4.10-1.1+deb9u1_armel.deb
  pool/main/libj/libjpeg-turbo/libjpeg62-turbo_1.5.1-2_armel.deb
  pool/main/libx/libxinerama/libxinerama1_1.1.3-1+b3_armel.deb
  pool/main/libx/libxrandr/libxrandr2_1.5.1-1_armel.deb
  pool/main/libx/libxtst/libxtst6_1.2.3-1_armel.deb
  pool/main/libx/libxi/libxi6_1.7.9-1_armel.deb
  pool/main/a/avahi/libavahi-client3_0.6.32-2_armel.deb
  pool/main/a/avahi/libavahi-common3_0.6.32-2_armel.deb
  pool/main/a/avahi/libavahi-common-data_0.6.32-2_armel.deb
  pool/main/d/dbus/libdbus-1-3_1.10.32-0+deb9u1_armel.deb
  pool/main/x/xft/libxft2_2.3.2-1+b2_armel.deb
  pool/main/libx/libxss/libxss1_1.2.2-1_armel.deb
  # libcurl for IPSpeaker (the web API server on port 7436)
  pool/main/c/curl/libcurl3_7.52.1-5+deb9u10_armel.deb
  pool/main/e/e2fsprogs/libcomerr2_1.43.4-2+deb9u1_armel.deb
  pool/main/k/krb5/libgssapi-krb5-2_1.15-1+deb9u1_armel.deb
  pool/main/k/krb5/libkrb5-3_1.15-1+deb9u1_armel.deb
  pool/main/k/krb5/libk5crypto3_1.15-1+deb9u1_armel.deb
  pool/main/k/krb5/libkrb5support0_1.15-1+deb9u1_armel.deb
  pool/main/k/keyutils/libkeyutils1_1.5.9-9_armel.deb
  pool/main/libi/libidn2-0/libidn2-0_0.16-1+deb9u1_armel.deb
  pool/main/libu/libunistring/libunistring0_0.9.6+really0.9.3-0.1_armel.deb
  pool/main/o/openldap/libldap-2.4-2_2.4.44+dfsg-5+deb9u4_armel.deb
  pool/main/o/openldap/libldap-common_2.4.44+dfsg-5+deb9u4_all.deb
  pool/main/c/cyrus-sasl2/libsasl2-2_2.1.27~101-g0780600+dfsg-3+deb9u1_armel.deb
  pool/main/c/cyrus-sasl2/libsasl2-modules-db_2.1.27~101-g0780600+dfsg-3+deb9u1_armel.deb
  pool/main/d/db5.3/libdb5.3_5.3.28-12+deb9u1_armel.deb
  pool/main/n/nghttp2/libnghttp2-14_1.18.1-1+deb9u1_armel.deb
  pool/main/libp/libpsl/libpsl5_0.17.0-3_armel.deb
  pool/main/r/rtmpdump/librtmp1_2.4+20151223.gitfa8646d.1-1+b1_armel.deb
  pool/main/libs/libssh2/libssh2-1_1.7.0-1+deb9u1_armel.deb
)

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing host tool: $1" >&2; exit 1; }; }
need curl; need 7z; need python; need tar; need cygpath; need powershell.exe

if [ "$IPX_EMU_VIEWER" = "1" ]; then
  python -c "import tkinter; from PIL import Image, ImageTk" 2>/dev/null || {
    echo "missing Python viewer packages (tkinter, Pillow)." >&2
    echo "Run: python -m pip install -r \"$HERE/../requirements.txt\"" >&2
    exit 1
  }
fi

mkdir -p "$WORK/debs" "$WORK/debx" "$WORK/qemu" "$WORK/release"

if [ ! -x "$WORK/qemu/qemu-system-arm.exe" ]; then
  if [ ! -f "$WORK/qemu-setup.exe" ]; then
    echo "downloading QEMU for Windows..."
    curl -fL --retry 3 -o "$WORK/qemu-setup.exe" \
      https://qemu.weilnetz.de/w64/2026/qemu-w64-setup-20260811.exe
  fi
  7z x -y -o"$WORK/qemu" "$WORK/qemu-setup.exe" >/dev/null
fi

if [ ! -f "$WORK/vmlinuz" ]; then
  echo "downloading armel kernel..."
  curl -fsSL --retry 3 -o "$WORK/vmlinuz" \
    https://archive.debian.org/debian/dists/jessie/main/installer-armel/current/images/versatile/netboot/vmlinuz-3.16.0-6-versatile
fi

for path in "${DEBS[@]}"; do
  name="$(basename "$path" .deb)"
  if [ ! -f "$WORK/debx/$name/data.tar" ]; then
    if [ ! -s "$WORK/debs/$name.deb" ]; then
      echo "downloading $name..."
      curl -fsSL --retry 2 -o "$WORK/debs/$name.deb.tmp" "$DEB_MIRROR/$path"
      mv "$WORK/debs/$name.deb.tmp" "$WORK/debs/$name.deb"
    fi
    mkdir -p "$WORK/debx/$name"
    7z x -y -o"$WORK/debx/$name" "$WORK/debs/$name.deb" >/dev/null
  fi
done

# Kernel network modules (smc91x + mii) for the QEMU versatilepb NIC.
if [ ! -f "$WORK/debx/linux-modules-versatile/data.tar" ]; then
  if [ ! -f "$WORK/linux-image.deb" ]; then
    echo "downloading versatile kernel modules..."
    curl -fsSL --retry 3 -o "$WORK/linux-image.deb" \
      https://archive.debian.org/debian/pool/main/l/linux/linux-image-3.16.0-6-versatile_3.16.56-1+deb8u1_armel.deb
  fi
  mkdir -p "$WORK/linuximg"
  [ -f "$WORK/linuximg/data.tar" ] || 7z x -y -o"$WORK/linuximg" "$WORK/linux-image.deb" >/dev/null
  [ -d "$WORK/linuximg/tree/lib" ] || 7z x -y -o"$WORK/linuximg/tree" "$WORK/linuximg/data.tar" >/dev/null
  NETMOD="$WORK/linuximg/tree/lib/modules/3.16.0-6-versatile/kernel/drivers/net"
  MODTREE="$WORK/linuximg/modtree/lib/modules/3.16.0-6-versatile/kernel/drivers/net"
  mkdir -p "$MODTREE/ethernet/smsc" "$WORK/debx/linux-modules-versatile"
  cp "$NETMOD/mii.ko" "$MODTREE/mii.ko"
  cp "$NETMOD/ethernet/smsc/smc91x.ko" "$MODTREE/ethernet/smsc/smc91x.ko"
  ( cd "$WORK/linuximg/modtree" && tar -cf "$WORK/debx/linux-modules-versatile/data.tar" lib )
fi

if [ -d "$PROJECT/AtlasIED" ] || [ -f "$PROJECT/Filesystem.tgz" ]; then
  FS_ROOT="$PROJECT"
else
  FS_ROOT="$WORK/release"
  if [ ! -f "$FS_ROOT/Filesystem.tgz" ]; then
    echo "downloading AtlasIED IPX firmware..."
    rm -f "$FS_ROOT/Filesystem.tgz"
    if [ ! -s "$WORK/release.tgz" ]; then
      curl -fsSL --retry 3 -o "$WORK/release.tgz.tmp" "$FIRMWARE_URL"
      mv "$WORK/release.tgz.tmp" "$WORK/release.tgz"
    fi
    tar -xzf "$WORK/release.tgz" -C "$FS_ROOT"
  fi
fi

echo "building initramfs..."
python "$HERE/build_initramfs.py" "$(cygpath -w "$FS_ROOT")" \
  "$(cygpath -w "$WORK/debx")" "$(cygpath -w "$WORK/initramfs.cpio.gz")"

echo "starting host audio player on 127.0.0.1:$AUDIO_PORT..."
python "$HERE/host_audio.py" --port "$AUDIO_PORT" > "$WORK/audio.log" 2>&1 &
AUDIO_PID=$!
VIEWER_PID=""
rm -f "$WORK/lcd-live.png"
if [ "$IPX_EMU_VIEWER" = "1" ]; then
  echo "starting display viewer on 127.0.0.1:$VIEWER_PORT..."
  python "$HERE/viewer.py" --port "$VIEWER_PORT" --snapshot "$(cygpath -w "$WORK/lcd-live.png")" > "$WORK/viewer.log" 2>&1 &
  VIEWER_PID=$!
fi
LOG="$WORK/qemu.log"
QPID=""
stop_qemu() {
  if [ -n "$QPID" ]; then
    kill "$QPID" 2>/dev/null || true
  fi
  powershell.exe -NoProfile -Command \
    'Get-Process qemu-system-arm -ErrorAction SilentlyContinue | Stop-Process -Force' \
    >/dev/null 2>&1 || true
}
cleanup() {
  stop_qemu
  kill "$AUDIO_PID" 2>/dev/null || true
  if [ -n "$VIEWER_PID" ]; then
    kill "$VIEWER_PID" 2>/dev/null || true
  fi
}
trap 'stop_qemu' INT TERM
trap cleanup EXIT

rm -f "$LOG"
echo "booting QEMU (ARM versatilepb, user networking, HTTP: http://127.0.0.1:$HTTP_PORT/, display viewer: 127.0.0.1:$VIEWER_PORT, API: 127.0.0.1:$API_PORT, updater: 127.0.0.1:$UPDATER_PORT, speaker control: 127.0.0.1:$SPEAKER_PORT)..."
echo "QEMU keeps running. Press Ctrl+C to stop."
(
  cd "$WORK"
  ./qemu/qemu-system-arm.exe -M versatilepb -cpu arm926 -m 256 -nographic \
    -nic "user,model=smc91c111,hostfwd=tcp:127.0.0.1:${HTTP_PORT}-:80,hostfwd=tcp:127.0.0.1:${VNC_PORT}-:5900,hostfwd=tcp:127.0.0.1:${API_PORT}-:7436,hostfwd=tcp:127.0.0.1:${UPDATER_PORT}-:1764,hostfwd=tcp:127.0.0.1:${SPEAKER_PORT}-:8080" \
    -kernel "$(cygpath -w "$WORK/vmlinuz")" \
    -initrd "$(cygpath -w "$WORK/initramfs.cpio.gz")" \
    -append "console=ttyAMA0 rdinit=/init panic=1" -no-reboot
) > "$LOG" 2>&1 &
QPID=$!
wait "$QPID" || true
cleanup
trap - EXIT

python - "$(cygpath -w "$LOG")" "$(cygpath -w "$WORK/last-run.log")" <<'PY'
import sys
raw = open(sys.argv[1], 'rb').read().decode('utf-8', 'replace')
start = raw.find('=== AtlasIED IPX emulator boot ===')
body = raw[start:] if start >= 0 else raw
open(sys.argv[2], 'w', encoding='utf-8').write(body)
print(body)
PY
