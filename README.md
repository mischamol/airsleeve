# AirSleeve

*A minimal AirPlay 2 player image for Raspberry Pi 4 and 5, with web GUI and touchscreen support. The interface and this guide are in Dutch.*

Minimaal image voor Raspberry Pi 4 en 5: een AirPlay 2-speler (shairport-sync 5.9) met web-GUI, HAT-ondersteuning en weergave op een lokaal touchscreen. Gebaseerd op Raspberry Pi OS Lite (Debian 13, 64-bit).

> **Testversie.** Versie 0.1 is alleen in een virtuele machine getest, nog niet op een echte Raspberry Pi met HAT, Touch Display 2, wifi of AirPlay 2 vanaf een Apple-apparaat.

## Installeren

Je hebt Raspberry Pi Imager 2.x en een SD-kaart van minimaal 8 GB nodig.

1. Download `airsleeve.rpi-imager-manifest` bij de [releases](https://github.com/mischamol/airsleeve/releases) en dubbelklik erop. Imager opent met "AirSleeve" in de lijst en haalt het image zelf op.
2. Kies je Pi en SD-kaart en vul bij de aanpassingen je **wifi, landcode, gebruiker en SSH** in. Zonder deze stap werkt alleen een netwerkkabel en kun je niet inloggen.
3. Start de Pi. Na één à twee minuten staat de GUI op `http://airsleeve.local`, of op de hostnaam die je in Imager koos.

Open het image niet via "Use custom": Imager biedt dan geen aanpassingen aan. Voor een zelfgebouwd image maak je een lokaal manifest:

```bash
python3 build/make-manifest.py image/airsleeve-0.1.img.xz
```

## HAT instellen

Ga naar **Uitgang**. HATs met een EEPROM worden vanzelf herkend. Staat je HAT er niet bij, kies dan het type in de lijst, sla op en herstart. Controleer links en rechts met de testtonen; begin met een laag versterkervolume.

Voor DACs met een eigen volumeregelaar (PCM51xx en dergelijke) kun je bij Volume kiezen voor **Hardware**. Loudness werkt alleen met **Software**; dat is een beperking van shairport-sync en de GUI bewaakt het.

## Convolutie

Upload bij **Klank** een impulsrespons (WAV, FLAC of AIFF). De samplerate moet gelijk zijn aan die van de uitgang. AirPlay gebruikt 44,1 en 48 kHz: upload voor elk een bestand, of zet de uitgang vast op één samplerate.

## Schrijfacties

- Logs staan in RAM (log2ram) en gaan één keer per dag en bij afsluiten naar de kaart.
- `/tmp`, `/var/tmp`, albumhoezen, de browser en de gemaakte shairport-configuratie staan in RAM; swap is zram.
- Automatische apt-taken staan uit. **Beveiligingsupdates installeer je dus zelf**, via SSH: `sudo apt update && sudo apt upgrade`. shairport-sync vernieuw je door een nieuw image te bouwen.
- Instellingen worden alleen geschreven als je iets wijzigt.

Het systeem is beschrijfbaar: schakel het liever uit via de GUI dan de stekker eruit te trekken.

## Beveiliging

De GUI heeft geen wachtwoord: iedereen op je netwerk kan de speler bedienen, instellingen wijzigen en hem uitschakelen. Zet poort 80 nooit open naar internet. Verzoeken vanaf andere websites worden geweigerd, de webserver draait zonder rootrechten, en de opties van shairport-sync om eigen programma's te starten zitten bewust niet in de GUI.

## Zelf bouwen

Op een Apple Silicon-Mac met QEMU (`brew install qemu`). Versies staan in `build/versions.env`.

```bash
build/vm.sh start
build/vm.sh push ./ src/
build/vm.sh ssh 'sudo apt-get update && sudo apt-get install -y git rsync xz-utils parted zerofree e2fsprogs systemd-container curl'
build/vm.sh ssh '. src/build/versions.env; curl -L $RPIOS_URL | xz -d > base.img && sudo src/build/build-image.sh base.img out && sudo xz -T0 out/airsleeve-$IMAGE_VERSION.img'
build/vm.sh pull out/airsleeve-0.1.img.xz image/
build/vm.sh stop
```

Wijzig je `SHAIRPORT_TAG`, verwijder dan eerst `out/airplay-bins.tar` in de VM.

## Opbouw

| Pad | Inhoud |
| --- | --- |
| `rootfs/usr/lib/airsleeve/common.py` | Instellingenschema, controles en generator van de shairport-configuratie |
| `rootfs/usr/lib/airsleeve/server.py` | Web-API en D-Bus-koppeling met shairport-sync |
| `rootfs/usr/lib/airsleeve/helper` | Het enige rootonderdeel, met vaste opdrachten |
| `rootfs/usr/lib/airsleeve/kiosk` | Lokaal scherm (labwc en Chromium) |
| `rootfs/usr/lib/airsleeve/hats.json` | HAT-lijst |
| `rootfs/usr/lib/airsleeve/web/` | Interface |
| `build/` | Bouw- en testscripts |
| `tests/` | Tests van de instellingenlogica en mixerherkenning |

## Gebruikte software

Onder meer [shairport-sync](https://github.com/mikebrady/shairport-sync) en [nqptp](https://github.com/mikebrady/nqptp) van Mike Brady, [log2ram](https://github.com/azlux/log2ram) van azlux, Raspberry Pi OS, labwc en Chromium, elk onder de eigen licentie. De HAT-lijst is mede gebaseerd op die van [moOde](https://github.com/moode-player/moode).

AirPlay is een merk van Apple Inc. Dit project heeft geen band met Apple.
