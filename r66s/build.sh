#!/bin/bash
set -eo pipefail
cd /home/build/immortalwrt
sed -e 's/^CONFIG_TARGET_ROOTFS_PARTSIZE=.*/CONFIG_TARGET_ROOTFS_PARTSIZE=2048/' \
    -e 's/^CONFIG_TARGET_KERNEL_PARTSIZE=.*/CONFIG_TARGET_KERNEL_PARTSIZE=16/' /tmp/base.config > .config
mkdir -p extra-packages files
git init -q /tmp/addons
git -C /tmp/addons fetch --depth=1 https://github.com/wukongdaily/apk.git 3afe3eff1c59757d41df99496ec808a86518ce25
git -C /tmp/addons checkout FETCH_HEAD -- run/arm64
cp /tmp/addons/run/arm64/{25-mosdns*,25_PassWall*,luci-app-store*}.run extra-packages/
sh -e /helpers/apk-prepare-packages.sh
apk=luci-app-openclash-0.48.002.apk
curl -fsSL "https://github.com/vernesong/OpenClash/releases/download/v0.48.002/$apk" -o "packages/$apk"
echo "f7ebbd43f9be15c5e6df26e5d0c03d50d0bb8f7fa4cc0d2c2bf048b08c0b155b  packages/$apk" | sha256sum -c -
make image PROFILE=lunzn_fastrhino-r66s ROOTFS_PARTSIZE=2048 \
  PACKAGES="$(paste -sd ' ' /r66s/packages.txt)" FILES="$PWD/files"

# Check target files independently of the build host's init script warnings.
root=(build_dir/target-*/root-rockchip)
test "${#root[@]}" = 1
for file in www/luci-static/resources/view/argon-config.js usr/sbin/nft \
  usr/share/openclash/log.sh usr/share/openclash/openclash_etag.sh \
  lib/functions/network.sh sbin/uci; do
  test -s "${root[0]}/$file" || { echo "Missing target file $file"; exit 1; }
done
