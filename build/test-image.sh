#!/bin/bash
# Maakt van het image een variant die in QEMU start: gewone Debian-kernel erbij, verder ongewijzigd.
#   test-image.sh IMAGE.img UITVOERMAP   (als root in de bouw-VM; vereist linux-image-arm64)
set -euo pipefail
K=$(ls /lib/modules | grep -v cloud | sort -V | tail -1); T=$2/test.img; M=/mnt/pi-test
cp --sparse=always "$1" "$T"; truncate -s +600M "$T"; parted -s "$T" resizepart 2 100%
L=$(losetup -fP --show "$T"); trap 'umount $M 2>/dev/null; losetup -d $L' EXIT
e2fsck -fp "${L}p2" >/dev/null || true; resize2fs "${L}p2" >/dev/null 2>&1; mkdir -p $M; mount "${L}p2" $M
cp -a "/lib/modules/$K" $M/lib/modules/
printf 'snd-aloop\nsnd-dummy\n' > $M/etc/modules-load.d/test.conf
install -d -m700 $M/root/.ssh; cp /home/build/.ssh/authorized_keys $M/root/.ssh/
mkdir -p $M/etc/systemd/system/multi-user.target.wants
ln -sf /usr/lib/systemd/system/ssh.service $M/etc/systemd/system/multi-user.target.wants/ssh.service
# Initramfs maken met de scripts van Pi OS zelf, zodat ook het vergroten van de partitie getest wordt
cp -a $M/etc/initramfs-tools $M/root/it; printf 'virtio_pci\nvirtio_blk\next4\n' >> $M/root/it/modules; sed -i 's/^MODULES=.*/MODULES=most/' $M/root/it/initramfs.conf; rm -f $M/root/it/conf.d/*; cp "/boot/config-$K" $M/boot/
systemd-nspawn -q -D $M mkinitramfs -d /root/it -o /root/initrd "$K" 2>&1 | grep -v "missing firmware" || true
mv $M/root/initrd "$2/initrd"; rm -rf $M/root/it $M/boot/config-$K
cp "/boot/vmlinuz-$K" "$2/vmlinuz"; chmod 644 "$2/vmlinuz" "$2/initrd"
# Zoals Raspberry Pi Imager 2.x het doet (cloudinit-rpi): gebruiker, SSH en hostnaam
mount "${L}p1" $M/boot/firmware
cat > $M/boot/firmware/user-data <<U
#cloud-config
hostname: keuken
manage_etc_hosts: true
timezone: Europe/Amsterdam
users:
  - name: tester
    groups: users,adm,sudo,audio,video,netdev
    shell: /bin/bash
    lock_passwd: true
    sudo: ALL=(ALL) NOPASSWD:ALL
    ssh_authorized_keys: ["$(head -1 /home/build/.ssh/authorized_keys)"]
enable_ssh: true
U
umount $M/boot/firmware
