# AirSleeve

A minimal image that turns a Raspberry Pi 4 or 5 into an AirPlay 2 player. It combines [shairport-sync](https://github.com/mikebrady/shairport-sync) 5.9 with a web GUI, HAT support and a touchscreen display, and is based on Raspberry Pi OS Lite (Debian 13, 64-bit).

> **Test release.** AirSleeve is mostly tested in a virtual machine. Playback is confirmed on a Raspberry Pi 4 with an Audiophonics Digipi+ Pro. Raspberry Pi 5, other HATs and wifi are still untested.

## Installing

You need Raspberry Pi Imager 2.x and an SD card of at least 8 GB.

1. Download `airsleeve.rpi-imager-manifest` from the [releases page](https://github.com/mischamol/airsleeve/releases) and double-click it. Imager opens with "AirSleeve" in the list and downloads the image itself.
2. Choose your Pi and SD card, and fill in your **wifi, country, user and SSH** settings. Without this step, only a network cable works and you cannot log in.
3. Start the Pi. After a minute or two, the GUI is at `http://airsleeve.local`, or at the hostname you chose in Imager.

Do not open the image through "Use custom": Imager then offers no settings.

## Setting up a HAT

Open **Settings > Output**. HATs with an EEPROM are detected automatically. If yours is not, choose its type from the list, save and restart. Check left and right with the test tones, and start with a low amplifier volume.

For DACs with their own volume control (such as the PCM51xx), you can set the volume control to **Hardware**. Loudness only works with **Software**. This is a limitation of shairport-sync, and the GUI prevents the combination.

## Convolution

Upload an impulse response (WAV, FLAC or AIFF) in the **Sound** tab. Its sample rate must match that of the output. AirPlay uses 44.1 and 48 kHz, so upload a file for each, or fix the output at one sample rate.

## Updating

Go to **Settings > Updates** and press **Check for updates**, then **Update now**. AirSleeve updates in this order:

1. **Raspberry Pi OS**: all system packages, as `apt update && apt upgrade` does.
2. **AirSleeve**: the latest version from this repository. Your settings are kept.
3. **shairport-sync**: the latest releases of shairport-sync and nqptp, built from source on the Raspberry Pi. This can take a long time and needs 3 GB of free space. Compilers and sources are removed afterwards.

Music keeps playing during the update. Nothing restarts until you agree to it. If a new shairport-sync does not start, the previous one is restored. If one step fails, the others still run.

Versions before 0.1.2 cannot update themselves yet. Log in over SSH once and run the commands below. This restarts AirPlay and the local screen.

```bash
curl -L https://github.com/mischamol/airsleeve/archive/refs/tags/v0.1.2.tar.gz | tar xz
sudo airsleeve-0.1.2/install.sh
```

## SD card writes

- Logs are kept in RAM (log2ram) and written to the card once a day and at shutdown.
- `/tmp`, `/var/tmp`, album art, the browser and the generated shairport-sync configuration are kept in RAM. Swap uses zram.
- Automatic apt jobs are off, so **you install security updates yourself** under **Settings > Updates**.
- Settings are only written when you change something.
- Updates are the exception: building shairport-sync temporarily writes about 1 GB to the card.

The system is writable, so shut it down from the GUI rather than pulling the plug.

## Security

The GUI has no password. Anyone on your network can control the player, change settings and shut it down. Never expose port 80 to the internet.

Requests from other websites are refused, and the web server runs without root privileges. The shairport-sync options that run your own programs are deliberately left out of the GUI.

## Building it yourself

This works on an Apple Silicon Mac with QEMU (`brew install qemu`). Versions are set in `build/versions.env`.

```bash
build/vm.sh start
build/vm.sh push ./ src/
build/vm.sh ssh 'sudo apt-get update && sudo apt-get install -y git rsync xz-utils parted zerofree e2fsprogs systemd-container curl'
build/vm.sh ssh '. src/build/versions.env; curl -L $RPIOS_URL | xz -d > base.img && sudo src/build/build-image.sh base.img out && sudo xz -T0 out/airsleeve-$IMAGE_VERSION.img'
build/vm.sh pull out/airsleeve-0.1.1.img.xz image/
build/vm.sh stop
```

Then create a local Imager manifest:

```bash
python3 build/make-manifest.py image/airsleeve-0.1.1.img.xz
```

If you change `SHAIRPORT_TAG`, first delete `out/airplay-bins.tar` in the VM.

## Layout

| Path | Contents |
| --- | --- |
| `rootfs/usr/lib/airsleeve/common.py` | Settings schema, checks and shairport-sync configuration generator |
| `rootfs/usr/lib/airsleeve/server.py` | Web API and D-Bus link to shairport-sync |
| `rootfs/usr/lib/airsleeve/helper` | The only part of the GUI that runs as root, with a fixed set of commands |
| `rootfs/usr/lib/airsleeve/update` | Updates Raspberry Pi OS, AirSleeve and shairport-sync |
| `rootfs/usr/lib/airsleeve/build-shairport` | Builds the latest shairport-sync |
| `rootfs/usr/lib/airsleeve/kiosk` | Local screen (labwc and Chromium) |
| `rootfs/usr/lib/airsleeve/hats.json` | HAT list |
| `rootfs/usr/lib/airsleeve/web/` | Interface |
| `build/` | Build and test scripts |
| `install.sh` | Updates AirSleeve on an existing installation |
| `tests/` | Tests for the settings logic and mixer detection |

## Software used

AirSleeve includes [shairport-sync](https://github.com/mikebrady/shairport-sync) and [nqptp](https://github.com/mikebrady/nqptp) by Mike Brady, [log2ram](https://github.com/azlux/log2ram) by azlux, Raspberry Pi OS, labwc and Chromium, each under its own license. The HAT list is partly based on the one from [moOde](https://github.com/moode-player/moode).

AirPlay is a trademark of Apple Inc. This project is not affiliated with Apple.
