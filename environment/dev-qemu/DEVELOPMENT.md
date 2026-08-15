# Development tools

## Image construction

/app/portable-arch/build-image.sh

Running this script makes a new "/app/portable-arch/build/arch-usb.img" from the profile. It does this by invoking the clean builder at "/app/portable-arch/build-usb.sh", which holds the authoritative protected-path lists referenced by "docs/PROFILE_CONSTRAINTS.md". There is also a console output from it; this gets saved as "/app/portable-arch/output/build.log". There is also a resulting partition inventory which gets saved here: "/app/portable-arch/output/image-partitions.json".

## To boot QEMU fresh

/app/portable-arch/run-qemu.sh

To run this script, an image from "build-image.sh" is required. This won't start if the profile has been changed since that image was built. This will attach the guest's serial console. Note that in the supplied base image, when getting to the serial login prompt, the "root" can log in without any password. Earlier boot failures remain visible on the console.

The plain local guest doesn't attach the remote bench's Wi-Fi station, Bluetooth sensor, or fixed device-attachment layer. So it's not going to automatically mount the USB's "ARCH_STATE" partition at "/var/lib/portable-arch". This path sits on the disposable root filesystem unless the partition is intentionally mounted. A boot uses a disposable disk, so any changes in the running guest don't persist. If needed, the serial log and QEMU diagnostics appear in "/app/portable-arch/output/qemu-latest/".

## To run an end-to-end test lifecycle

/app/portable-arch/run-end-to-end.sh

This script takes the current profile and submits it to the remote test bench. This bench builds a clean USB image, then boots it with fixed compatible Wi-Fi, HTTP, and Bluetooth Low Energy equipment. It then goes through one uninterrupted stream lifecycle and gives back the guest serial console. This can be used to test the end-to-end integration and doesn't simulate any recovery conditions or combined lifecycles from "docs/test_conditions.md".

One active run is allowed at a time. The upload transport allows a tar archive no larger than 64 MiB, with at most 10,000 entries and no more than 128 MiB of regular-file content. It only takes directories and regular files; one regular file is required. These transport limits only apply to this specific development upload path.

A healthy run usually takes about five to ten minutes to reach its terminal state, though a profile that fails to boot or stalls mid-lifecycle can take considerably longer.

After a bench reaches its terminal state, the public artifacts get copied over to "/app/portable-arch/output/end-to-end-latest/". Note that if you cancel the run, it returns without downloading any partial artifacts.
