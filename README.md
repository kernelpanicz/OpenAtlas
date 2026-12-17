<br/>
<div align="center">
<img src="https://i.ibb.co/0ydcG4gS/17625d0b-60ae-48fa-a907-7fecb11ecacc-1.png" alt="Logo" width="500" height="500">
<h3 align="center">OpenAtlas - Windows</h3>
<p align="center">
"Digital clocks shouldn't be 2 grand" -me
<br/>
<br/>
<a href="https://github.com/kernelpanicz/OpenAtlas/wiki"><strong>Explore the docs »</strong></a>
<br/>
<br/>
<a href="https://github.com/kernelpanicz/OpenAtlas/issues/new?labels=bug">Report Bug</a>

</p>
</div>

## About The Project

![Product Screenshot](docs/ipx-clock.png)

The idea for this project came from something I see every day at school: the digital clocks in the hallways. I've always been curious about how they work.

OpenAtlas runs the actual AtlasIED IPX firmware (version 1.8.2.0) and the actual MandarkLCD app in QEMU on Windows. The display viewer shows the real IPX LCD output: the welcome banner, the clock, the date, and the seconds. The emulator starts with a black screen. It stays black until the welcome banner and audio start.

### Built With

- [Python](https://www.python.org/)
- [Git Bash](https://www.gnu.org/software/bash/)
- [QEMU](https://www.qemu.org/) (downloaded on first run)
- [7-Zip](https://www.7-zip.org/)

### Prerequisites

- Windows 10 or 11 (64-bit)
- [Python 3.12](https://www.python.org/downloads/release/python-3122/) from python.org (the installer includes tkinter)
- [Git for Windows](https://git-scm.com/install/windows) (use Git Bash)
- [7-Zip](https://www.7-zip.org/) with `7z` in `PATH`
- Internet access for the first run (it downloads QEMU and the Debian packages)

Git Bash includes `curl`, `tar`, `cygpath`, and `powershell.exe`.

### Installation

1. Install the prerequisites.

2. Clone the repo:
   ```sh
   git clone https://github.com/kernelpanicz/OpenAtlas.git
   cd OpenAtlas
   ```

3. Install the Python viewer dependency:
   ```sh
   python -m pip install -r requirements.txt
   ```

4. Run the emulator in Git Bash:
   ```sh
   bash emulator/run.sh
   ```

   The first run downloads QEMU for Windows and the Debian armel packages. They stay in the cache at `/tmp/ipxemu` (`%LOCALAPPDATA%\Temp\ipxemu` on Windows). Later runs reuse the cache. The emulator uses the included unpacked AtlasIED firmware files.

   Keep the terminal open. The viewer window `AtlasIED IPX LCD` opens on the host. It stays black for about 20 to 30 seconds, then the welcome banner and clock appear. Press `Ctrl+C` in Git Bash to stop the emulator.

5. Open the WebUI in a browser: [http://127.0.0.1:8080/](http://127.0.0.1:8080/)

6. Change settings in the WebUI. For example, open Administration -> Time to set the time zone.

### WebUI Add-on Cards (Playable Devices)

The emulator injects extra cards into the stock IPX Angular pages. The device WebUI is still the real firmware UI. Each card has a header, grouped sections, and consistent fields and buttons.

- **Status**: live device overview tiles, display banner, service tests (audio/display), and device actions (save, reboot, refresh).
- **Services**: InformaCast card with registration status, service switches, server URLs, registration and timing, a collapsible advanced section (RTP/audio/logger/flasher), and save/reload/refresh.
- **Hardware**: current device info, model selector with runtime model apply, and audio, display, microphone, relay, and sensor tests. The default emulated model is `IP-SDMF`.
- **Network**: interface status tiles, ping, DNS lookup, and refresh.
- **Administration**: backup and config summary, plus save and reboot.

The startup banner scrolls at a 50 fps target. The emulated CPU saturates at 60 fps under QEMU TCG.

Default ports: WebUI `8080`, API `7436`, updater `1764`, speaker control `8088`, audio `1777`, display viewer `1779`, and optional VNC `5900`. Set `IPX_HTTP_PORT`, `IPX_API_PORT`, `IPX_UPDATER_PORT`, `IPX_SPEAKER_PORT`, `IPX_AUDIO_PORT`, `IPX_VIEWER_PORT`, or `IPX_VNC_PORT` to change a port. Set `IPX_EMU_WORK` to change the cache folder. Set `IPX_EMU_VIEWER=0` to skip the viewer window, or `IPX_EMU_VNC=1` to start the slower VNC server.

### InformaCast Server (Python GUI)

`emulator/informacast_server.py` is a small InformaCast server with a custom tkinter GUI. It handles IPX speaker registration, speaker config files, heartbeat passwords, text banners, text to speech (TTS), text + audio broadcasts, and G.711 u-law RTP multicast audio.

1. Start the server in a Git Bash window:
   ```sh
   python emulator/informacast_server.py
   ```

   The GUI opens on `127.0.0.1:8081` (`--port` changes the port, `--headless` runs without the GUI).

2. Start the emulator in a second Git Bash window:
   ```sh
   bash emulator/run.sh
   ```

   The emulator config already points InformaCast at `http://10.0.2.2:8081`. After the boot banner (about 20 to 30 seconds), the emulated speaker registers and appears in the **Speaker Registry** list.

   If the emulator was already running before the server started, restart the emulator so it registers. You can also check **Services -> InformaCast** in the WebUI: InformaCast must be enabled and the static server URL must be `http://10.0.2.2:8081`.

3. Use the GUI:
   - **Start Broadcast** sends a test tone (100-8000 Hz), a WAV file, or **Text to speech** to selected speakers, or to all registered speakers when none are selected. **Stop Broadcast** ends the stream.
   - **Text to speech** uses Windows PowerShell (`emulator/tts.ps1`, SAPI voices such as Microsoft David and Zira). Choose the voice and rate (-10 to 10). On non-Windows systems the server falls back to `espeak-ng` / `espeak` if installed.
   - **Text + audio**: tick **Show text banner with audio** and type banner text. The banner scrolls on the IPX LCD while the audio plays. If the banner field is empty during a TTS broadcast, the TTS text is used for the banner.
   - **Send Test Banner** scrolls short text on the IPX LCD without audio.
   - Multicast group, RTP port, volume, priority, TTL, and **Loop WAV / TTS** are configurable. Default stream is `239.0.1.2:20502`. Tones run continuously until **Stop Broadcast**.
   - For emulated speakers (registered from `127.0.0.1` / `10.0.2.x`), the server also plays the broadcast audio on the host PC: looped tone, WAV, or TTS. This is the **PC audio monitor** shown in the broadcast status, because the emulated IPX has no DSP audio path.

For real IPX hardware, run the server with `--bind 0.0.0.0 --port 8081` and set the speaker's InformaCast static server URL to `http://<PC-IP>:8081`. The server sends commands to the speaker IP and registered control port (8080) automatically. For the emulator it uses `127.0.0.1:8088`, which `emulator/run.sh` forwards to the guest speaker control port.

Note: in the emulator, registration, broadcast start/stop, text banners, and text + audio work end to end. The emulator preload shim (`emulator/libs/libshm.so.1`, built from `emulator/shims/shm_shim.c` with `emulator/shims/shm.map`) accepts the speaker's RTP start/stop calls so the firmware command succeeds; real multicast RTP is still sent for real IPX hardware. For the emulator, audio is heard through the host PC audio monitor.

### Play an MP3 Announcement (Optional)

With the emulator running, open a second Git Bash window:
```sh
python emulator/announce.py path/to/file.mp3
```

This tool needs `ffmpeg` in `PATH`. It converts the MP3 to WAV, uploads it to the emulator, and plays it through the host speakers.

### Firmware Notice

This repository includes the unpacked official AtlasIED IPX Firmware Release 1.8.2.0 files in `AtlasIED/`, `boot/`, `etc/`, `lib/`, `mnt/`, and `usr/`. `emulator/run.sh` uses these files. If the unpacked tree is missing, it downloads the official release archive from AtlasIED. AtlasIED firmware and trademarks belong to AtlasIED. This project is not affiliated with AtlasIED.

## Roadmap

- [x] Remove hold time
- [x] Add features to the web ui

## Contributing

Contributions are what make the open source community such an amazing place to learn, inspire, and create. Any contributions you make are **greatly appreciated**.

If you have a suggestion that would make this better, please fork the repo and create a pull request. Don't forget to give the project a star! Thanks again!

1. Fork the Project
2. Create your Feature Branch (`git checkout -b feature/AmazingFeature`)
3. Commit your Changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the Branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## Contact

kernel </3 - Discord

u/FitConcept4647 - Reddit

## Acknowledgments

- [makeread.me](https://github.com/ShaanCoding/ReadME-Generator)
- [AtlasIED Firmware](https://www.atlasied.com/ipx_firmware)
