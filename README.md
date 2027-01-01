<p align="center"><img src="docs/logo.svg" width="180" alt="AirSleeve logo: a record sliding into its sleeve"></p>

# AirSleeve

A minimal image that turns a Raspberry Pi 4 or 5 into a music player for AirPlay 2, internet radio and your own files on a USB disk or NAS. Everything plays through [shairport-sync](https://github.com/mikebrady/shairport-sync) 5.9, with the same convolution and loudness. You control it in the browser or on a touchscreen, and it supports audio HATs. It is based on Raspberry Pi OS Lite (Debian 13, 64-bit).

> **Tested on.** AirPlay, radio, music files and the local screen are in use on a Raspberry Pi 4 with an Audiophonics Digipi+ Pro. Raspberry Pi 5, other HATs and Wi-Fi have not been tested on real hardware yet.

<p>
  <img src="docs/player.png" width="24%" alt="Player with album art, controls, volume and audio quality">
  <img src="docs/music.png" width="24%" alt="Radio page with the logos of the stations">
  <img src="docs/sound.png" width="24%" alt="Sound page with convolution settings">
  <img src="docs/settings.png" width="24%" alt="Settings page">
</p>

On a local screen, such as the Raspberry Pi Touch Display 2:

<img src="docs/screen.jpg" width="75%" alt="Player on a landscape touchscreen">

Rotation, scale, brightness and when the screen turns off are under **Settings > Display**. There you also set after how many seconds without a touch or key the screen returns to the player while something plays (10 by default, 0 is never). Turn on **Also on other screens** to do the same on phones and computers.

## Installing

You need Raspberry Pi Imager 2.x and an SD card of at least 8 GB.

1. Download `airsleeve.rpi-imager-manifest` from the [releases page](https://github.com/mischamol/airsleeve/releases) and double-click it. Imager opens with "AirSleeve" in the list and downloads the image itself.
2. Choose your Pi and SD card, and fill in your **Wi-Fi, country, user and SSH** settings. Without this step, only a network cable works and you cannot log in.
3. Start the Pi. After a minute or two, the GUI is at `http://airsleeve.local`, or at the hostname you chose in Imager.

Do not open the image through "Use custom": Imager then offers no settings.

## Setting up a HAT

Open **Settings > Output**. HATs with an EEPROM are detected automatically. If yours is not, choose its type from the list, save and restart. Check left and right with the test tones, and start with a low amplifier volume.

For DACs with their own volume control (such as the PCM51xx), you can set the volume control to **Hardware**. Loudness only works with **Software**. This is a limitation of shairport-sync, and the GUI prevents the combination.

## Radio and music files

Radio and files each have their own tab. The sound goes through shairport-sync, so volume, convolution and loudness work as they do with AirPlay. If someone starts AirPlay, it takes over and your music pauses.

With stereo output, AirSleeve only accepts stereo over AirPlay, so the sender mixes surround sound down itself. shairport-sync would make it 7 to 10 dB quieter.

**Radio.** Press **Find a station** to search the public list of [radio-browser.info](https://www.radio-browser.info), and the star to keep a station. Under **Add by address** you can enter the address of a stream or playlist yourself.

Your stations show as a grid of logos. Press **Edit** to drag them into another order. Choose a station while editing to change its name or logo, or to remove it. A logo can be a picture from your phone or computer, or the address of one.

The player shows the artist, title and cover of the current song, if the station sends them. If it sends no cover, AirSleeve looks up the artist and title in the iTunes Store. You can turn this off under **Settings > Radio and files**; you then see the logo of the station.

**USB.** Connect a USB disk (FAT, exFAT, NTFS or ext4) and it appears by itself. It is mounted read-only, so you can unplug it at any time.

**NAS or computer.** Fill in the server, share and login under **Settings > Radio and files**. This uses Windows file sharing (SMB), read-only.

<p>
  <img src="docs/files.png" width="24%" alt="All albums on the disks and network share">
  <img src="docs/album.png" width="24%" alt="An album with its cover and songs">
</p>

The **Files** tab shows the albums of all your disks and your share together, sorted by artist. Every folder with music is an album, however deep it is; the folder above it is taken as the artist, as in `Artist/Album`. A disk or share is scanned in the background the first time you connect it. AirSleeve remembers the albums and covers, also when you take the disk out or restart. After you add or change music, press **Scan for changes** under **Settings > Radio and files**; covers are only read again for folders that changed.

The search field finds artists, albums and songs, with or without accents. Songs are found by their file name, and by the artist and album of their folder. Choosing a song plays the rest of its album after it. On the local screen, an on-screen keyboard appears when you touch a text field.

To use your own cover, open the album on a computer or phone and press **Choose a cover**. It is kept on the SD card, because disks and shares are read-only, and it stays after a new scan. **Remove my cover** brings back the cover from the files.

The cover is `cover`, `folder`, `front` or `albumart` (JPEG or PNG) in the folder, or the one inside the first song. Choose an album to see its songs. Choosing a song plays the rest of the album after it. Under **Settings > Radio and files** you can also browse the folders of a disk or share; in a folder that contains other folders, **Play all** and **Shuffle** play everything below it. MP3, AAC, ALAC, FLAC, Ogg, Opus, WAV, AIFF, WMA, APE, WavPack and DSD are supported.

Everything is converted to 44.1 kHz and 16 bit, which is what classic AirPlay carries. Files with a higher resolution do play, but not at that resolution.

## Audio quality in the player

The player shows the format of what is playing:

- **Files and radio:** the bitrate, or **Lossless** with the resolution of the source. Some stations do not give a bitrate.
- **AirPlay:** what your phone or computer sends. ALAC is shown as **Lossless**. For AAC, shairport-sync measures the bitrate, which appears after about ten seconds. The original quality at the streaming service is not known.

## Convolution

Upload an impulse response (WAV, FLAC or AIFF) in the **Sound** tab. Its sample rate must match that of the output. AirPlay uses 44.1 and 48 kHz, so upload a file for each, or fix the output at one sample rate. Then choose a filter from the menu for each sample rate.

Only one filter works at a time: the one for the sample rate that is playing. For a separate correction of left and right, use one stereo file. To combine corrections, merge them into one file first, for example in REW.

AirSleeve measures each filter when you upload it, and sets two things from the filter in use:
- **Filter length:** the part of the file that matters.
- **Latency offset:** the time from the start of the file to its highest peak. A linear-phase filter has that peak halfway, which delays the sound by that much. Playback then starts that much earlier, so the sound stays in time with video and other speakers. This takes effect after a restart of AirPlay, which AirSleeve asks for.

You can change both for each filter with the pencil next to it in the menu, and go back with **Automatic**. The offset under **Settings > AirPlay** is added to it; use that one for a slow amplifier, for example. shairport-sync has one offset for all sample rates, so if your 44.1 and 48 kHz filters differ, that of the 44.1 kHz filter is used.

## How the sound travels

<img src="docs/architecture.svg" width="680" alt="Radio and your own files go through FFmpeg and raop.py to shairport-sync, and AirPlay 1 and 2 devices go there directly. In shairport-sync, all sound is resampled when needed, then goes through convolution, loudness and volume to the HAT or DAC.">

- Sources are never mixed. If someone starts AirPlay, your radio or file pauses.
- `raop.py` is part of AirSleeve. It sends radio and files to shairport-sync on the same Raspberry Pi, as an AirPlay device would.
- Resampling comes before convolution, so a filter must match the sample rate of the output, not that of the source.
- With hardware volume, the DAC sets the volume and loudness does not work.

Not shown, because no sound passes through them: the web interface, and nqptp, which keeps the clocks in sync for AirPlay 2.

## Updating

Go to **Settings > Updates** and press **Check for updates**, then the update button. Only the parts with a new version are updated, in this order, with a progress bar and the last lines of output:

1. **Raspberry Pi OS**: all system packages, as `apt update && apt upgrade` does.
2. **AirSleeve**: the latest version from this repository. Your settings are kept.
3. **shairport-sync**: the latest releases of shairport-sync and nqptp, built from source on the Raspberry Pi. This can take a long time and needs 3 GB of free space. Compilers and sources are removed afterwards.

Music keeps playing during the update. Nothing restarts until you agree to it. If a new shairport-sync does not start, the previous one is restored. If one step fails, the others still run.

You can also update AirSleeve by hand. Log in over SSH and run the commands below. This restarts AirPlay and the local screen.

```bash
curl -L https://github.com/mischamol/airsleeve/archive/refs/tags/v1.0.2.tar.gz | tar xz
sudo airsleeve-1.0.2/install.sh
```

## Backup

**Settings > Backup** downloads one file with your settings, HAT, radio stations and their order, logos, your own covers and convolution filters. On the same page you can restore it, for example on a new SD card. Settings and stations are then replaced; covers, logos and filters are added to the ones you have.

Not included: passwords, Wi-Fi, the hostname, the DAC levels and your music. The album list is rebuilt by scanning.

## SD card writes

- Logs are kept in RAM. The system log, which AirPlay, radio and the GUI write to, is gone after a restart. Other files in `/var/log` are written to the card once a day and at shutdown (log2ram).
- `/tmp`, `/var/tmp`, album art, the browser and the generated shairport-sync configuration are kept in RAM. Swap uses zram.
- Cron is off, because its standard jobs do nothing here; systemd timers do that work. To use cron yourself, run `sudo systemctl unmask cron && sudo systemctl enable --now cron`. An update leaves it on once you have added a job.
- Automatic apt jobs are off, so **you install security updates yourself** under **Settings > Updates**.
- Settings, radio stations and their logos, and your own covers are only written when you change something. Music is never copied to the card.
- The list of albums and a small copy of each cover (about 20 kB) are written when a scan finds something new.
- Updates are the exception: building shairport-sync temporarily writes about 1 GB to the card.

The system is writable, so use **Shutdown** in the GUI rather than pulling the plug.

## Security

The GUI has no password. Anyone on your network can control the player, change settings and turn it off. Never expose port 80 to the internet.

The login for your NAS is stored on the SD card, readable only by root, and is never sent back to the browser. Use an account with read-only access to your music. Searching for radio stations contacts radio-browser.info; playing one contacts that station, and the server it gets its covers from. Looking up covers sends the artist and title to Apple.

Requests from other websites are refused, and the web server runs without root privileges. The shairport-sync options that run your own programs are deliberately left out of the GUI.

## Building it yourself

This works on an Apple Silicon Mac with QEMU (`brew install qemu`). Versions are set in `build/versions.env`.

```bash
build/vm.sh start
build/vm.sh push ./ src/
build/vm.sh ssh 'sudo apt-get update && sudo apt-get install -y git rsync xz-utils parted zerofree e2fsprogs systemd-container curl'
build/vm.sh ssh '. src/build/versions.env; curl -L $RPIOS_URL | xz -d > base.img && sudo src/build/build-image.sh base.img out && sudo xz -T0 out/airsleeve-$IMAGE_VERSION.img'
build/vm.sh pull out/airsleeve-1.0.2.img.xz image/
build/vm.sh stop
```

Then create a local Imager manifest:

```bash
python3 build/make-manifest.py image/airsleeve-1.0.2.img.xz
```

If you change the logo, run `build/make-icons.py` on an AirSleeve system to regenerate the bookmark icons and the startup screen.

If you change `SHAIRPORT_TAG`, first delete `out/airplay-bins.tar` in the VM.

## Layout

| Path | Contents |
| --- | --- |
| `rootfs/usr/lib/airsleeve/common.py` | Settings schema, checks and shairport-sync configuration generator |
| `rootfs/usr/lib/airsleeve/server.py` | Web API and D-Bus link to shairport-sync |
| `rootfs/usr/lib/airsleeve/helper` | The only part of the GUI that runs as root, with a fixed set of commands |
| `rootfs/usr/lib/airsleeve/media.py` | Plays radio and files, as a separate service |
| `rootfs/usr/lib/airsleeve/backup.py` | Makes and checks the backup file |
| `rootfs/usr/lib/airsleeve/scan.py` | Finds and remembers albums and covers, as a separate process |
| `rootfs/usr/lib/airsleeve/raop.py` | AirPlay sender that brings this sound to shairport-sync |
| `rootfs/usr/lib/airsleeve/usb` | Mounts USB disks read-only |
| `rootfs/usr/lib/airsleeve/update` | Updates Raspberry Pi OS, AirSleeve and shairport-sync |
| `rootfs/usr/lib/airsleeve/build-shairport` | Builds the latest shairport-sync |
| `rootfs/usr/lib/airsleeve/kiosk` | Local screen (labwc and Chromium) |
| `rootfs/usr/lib/airsleeve/splash.py` | Logo during startup and shutdown |
| `rootfs/usr/lib/airsleeve/cover.py` | Keeps that logo on top until the browser is ready |
| `rootfs/usr/lib/airsleeve/hats.json` | HAT list |
| `rootfs/usr/lib/airsleeve/web/` | Interface |
| `docs/` | Screenshots |
| `build/` | Build and test scripts |
| `install.sh` | Updates AirSleeve on an existing installation |
| `LICENSE` | MIT license |
| `tests/` | Tests for the settings logic, mixer detection, radio and files, and the startup screen |

## Software used

AirSleeve includes [shairport-sync](https://github.com/mikebrady/shairport-sync) and [nqptp](https://github.com/mikebrady/nqptp) by Mike Brady, [log2ram](https://github.com/azlux/log2ram) by azlux, Raspberry Pi OS, [labwc](https://github.com/labwc/labwc) and Chromium, each under its own license. The web interface uses [aiohttp](https://github.com/aio-libs/aiohttp), [dbus-fast](https://github.com/Bluetooth-Devices/dbus-fast) and the [Inter](https://rsms.me/inter/) font.

Radio and files are decoded with [FFmpeg](https://ffmpeg.org). They then go to shairport-sync over AirPlay 1, on the device itself. No separate program is used for that: the sender is part of AirSleeve, in `raop.py`.

Stations come from [radio-browser.info](https://www.radio-browser.info). The HAT list is partly based on the one from [moOde](https://github.com/moode-player/moode).

## License

AirSleeve itself is available under the [MIT license](LICENSE). The image also contains the software above, and many packages from Raspberry Pi OS and Debian. Those keep their own licenses; for the packages, you find them on the Raspberry Pi in `/usr/share/doc`.

The names and overlays in the HAT list (`hats.json`) come partly from moOde, which is available under GPL-3.0.

AirPlay is a trademark of Apple Inc. This project is not affiliated with Apple.
