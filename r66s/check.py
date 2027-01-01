"""Offline checks, plus optional read-only sysupgrade test via SSH."""
import gzip, hashlib, struct, sys, subprocess
from pathlib import Path

BOARD = 'lunzn_fastrhino-r66s'
PARTS = [(131, 65536, 32768), (131, 131072, 4194304)]
DATA = (131, 4325376, 117776384)
EMPTY = (0, 0, 0)

def require(ok, why):
    if not ok:
        raise SystemExit(why)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def table(b):
    require(len(b)==512 and b[510:]==b'\x55\xaa', 'MBR invalid')
    return [(b[i+4], *struct.unpack_from('<II',b,i+8)) for i in range(446,510,16)]

def inspect(image, manifest):
    require(BOARD in image.name and image.name.endswith('squashfs-sysupgrade.img.gz'), 'Wrong image')
    with gzip.open(image) as f:
        require(table(f.read(512)) == PARTS+[EMPTY,EMPTY], 'Unsafe image partitions')
        f.seek(65536*512+1024)
        sb=f.read(1024)
        require(sb[56:58]==b'\x53\xef','Expected ext kernel partition')
        free=struct.unpack_from('<I',sb,12)[0]*(1024<<struct.unpack_from('<I',sb,24)[0])
        require(free>5*1024**2,'Too little room on new p1 for compact backup')
        print('New p1 free bytes',free)
        f.seek(131072*512)
        require(f.read(4)==b'hsqs', 'Not squashfs')
    packages = set(Path(__file__).with_name('packages.txt').read_text().split())
    installed = {line.split()[0] for line in manifest.read_text().splitlines() if line.strip()}
    # Argon 3.x provides the settings UI inside the theme. Build checks the JS file.
    if 'luci-theme-argon' in installed and 'luci-app-argon-config' not in installed:
        version=next(line.split()[-1] for line in manifest.read_text().splitlines()
                     if line.split()[:1]==['luci-theme-argon'])
        if version.startswith('3.'):
            installed.add('luci-app-argon-config')
            print('Argon 3 integrated settings provider',version)
    require(not packages-installed, 'Missing packages '+str(sorted(packages-installed)))
    print('Image layout and package manifest OK')

def test(image, manifest, backup, host):
    from r66 import validate, ssh, send
    validate(backup)
    for p in (image,manifest):
        require(digest(p)+'  '+p.name in (image.parent/'R66S.sha256').read_text().splitlines(), 'Checksum mismatch')
    require(table(ssh(host,'dd if=/dev/mmcblk0 bs=512 count=1 2>/dev/null'))==PARTS+[DATA,EMPTY], 'Disk mismatch')
    require(ssh(host,'cat /tmp/sysinfo/board_name').strip()==b'lunzn,fastrhino-r66s','Wrong board')
    free=int(ssh(host,"df -k /tmp | tail -1").split()[3])
    require(image.stat().st_size//1024+196608<free, 'Low temporary space')
    send(host,image,'''sysupgrade -T "$f" > "$d/log" 2>&1 || { cat "$d/log"; exit 1; }
cat "$d/log"
! grep -Ei 'layout has changed|full image will be written|not supported|mismatch' "$d/log" || exit 1''')
    print('Router test passed. No flash performed.')

if __name__=='__main__':
    require(len(sys.argv) in (3,5),'check.py IMAGE MANIFEST [BACKUP USER@HOST]')
    img, man = map(Path,sys.argv[1:3])
    inspect(img,man)
    if len(sys.argv)==5:
        test(img,man,Path(sys.argv[3]),sys.argv[4])
