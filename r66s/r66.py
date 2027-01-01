"""Python 3.11+, OpenSSH. Backups must stay outside the checkout."""
import argparse, copy, io, os, subprocess, tarfile, re
from pathlib import Path
from check import require, digest, table, PARTS, DATA, EMPTY

HERE=Path(__file__).resolve().parent
GUARD=r"""set -eu
test "$(cat /tmp/sysinfo/board_name)" = lunzn,fastrhino-r66s
grep -q '^/dev/mmcblk0p3 /data ext4 rw' /proc/mounts
grep -q "DISTRIB_RELEASE='25\.12\." /etc/openwrt_release
"""
SOURCES={
    'mbr.bin':'dd if=/dev/mmcblk0 bs=512 count=1 2>/dev/null',
    'packages':'apk info','versions':'apk list -I','world':'cat /etc/apk/world',
    'keep':'sysupgrade -l','sysupgrade.tgz':'sysupgrade -b -',
    'live.tar':'cd / && tar cf - etc opt/r66-docker-native usr/share/nftables.d',
    'upper.tar':'cd / && tar cf - overlay/upper',
    'data.tgz':'set -o pipefail; cd / && tar cf - data | gzip -1',
}
OUTPUT=['compact.tgz','extras.tgz','restore.tgz']
def run(host,cmd,**kw):
    require(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9.@_-]*',host),'Invalid host')
    return subprocess.run(['ssh','-T','-oBatchMode=yes','-oConnectTimeout=8',host,cmd],
                          check=True,**kw)

def ssh(host,cmd):
    return run(host,cmd,stdout=subprocess.PIPE).stdout

def send(host,path,action):
    cmd=GUARD+"""umask 077
d=$(mktemp -d /tmp/r66.XXXXXX)
f=$d/payload
trap 'rm -f "$f" "$d/log"; rmdir "$d"' EXIT
cat > "$f"
""" + 'echo "'+digest(path)+'  $f" | sha256sum -c -\n'+action
    with path.open('rb') as f:
        run(host,cmd,stdin=f)

def backup(b,h):
    ssh(h,GUARD+"""running=$(docker ps -q)
test -z "$running"
! grep -q ' /data/' /proc/mounts || exit 1
""")
    b.mkdir(mode=0o700)
    for name,cmd in SOURCES.items():
        print('Saving',name,flush=True)
        with (b/name).open('xb') as f:
            run(h,cmd,stdout=f)
    prepare(b)

def validate(b):
    names=set()
    for line in (b/'SHA256SUMS').read_text().splitlines():
        sha,n=line.split()
        require(n in [*SOURCES,*OUTPUT] and digest(b/n)==sha,'Hash failure '+n)
        names.add(n)
    require(names==set([*SOURCES,*OUTPUT]),'Incomplete manifest')
    require((b/'compact.tgz').stat().st_size<4*1024**2,'Oversize compact archive')
    require(table((b/'mbr.bin').read_bytes())==PARTS+[DATA,EMPTY],'Unexpected layout')
    print('Backup hashes and original layout OK')

