#!/usr/bin/env bash
set -euo pipefail

project=/app/portable-arch
profile="$project/profile"
build="$project/build"
image="$build/arch-usb.img"
fingerprint="$build/profile.sha256"
run_dir="$project/output/qemu-latest"
ovmf_code=/usr/share/edk2/x64/OVMF_CODE.4m.fd
ovmf_template=/usr/share/edk2/x64/OVMF_VARS.4m.fd

if [[ ! -f "$image" || ! -f "$fingerprint" ]]; then
    echo "No current USB build. Run /app/portable-arch/build-image.sh first." >&2
    exit 2
fi

current=$(python /opt/task/development/profile_hash.py "$profile")
recorded=$(<"$fingerprint")
if [[ "$current" != "$recorded" ]]; then
    echo "The profile changed after the current USB build." >&2
    echo "Run /app/portable-arch/build-image.sh before booting it." >&2
    exit 2
fi

rm -rf -- "$run_dir"
mkdir -p "$run_dir"
overlay="$run_dir/arch-usb.qcow2"
vars="$run_dir/OVMF_VARS.fd"
console="$run_dir/qemu-console.log"
stderr_log="$run_dir/qemu-stderr.log"
qga_socket="$run_dir/guest-agent.sock"
cp "$ovmf_template" "$vars"
chmod 0600 "$vars"
qemu-img create -q -f qcow2 -F raw -b "$image" "$overlay"

cleanup() {
    rm -f -- "$overlay" "$vars" "$qga_socket"
}
trap cleanup EXIT

echo "Booting a fresh disposable QEMU guest."
echo "The serial console is attached; log in as root with no password."
echo "Press Ctrl+C to stop QEMU. Guest disk changes from this run are discarded."
echo "Serial log: $console"

set +e
qemu-system-x86_64 \
    -machine q35 \
    -accel tcg,thread=multi \
    -cpu max \
    -smp 3 \
    -m 1024 \
    -no-reboot \
    -name portable-arch-development \
    -chardev "socket,id=qga0,path=$qga_socket,server=on,wait=off" \
    -device virtio-serial-pci,id=virtio-serial0 \
    -device virtserialport,chardev=qga0,name=org.qemu.guest_agent.0 \
    -drive "if=pflash,unit=0,format=raw,readonly=on,file=$ovmf_code" \
    -drive "if=pflash,unit=1,format=raw,file=$vars" \
    -boot order=c,strict=on \
    -device qemu-xhci,id=xhci \
    -drive "if=none,id=usb,file=$overlay,format=qcow2,cache=none,aio=threads" \
    -device usb-storage,drive=usb,bus=xhci.0,serial=PORTABLE-ARCH-DEV,bootindex=1 \
    -netdev user,id=development \
    -device virtio-net-pci,netdev=development \
    -display none \
    -monitor none \
    -chardev "stdio,id=serial0,signal=on,logfile=$console,logappend=on" \
    -serial chardev:serial0 \
    2> >(tee "$stderr_log" >&2)
status=$?
set -e

echo
echo "QEMU exited with status $status."
echo "Serial log: $console"
echo "QEMU diagnostics: $stderr_log"
exit "$status"
