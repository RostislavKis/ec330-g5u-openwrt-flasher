"""
TP-Link EC330-G5u v1 — Step 2: Permanent OpenWrt installation
Requires: initramfs OpenWrt running (after breed_flash_with_bootargs.py)

What this script does:
  1. Waits for SSH on initramfs OpenWrt (192.168.1.1)
  2. Uploads sysupgrade.bin and extracts kernel + rootfs
  3. Writes kernel to MTD5 (nand kernel partition)
  4. Formats UBI on MTD12 and writes rootfs squashfs
  5. Creates UBIFS overlay (rootfs_data) with first-boot setup script:
       - Sets LAN IP to NEW_LAN_IP (default 192.168.2.1)
       - Sets root password to ROOT_PASS
       - Opens firewall INPUT (allows SSH from any interface)
  6. Reboots into permanent OpenWrt

IMPORTANT: After reboot, EC330-G5u will be at 192.168.2.1 (if NEW_LAN_IP is unchanged).
Your PC needs a secondary IP in that subnet to reach it:
  Windows: netsh interface ip add address "Ethernet" 192.168.2.2 255.255.255.0
  Linux:   ip addr add 192.168.2.2/24 dev eth0

Then: ssh -b 192.168.2.2 root@192.168.2.1
"""

import subprocess, socket, time, os, re

# ─── CONFIGURATION ─────────────────────────────────────────────────────────────
ROUTER_INITRAMFS = '192.168.1.1'  # initramfs OpenWrt address (fixed)
PC_IP            = '192.168.1.2'  # PC IP on the router subnet

SYSUPGRADE  = 'd:/330/sysupgrade.bin'
TAR_PREFIX  = 'sysupgrade-tplink_ec330-g5u-v1'

NEW_LAN_IP  = '192.168.2.1'   # LAN IP after permanent install (avoids conflict with home router)
PC_LAN_IP2  = '192.168.2.2'   # PC secondary IP to reach NEW_LAN_IP after reboot
ROOT_PASS   = 'openwrt'        # Root password (change before using on production!)
BOOTARGS    = 'console=ttyS0,115200 ubi.mtd=ubi root=/dev/ubiblock0_0 rootfstype=squashfs rootwait'
# ───────────────────────────────────────────────────────────────────────────────

SSH_OPTS = [
    '-o', 'StrictHostKeyChecking=no',
    '-o', 'UserKnownHostsFile=/dev/null',
    '-o', 'ConnectTimeout=10',
    '-o', 'PasswordAuthentication=yes',
    '-o', 'PubkeyAuthentication=no',
    '-b', PC_IP,
]

def ssh(cmd, timeout=60, abort_on_fail=True, host=ROUTER_INITRAMFS):
    print(f'\n[SSH] {cmd}', flush=True)
    r = subprocess.run(
        ['ssh'] + SSH_OPTS + [f'root@{host}', cmd],
        capture_output=True, timeout=timeout
    )
    out = r.stdout.decode('utf-8', errors='replace').strip()
    err = r.stderr.decode('utf-8', errors='replace').strip()
    if out: print(out, flush=True)
    if err and not any(x in err for x in ('Warning', 'known hosts', 'permanently')):
        print(f'  stderr: {err}', flush=True)
    if abort_on_fail and r.returncode not in (0, 1):
        print(f'  RC={r.returncode} — aborting!', flush=True)
        exit(1)
    return r.returncode, out

def ssh_upload(remote_path, content_bytes, timeout=30):
    """Upload content to remote file via stdin pipe."""
    print(f'\n[UPLOAD] {len(content_bytes)}B → {remote_path}', flush=True)
    r = subprocess.run(
        ['ssh'] + SSH_OPTS + [f'root@{ROUTER_INITRAMFS}', f'cat > {remote_path}'],
        input=content_bytes, timeout=timeout, capture_output=True
    )
    if r.returncode != 0:
        print(f'  Upload failed RC={r.returncode}: {r.stderr.decode()}', flush=True)
    return r.returncode