def prepare(b):
    require(not (b/'SHA256SUMS').exists(),'Use a fresh directory')
    with tarfile.open(b/'data.tgz') as t:
        require(any(n.startswith('data/ssl/') and n.endswith('.key') for n in t.getnames())
                and 'data/docker-native' in t.getnames(),'Missing /data contents')
    with tarfile.open(b/'sysupgrade.tgz') as base, tarfile.open(b/'live.tar') as live, \
         tarfile.open(b/'upper.tar') as upper, tarfile.open(b/'compact.tgz','w:gz') as small, \
         tarfile.open(b/'extras.tgz','w:gz',compresslevel=1) as extra, \
         tarfile.open(b/'restore.tgz','w:gz',compresslevel=1) as full:
        seen=set()
        def add(t,m,n,heavy=False):
            if n in seen or not (m.isfile() or m.issym() or m.isdir()):
                return
            require(not n.startswith('/') and '..' not in n.split('/'),'Invalid archive path')
            seen.add(n)
            item=copy.copy(m)
            item.name=n
            for dest in (full,extra if heavy else small):
                if dest is small and n=='etc/init.d/dockerd':
                    data=t.extractfile(m).read()
                    token=b'start_service() {\n'
                    require(data.count(token)==1,'Review Docker init')
                    data=data.replace(token,token+b'    [ -x /opt/r66-docker-native/bin/dockerd ] || return 1\n')
                    guarded=copy.copy(item)
                    guarded.size=len(data)
                    dest.addfile(guarded,io.BytesIO(data))
                else:
                    dest.addfile(item,t.extractfile(m) if m.isfile() else None)
        for m in live:
            n=m.name
            if n.startswith(('opt/r66-docker-native/','etc/openclash/')):
                add(live,m,n,True)
            elif n.startswith(('etc/config/','etc/mosdns/','etc/nftables.d/','etc/tailscale/')) or \
                n in ('etc/init.d/r66-data-mount','etc/init.d/dockerd','etc/rc.d/S19r66-data-mount') or \
                n.startswith('usr/share/nftables.d/') and n.endswith('/27-r66ts.nft'):
                add(live,m,n)
        for m in base:
            add(base,m,m.name.removeprefix('./').lstrip('/'))
        for m in upper:
            n=m.name.removeprefix('overlay/upper/')
            if n.startswith(('etc/','usr/','www/')) and any(
                    key in n.lower() for key in ('maofan','natfrp','lucky','lan-wake')):
                add(upper,m,n,True)
        required=['etc/config/'+i for i in ('network','firewall','fstab','uhttpd','openclash','mosdns','tailscale','dockerd')]
        required+=['etc/init.d/r66-data-mount','etc/rc.d/S19r66-data-mount','etc/init.d/dockerd',
            'etc/dropbear/authorized_keys','etc/tailscale/tailscaled.state','opt/r66-docker-native/bin/dockerd',
            'opt/r66-docker-native/daemon.json','etc/openclash/core/clash_meta','etc/nftables.d/28-r66-docker-wan.nft']
        required+=['usr/share/nftables.d/chain-pre/'+i+'/27-r66ts.nft' for i in ('input','forward','mangle_output')]
        require(not set(required)-seen,'Incomplete backup '+str(set(required)-seen))
    for name in OUTPUT:
        with tarfile.open(b/name) as t:
            print(name,len(t.getmembers()),(b/name).stat().st_size)
    require((b/'compact.tgz').stat().st_size<4*1024**2,'Review compact contents')
    (b/'SHA256SUMS').write_text(''.join(digest(b/n)+'  '+n+'\n' for n in [*SOURCES,*OUTPUT]))
    validate(b)

def restore(b,h,mode,apply,safety):
    validate(b)
    payload=b/('extras.tgz' if mode=='restore' else 'restore.tgz')
    uuid=re.search(rb'local uuid=([a-f0-9-]+)',read_init(b)).group(1).decode()
    guard=GUARD+f"""block info /dev/mmcblk0p3 | grep -Fq '{uuid}'
test "$(df -k / | tail -1 | awk '{{print $4}}')" -gt 450000
test "$(df -k /tmp | tail -1 | awk '{{print $4}}')" -gt 300000
"""
    ssh(h,guard)
    if not apply:
        print('Dry run only',mode,payload.name)
        return
    require(safety is not None,'Specify new --safety directory')
    safety.mkdir(mode=0o700)
    with (safety/'before.tar').open('xb') as out:
        run(h,'cd / && tar cf - etc overlay/upper',stdout=out)
    with tarfile.open(safety/'before.tar') as t:
        require('etc/config/network' in t.getnames(),'Snapshot invalid')
    send(h,payload,guard+"""
for p in dockerd clash_meta mosdns tailscaled lucky natfrp-service maofan-stun; do
    if pidof "$p" >/dev/null; then echo "Stop $p during LAN maintenance first"; exit 1; fi
done
tar tzf "$f" >/dev/null
tar xzpf "$f" -C /
/etc/init.d/r66-data-mount enable
/etc/init.d/dockerd enable
fw4 check
sync
echo 'Files restored. Review before manual restart.'
""")

def read_init(b):
    with tarfile.open(b/'compact.tgz') as t:
        return t.extractfile('etc/init.d/r66-data-mount').read()

if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['backup','prepare','validate','restore','rollback','verify'])
    p.add_argument('directory',type=Path,nargs='?')
    p.add_argument('--host',default='root@192.168.100.1')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--safety',type=Path)
    a=p.parse_args()
    for d in (a.directory,a.safety):
        if d:
            require(not d.resolve().is_relative_to(HERE.parent),'Keep backups outside Git')
    if a.action=='verify':
        run(a.host,'sh -s',input=(HERE/'verify.sh').read_bytes().replace(b'\r\n',b'\n'))
    else:
        require(a.directory,'Specify backup directory')
        if a.action=='backup': backup(a.directory,a.host)
        elif a.action=='prepare': prepare(a.directory)
        elif a.action=='validate': validate(a.directory)
        else: restore(a.directory,a.host,a.action,a.apply,a.safety)
