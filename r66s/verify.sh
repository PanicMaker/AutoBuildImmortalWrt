#!/bin/sh
set -eu
check() { echo "Test $1"; shift; "$@" || { echo FAILED; exit 1; }; }
check board test "$(cat /tmp/sysinfo/board_name)" = lunzn,fastrhino-r66s
check data grep -q '^/dev/mmcblk0p3 /data ext4 rw' /proc/mounts
check mount-init /etc/init.d/r66-data-mount enabled
check docker-root test "$(docker info --format '{{.DockerRootDir}}')" = /data/docker-native
check native test "$(readlink /proc/$(pidof dockerd)/exe)" = /opt/r66-docker-native/bin/dockerd
check nft docker version --format '{{.Server.Version}}'
nft list table ip docker-bridges >/dev/null
for rule in r66_docker_wan_ifaces r66ts-input r66ts-forward r66_cn6 openclash; do
    nft list table inet fw4 | grep -qi "$rule" || { echo "Missing $rule"; exit 1; }
done
check clash pidof clash_meta
check mosdns pidof mosdns
for dns in 127.0.0.1:5335 127.0.0.1; do
    nslookup example.org "$dns" | grep -q '^Name:'
done
tailscale status --json | grep -q '"BackendState": "Running"'
ip -6 route show default | grep -q default
check key test -s "$(uci get uhttpd.main.key)"
cert=$(uci get uhttpd.main.cert)
check cert test -s "$cert"
name=$(basename "$cert" .pem)
code=$(curl --noproxy '*' --max-time 10 --resolve "$name:23443:127.0.0.1" -sS -o /dev/null -w '%{http_code}' "https://$name:23443/cgi-bin/luci/")
case "$code" in
    200|30[12378]) echo "LuCI $code";;
    403) echo 'TLS OK, HTTP 403. Verify login page from LAN.';;
    *) echo "Unexpected HTTP $code"; exit 1;;
esac
echo 'Local checks complete. Test WAN isolation and remote peers separately.'
