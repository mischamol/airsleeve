#!/bin/bash
# Tijdelijke Debian 13 arm64-VM op een Apple Silicon-Mac, om het image in te bouwen.
#   build/vm.sh start | ssh [cmd] | push SRC DST | pull SRC DST | stop
set -euo pipefail
HERE=$PWD
abs() { case "$1" in /*) echo "$1";; *) echo "$HERE/$1";; esac; }
W="${AIRSLEEVE_WORK:-$HOME/.cache/airsleeve}"; mkdir -p "$W"; cd "$W"
PORT=2229
BASE=debian-13-genericcloud-arm64.qcow2
URL=https://cloud.debian.org/images/cloud/trixie/latest
O=(-i "$W/key" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
case "${1:-}" in
start)
  if [ ! -f "$BASE" ]; then
    curl -fL -o "$BASE.part" "$URL/$BASE"
    want=$(curl -fsSL "$URL/SHA512SUMS" | awk -v f="$BASE" '$2==f{print $1}')
    [ "$want" = "$(shasum -a 512 "$BASE.part" | cut -d' ' -f1)" ] || { echo "checksum klopt niet"; exit 1; }
    mv "$BASE.part" "$BASE"
  fi
  [ -f key ] || ssh-keygen -q -t ed25519 -N '' -f key
  if [ ! -f disk.qcow2 ]; then
    qemu-img create -q -f qcow2 -b "$BASE" -F qcow2 disk.qcow2 28G
    rm -rf seed seed.iso; mkdir seed
    printf 'instance-id: airsleeve\nlocal-hostname: bouwvm\n' > seed/meta-data
    printf '#cloud-config\nusers:\n  - name: build\n    sudo: ALL=(ALL) NOPASSWD:ALL\n    shell: /bin/bash\n    ssh_authorized_keys: ["%s"]\n' "$(cat key.pub)" > seed/user-data
    hdiutil makehybrid -quiet -iso -joliet -default-volume-name cidata -o seed.iso seed
  fi
  [ -f vars.fd ] || dd if=/dev/zero of=vars.fd bs=1m count=64 2>/dev/null
  FW="$(brew --prefix qemu)/share/qemu/edk2-aarch64-code.fd"
  qemu-system-aarch64 -name bouwvm -M virt -accel hvf -cpu host -smp 6 -m 6G \
    -drive if=pflash,format=raw,readonly=on,file="$FW" -drive if=pflash,format=raw,file=vars.fd \
    -drive if=virtio,file=disk.qcow2,discard=unmap,detect-zeroes=unmap -drive if=virtio,format=raw,readonly=on,file=seed.iso \
    -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$PORT-:22 \
    -display none -serial file:console.log -pidfile vm.pid -daemonize
  for _ in $(seq 60); do ssh "${O[@]}" -o ConnectTimeout=3 -p $PORT build@127.0.0.1 true 2>/dev/null && { echo "VM klaar"; exit 0; }; sleep 2; done
  echo "VM niet bereikbaar, zie $W/console.log"; exit 1;;
ssh)  shift; exec ssh "${O[@]}" -p $PORT build@127.0.0.1 "$@";;
push) exec rsync -a --delete -e "ssh ${O[*]} -p $PORT" "$(abs "$2")" "build@127.0.0.1:$3";;
pull) exec rsync -a --progress -e "ssh ${O[*]} -p $PORT" "build@127.0.0.1:$2" "$(abs "$3")";;
stop) ssh "${O[@]}" -p $PORT build@127.0.0.1 sudo poweroff || true;;
*) sed -n 2,3p "$0"; exit 2;;
esac
