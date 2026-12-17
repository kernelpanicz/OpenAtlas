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

The emulator injects extra cards into the stock IPX Angular pages. The device WebUI is still the real firmware UI.

- **Status**: live device overview and quick controls (scroll banner test, test audio/display, save, reboot).
- **Services**: full InformaCast card with server URLs, timing, priority, gain, advanced RTP/audio/logger/flasher options, save, and registration status.
- **Hardware**: model selector with runtime model apply plus audio, display, microphone, relay, and sensor tests. The default emulated model is `IP-SDMF`.
- **Network**: interface counters, ping, and DNS lookup.
- **Administration**: configuration backup download, config summary, save, and reboot.

The startup banner scrolls at a 50 fps target. The emulated CPU saturates at 60 fps under QEMU TCG.

Default ports: WebUI `8080`, API `7436`, updater `1764`, audio `1777`, display viewer `1779`, and optional VNC `5900`. Set `IPX_HTTP_PORT`, `IPX_API_PORT`, `IPX_UPDATER_PORT`, `IPX_AUDIO_PORT`, `IPX_VIEWER_PORT`, or `IPX_VNC_PORT` to change a port. Set `IPX_EMU_WORK` to change the cache folder. Set `IPX_EMU_VIEWER=0` to skip the viewer window, or `IPX_EMU_VNC=1` to start the slower VNC server.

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