def wait_ssh(host, bind=PC_IP, timeout_s=180):
    print(f'Waiting for SSH on {host}...', flush=True)
    deadline = time.time() + timeout_s
    i = 0
    while time.time() < deadline:
        try:
            s = socket.socket(); s.bind((bind, 0)); s.settimeout(3)
            s.connect((host, 22)); s.close()
            print(f'  SSH UP at {host} (t={i*5}s)', flush=True)
            return True
        except: pass
        if i % 6 == 0: print(f'  t={i*5}s...', flush=True)
        time.sleep(5); i += 1
    return False

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 0: Wait for initramfs SSH
# ═══════════════════════════════════════════════════════════════════════════════
if not wait_ssh(ROUTER_INITRAMFS):
    print('[FAIL] initramfs SSH not up after 3 min'); exit(1)
time.sleep(3)

print('\n=== MTD layout ===')
ssh('cat /proc/mtd')

print('\n=== Kernel cmdline ===')
_, cmdline = ssh('cat /proc/cmdline')

print('\n=== Network interfaces ===')
ssh('ip link show | grep -E "^[0-9]|state"', abort_on_fail=False)

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 1: Upload sysupgrade.bin
# ═══════════════════════════════════════════════════════════════════════════════
fsize = os.path.getsize(SYSUPGRADE)
print(f'\n=== Uploading sysupgrade.bin ({fsize:,} bytes) ===')
with open(SYSUPGRADE, 'rb') as f:
    r = subprocess.run(
        ['ssh'] + SSH_OPTS + [f'root@{ROUTER_INITRAMFS}', 'cat > /tmp/sysupgrade.bin'],
        stdin=f, timeout=120, capture_output=True
    )
if r.returncode != 0:
    print(f'[FAIL] Upload failed!'); exit(1)
ssh('ls -la /tmp/sysupgrade.bin')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2: Extract kernel and rootfs from sysupgrade
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Extracting kernel and rootfs ===')
ssh(f'tar xOf /tmp/sysupgrade.bin {TAR_PREFIX}/kernel > /tmp/kernel && ls -la /tmp/kernel')
ssh(f'tar xOf /tmp/sysupgrade.bin {TAR_PREFIX}/root > /tmp/root.squashfs && ls -la /tmp/root.squashfs')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 3: Detect nested uImage in kernel
# The sysupgrade kernel has a FIRMWARE-type outer header (type=5).
# The actual kernel is inside at offset +64 bytes (type=1, KERNEL).
# Writing the outer FIRMWARE uImage to MTD causes a crash on next boot.
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Checking kernel uImage structure ===')
ssh('hexdump -C /tmp/kernel | head -2')
_, inner_magic = ssh(
    "dd if=/tmp/kernel bs=1 skip=64 count=4 2>/dev/null | hexdump -e '4/1 \"%02x\"'",
    abort_on_fail=False
)
if inner_magic.strip() == '27051956':
    print('[INFO] Nested uImage: outer=FIRMWARE, inner=KERNEL at offset 64')
    print('       Extracting inner KERNEL image (skipping 64-byte outer header)...')
    ssh('dd if=/tmp/kernel bs=1 skip=64 of=/tmp/kernel_inner 2>&1')
    ssh('ls -la /tmp/kernel_inner')
    kernel_file = '/tmp/kernel_inner'
else:
    print('[INFO] Single uImage — writing as-is')
    kernel_file = '/tmp/kernel'

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4: Write kernel to MTD5
# ═══════════════════════════════════════════════════════════════════════════════
print(f'\n=== Writing kernel to mtd5 ===')
ssh(f'mtd -e kernel write {kernel_file} kernel', timeout=60)
print('\n=== Verify kernel header in NAND ===')
ssh('hexdump -C /dev/mtd5 | head -2')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 5: Set bootargs in u-boot env
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Setting u-boot env bootargs (fw_setenv) ===')
rc_fw, _ = ssh(f'fw_setenv bootargs "{BOOTARGS}" 2>&1', abort_on_fail=False)
if rc_fw == 0:
    ssh('fw_printenv bootargs', abort_on_fail=False)
    print('[OK] fw_setenv done')
