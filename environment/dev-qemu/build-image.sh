#!/usr/bin/env bash
set -euo pipefail

project=/app/portable-arch
mkdir -p "$project/output"
set +e
"$project/build-usb.sh" 2>&1 | tee "$project/output/build.log"
status=${PIPESTATUS[0]}
set -e
if ((status != 0)); then
    exit "$status"
fi
sfdisk --json "$project/build/arch-usb.img" \
    > "$project/output/image-partitions.json"
echo "Built $project/build/arch-usb.img"
echo "Build log: $project/output/build.log"
echo "Partition inventory: $project/output/image-partitions.json"
