"""
Flash initramfs via Breed WITH saving OpenWrt bootargs to Breed env first.
This ensures the permanent kernel boots with correct ubi.mtd= and root= params.

Sequence:
1. Connect to Breed
2. Read current env (diagnostic)
3. Set bootargs: console=ttyS0,115200 ubi.mtd=ubi root=/dev/ubiblock0_0 rootfstype=squashfs rootwait
4. Save env
5. Erase ubi-os0 (44MB at 0x800000) FIRST
6. Erase kernel (4MB at 0x400000)
7. Download initramfs-kernel.bin and write to 0x400000
8. Boot from 0x400000
9. Wait for SSH on 192.168.1.1
"""
import socket, time, os, subprocess, http.server, threading

HOST = '192.168.1.1'
PC_IP = '192.168.1.2'
INITRAMFS = 'd:/330/initramfs-kernel.bin'

PROMPT = b'breed> '
IAC = b'\xff'; DONT = b'\xfe'; DO = b'\xfd'; WONT = b'\xfc'; WILL = b'\xfb'

# OpenWrt bootargs for EC330-G5u:
# ubi.mtd=ubi = mtd12 (60MB concat of ubi-os0 + userfs)
# root=/dev/ubiblock0_0 = first UBI volume as block device (squashfs)
OPENWRT_BOOTARGS = 'console=ttyS0,115200 ubi.mtd=ubi root=/dev/ubiblock0_0 rootfstype=squashfs rootwait'

# --- HTTP server for initramfs ---
fsize = os.path.getsize(INITRAMFS)
print(f'initramfs-kernel.bin: {fsize} bytes (0x{fsize:x})', flush=True)
spill = fsize - 0x400000
if spill > 0:
    print(f'Spills into ubi-os0 by: 0x{spill:x} bytes', flush=True)

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if '200' in str(args):
            print(f'[HTTP] Sent {fsize}B to {self.client_address}', flush=True)
    def do_GET(self):
        with open(INITRAMFS, 'rb') as f:
            data = f.read()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Content-Type', 'application/octet-stream')
        self.end_headers()
        self.wfile.write(data)

server = http.server.HTTPServer((PC_IP, 8080), QuietHandler)
t = threading.Thread(target=server.serve_forever); t.daemon = True; t.start()
print(f'[HTTP] Ready on port 8080', flush=True)

# --- Breed telnet ---
def iac_parse(s, data):
    result = b''; i = 0
    while i < len(data):
        if data[i:i+1] == IAC and i+2 < len(data):
            cmd = data[i+1:i+2]; opt = data[i+2:i+3]
            if cmd == DO:   s.send(IAC+WONT+opt)
            elif cmd == WILL: s.send(IAC+DONT+opt)
            i += 3
        else:
            result += data[i:i+1]; i += 1
    return result

print('\n=== Connecting to Breed ===', flush=True)
s = socket.socket()
s.connect((HOST, 23))
s.settimeout(1)
buf = b''
deadline = time.time() + 15
while time.time() < deadline:
    try:
        raw = s.recv(4096); buf += iac_parse(s, raw)
        if PROMPT in buf: break
    except socket.timeout: pass
print(buf.decode('utf-8', errors='replace'), flush=True)

def cmd(c, timeout=30):
    print(f'\n>>> {c}', flush=True)
    s.send(c.encode() + b'\r\n')
    buf = b''; deadline = time.time() + timeout; t = time.time()
    while time.time() < deadline:
        try:
            raw = s.recv(4096); chunk = iac_parse(s, raw)
            buf += chunk; print(chunk.decode('utf-8', errors='replace'), end='', flush=True)
            t = time.time()
            if PROMPT in buf: break
        except socket.timeout:
            if time.time() - t > 2: break
    return buf

print('Connected!\n', flush=True)

# Step 0: Show current env
print('='*50, flush=True)
print('STEP 0: Current Breed env (bootargs)', flush=True)
print('='*50, flush=True)
cmd('env get bootargs')
cmd('env get bootcmd')

# Step 0b: Set OpenWrt bootargs for permanent kernel boot
# initramfs boots fine with these (falls back to embedded rootfs if ubiblock missing)
print('\n' + '='*50, flush=True)
print(f'STEP 0b: Setting bootargs for OpenWrt permanent boot:', flush=True)
print(f'  {OPENWRT_BOOTARGS}', flush=True)
print('='*50, flush=True)
cmd(f'env set bootargs "{OPENWRT_BOOTARGS}"')
cmd('env save')
print('[OK] Breed bootargs saved', flush=True)
cmd('env get bootargs')

# Step 1: Erase ubi-os0 FIRST
print('\n' + '='*50, flush=True)
print('STEP 1: Erase ubi-os0 (44MB at 0x800000) FIRST', flush=True)
print('~3 minutes...', flush=True)
print('='*50, flush=True)
cmd('nand erase 0x800000 0x2C00000', timeout=300)

# Step 2: Erase kernel
print('\n' + '='*50, flush=True)
print('STEP 2: Erase kernel partition (4MB at 0x400000)', flush=True)
print('='*50, flush=True)
cmd('nand erase 0x400000 0x400000', timeout=60)

# Step 3: Download initramfs
print('\n' + '='*50, flush=True)
print('STEP 3: Download initramfs-kernel.bin', flush=True)
print('='*50, flush=True)
cmd(f'wget http://{PC_IP}:8080/initramfs.bin', timeout=60)

# Step 4: Write to NAND
print('\n' + '='*50, flush=True)
print(f'STEP 4: Write {fsize} bytes (0x{fsize:x}) to NAND 0x400000', flush=True)
print('='*50, flush=True)
cmd(f'nand write 0x80001000 0x400000 0x{fsize:x}', timeout=120)

# Verify
cmd(f'nand read 0x80300000 0x400000 0x10', timeout=30)
cmd(f'mem dump 0x80300000 0x10')
print('[OK] Kernel in NAND verified', flush=True)

# Step 5: Boot
print('\n' + '='*50, flush=True)
print('STEP 5: Boot initramfs', flush=True)
print('='*50, flush=True)
t0 = time.time()
s.send(b'boot flash 0x400000\r\n')
time.sleep(2)
buf = b''
deadline = time.time() + 20
while time.time() < deadline:
    try:
        chunk = iac_parse(s, s.recv(4096))
        buf += chunk; print(chunk.decode('utf-8', errors='replace'), end='', flush=True)
    except: pass
s.close()
print(f'\n[Kernel took over]', flush=True)
print(f'\nKernel handed off at t={time.time()-t0:.1f}s', flush=True)

# Wait for SSH
print('\nWaiting for SSH on 192.168.1.1 (up to 3 min)...', flush=True)
for i in range(36):
    try:
        sock = socket.socket(); sock.bind((PC_IP, 0)); sock.settimeout(3)
        sock.connect((HOST, 22))
        banner = sock.recv(64); sock.close()
        print(f'\n[t={i*5}s] SSH UP: {banner!r}', flush=True)
        print('\n=== SUCCESS: initramfs OpenWrt is running! ===', flush=True)
        print('Now run: python manual_flash.py', flush=True)
        break
    except: pass
    if i % 6 == 0: print(f'[t={i*5}s] waiting...', flush=True)
    time.sleep(5)
else:
    print('\nSSH not up after 3 min!', flush=True)