else:
    print('[WARN] fw_setenv failed — bootargs set in Breed env will be used (already done by step 1 script)')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 6: Determine UBI MTD device
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Determining UBI MTD from cmdline ===')
_, mtd_out = ssh('cat /proc/mtd', abort_on_fail=False)
ubi_mtd_match = re.search(r'ubi\.mtd=(\S+)', cmdline)
ubi_mtd_num = 12  # default
if ubi_mtd_match:
    name = ubi_mtd_match.group(1).rstrip(',')
    for line in mtd_out.splitlines():
        if f'"{name}"' in line:
            ubi_mtd_num = int(line.split(':')[0].replace('mtd', ''))
            break
print(f'Using /dev/mtd{ubi_mtd_num}')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 7: Format UBI and write rootfs
# ═══════════════════════════════════════════════════════════════════════════════
print(f'\n=== Formatting UBI on /dev/mtd{ubi_mtd_num} ===')
ssh(f'ubidetach -p /dev/mtd{ubi_mtd_num} 2>/dev/null; true', abort_on_fail=False)
ssh(f'ubiformat /dev/mtd{ubi_mtd_num} -y', timeout=300)

print('\n=== Attaching UBI ===')
ssh(f'ubiattach /dev/ubi_ctrl -m {ubi_mtd_num}')

_, sz_out = ssh('wc -c < /tmp/root.squashfs')
rootfs_size = sz_out.strip().split()[0]
print(f'rootfs size: {rootfs_size} bytes')

print('\n=== Creating rootfs volume (static squashfs) ===')
ssh(f'ubimkvol /dev/ubi0 -N rootfs -s {rootfs_size} -t static')

print('\n=== Writing rootfs squashfs ===')
ssh('ubiupdatevol /dev/ubi0_0 /tmp/root.squashfs', timeout=120)
ssh('ubinfo /dev/ubi0_0', abort_on_fail=False)

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 8: Create rootfs_data overlay with first-boot config
#
# OpenWrt OverlayFS structure:
#   /overlay          → UBIFS (rootfs_data volume)
#   /overlay/upper/   → OverlayFS upper dir (files here OVERRIDE squashfs)
#   /overlay/work/    → OverlayFS work dir (required by OverlayFS)
#
# CRITICAL: Files must be placed in /overlay/upper/, NOT directly in /overlay/
# When mounted at /mnt/overlay from initramfs → write to /mnt/overlay/upper/
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Creating rootfs_data overlay ===')
ssh('ubimkvol /dev/ubi0 -N rootfs_data -m -t dynamic')
ssh('mkdir -p /mnt/overlay', abort_on_fail=False)
rc_ubifs, _ = ssh('mount -t ubifs ubi0:rootfs_data /mnt/overlay', abort_on_fail=False)

if rc_ubifs == 0:
    print('[OK] UBIFS mounted at /mnt/overlay')

    # Create proper OverlayFS directory structure
    ssh('mkdir -p /mnt/overlay/upper/etc/uci-defaults', abort_on_fail=False)
    ssh('mkdir -p /mnt/overlay/work', abort_on_fail=False)

    # First-boot script: runs ONCE before network/firewall start, then auto-deleted
    uci_script = (
        "#!/bin/sh\n"
        "# EC330-G5u first-boot configuration\n"
        "# Runs once (before services start), then auto-deleted by OpenWrt\n"
        "\n"
        "# Set LAN IP (avoids conflict when home router is also at 192.168.1.1)\n"
        f"uci set network.lan.ipaddr='{NEW_LAN_IP}'\n"
        "uci commit network\n"
        "\n"
        "# Open firewall INPUT so SSH works from any interface\n"
        "uci set firewall.@defaults[0].input='ACCEPT'\n"
        "uci commit firewall\n"
        "\n"
        "# Set root password (OpenWrt 24.10 locks root by default — blocks SSH)\n"
        f"passwd root <<EOF\n"
        f"{ROOT_PASS}\n"
        f"{ROOT_PASS}\n"
        f"EOF\n"
        "\n"
        "logger -t uci-defaults 'EC330-G5u first-boot config done'\n"
        "exit 0\n"
    )

    rc_up = ssh_upload(
        '/mnt/overlay/upper/etc/uci-defaults/99-ec330-setup',
        uci_script.encode()
    )
    if rc_up == 0:
        ssh('chmod +x /mnt/overlay/upper/etc/uci-defaults/99-ec330-setup')
        print('[OK] uci-defaults script written to overlay/upper/')
        ssh('cat /mnt/overlay/upper/etc/uci-defaults/99-ec330-setup')
    else:
        print('[WARN] Failed to write uci-defaults script!')

    ssh('sync', abort_on_fail=False)
    ssh('umount /mnt/overlay', abort_on_fail=False)
    print('[OK] Overlay done')
else:
    print('[WARN] UBIFS overlay mount failed — skipping first-boot config')
    print('       Manual config will be needed after reboot')

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 9: Reboot into permanent OpenWrt
# ═══════════════════════════════════════════════════════════════════════════════
ssh(f'ubidetach -p /dev/mtd{ubi_mtd_num} 2>/dev/null; true', abort_on_fail=False)

print(f'\n=== Rebooting into permanent OpenWrt ===')
print(f'  After reboot, EC330-G5u will be at: {NEW_LAN_IP}')
print(f'  Your PC needs secondary IP {PC_LAN_IP2}/24 on Ethernet to reach it.')
print(f'  Windows: netsh interface ip add address "Ethernet" {PC_LAN_IP2} 255.255.255.0')
try:
    subprocess.run(
        ['ssh'] + SSH_OPTS + [f'root@{ROUTER_INITRAMFS}', 'sync; reboot'],
        timeout=10, capture_output=True
    )
except: pass

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 10: Wait for permanent OpenWrt SSH
# ═══════════════════════════════════════════════════════════════════════════════
print('\n=== Waiting 90s for reboot ===')
for i in range(9, 0, -1):
    print(f'  {i*10}s...', flush=True); time.sleep(10)

print(f'\n=== Polling SSH at {NEW_LAN_IP} and {ROUTER_INITRAMFS} ===')
active_ip = None
active_bind = None

for i in range(36):
    for try_ip, try_bind in [(NEW_LAN_IP, PC_LAN_IP2), (ROUTER_INITRAMFS, PC_IP)]:
        try:
            s = socket.socket()
            s.bind((try_bind, 0))
            s.settimeout(3)
            s.connect((try_ip, 22))
            s.close()
            print(f'\n[t={i*5}s] SSH UP at {try_ip}!', flush=True)
            active_ip = try_ip
            active_bind = try_bind
            break
        except: pass
    if active_ip: break
    if i % 6 == 0: print(f'  t={i*5}s...', flush=True)
    time.sleep(5)

if not active_ip:
    print('\n=== SSH not up after 3 min ===')
    # Check if fallen back to Breed (kernel panic)
    try:
        bs = socket.socket(); bs.bind((PC_IP, 0)); bs.settimeout(3)
        bs.connect((ROUTER_INITRAMFS, 23)); bs.close()
        print('[!!!] Port 23 OPEN = Router in BREED = kernel did not boot!')
        print('      Check kernel write and bootargs, then retry.')
    except:
        print('[?] Port 23 closed — OpenWrt may be running but SSH unreachable.')
        print(f'    Try adding PC IP {PC_LAN_IP2}/24 to Ethernet and connect to {NEW_LAN_IP}')
    exit(1)

# ═══════════════════════════════════════════════════════════════════════════════
print('\n' + '='*60)
print('=== OpenWrt permanently installed on EC330-G5u! ===')
print('='*60)
print(f'  SSH:   ssh -b {active_bind} root@{active_ip}')
print(f'  LuCI:  http://{active_ip}')
print(f'  Pass:  {ROOT_PASS}')
print()
print('NOTE: Firewall INPUT=ACCEPT. Tighten after initial setup.')
print('      Change password: passwd root')
print('='*60)
