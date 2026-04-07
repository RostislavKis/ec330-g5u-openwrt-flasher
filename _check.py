"""
EC330-G5u Flasher — финальная проверка проекта.
Запускать из папки с проектом: python _check.py
"""
import ast, re, sys

PASS = []; FAIL = []
ok   = lambda m: PASS.append(m)
fail = lambda m: FAIL.append(m) or None

# ── Синтаксис ──────────────────────────────────────────────────────────────────
for f in ['gui.py', 'manual_flash.py', 'breed_flash_with_bootargs.py']:
    try:
        ast.parse(open(f, encoding='utf-8').read())
        ok(f'Синтаксис {f}')
    except (SyntaxError, FileNotFoundError) as e:
        fail(f'Синтаксис {f}: {e}')

src = open('gui.py', encoding='utf-8').read()
man = open('manual_flash.py', encoding='utf-8').read()

# ── Характеристики роутера ─────────────────────────────────────────────────────
for pat, want, desc in [
    ('MT7621A',        True,  'CPU MT7621A'),
    ('MT7981',         False, 'Нет MT7981'),
    ('128 MB DDR3',    True,  'RAM 128 MB DDR3'),
    ('880 MHz',        True,  '880 MHz'),
    ('MT7615N',        True,  'WiFi MT7615N'),
    ('WiFi 6',         False, 'Нет WiFi 6'),
    ('ramips/mt7621',  True,  'URL ramips/mt7621'),
    ('mediatek/filogic', False, 'Нет старого URL'),
    ('4× 1 GbE',       True,  '4×1 GbE LAN'),
    ('2.5 GbE',        False, 'Нет 2.5 GbE'),
]:
    (ok if (pat in src) == want else fail)(f'Хар-ки: {desc}')

# ── ROOT_PASS repr() ───────────────────────────────────────────────────────────
ok('ROOT_PASS repr()') if "repr(s['root_pass'])" in src \
    else fail('ROOT_PASS: repr() не используется')

for pw, desc in [("it's", "одинарная '"), ('p"q', 'двойная "'), ("p'\"q", "обе кавычки")]:
    line = f'ROOT_PASS   = {repr(pw)}'
    try:
        ast.parse(line); ok(f'ROOT_PASS repr: {desc}')
    except SyntaxError as e:
        fail(f'ROOT_PASS repr {desc}: {e}')

# ── BOOTARGS в CONFIGURATION manual_flash.py ──────────────────────────────────
lines_man = man.splitlines()
sep = next((i for i, l in enumerate(lines_man) if '─' * 10 in l and i > 5), None)
# Найти НАЧАЛО и КОНЕЦ блока CONFIGURATION
# Файл содержит две черты: открывающую (# ─── CONFIGURATION ─...) и закрывающую (# ────...)
sep_lines = [i for i, l in enumerate(lines_man) if '─' * 10 in l]
if len(sep_lines) >= 2:
    cfg_start, cfg_end = sep_lines[0], sep_lines[1]
    cfg = '\n'.join(lines_man[cfg_start:cfg_end + 1])
    rest = '\n'.join(lines_man[cfg_end + 1:])
    ok('BOOTARGS в CONFIGURATION') if re.search(r'^BOOTARGS\s*=', cfg, re.M) \
        else fail('BOOTARGS не в CONFIGURATION')
    stale = [l for l in rest.splitlines()
             if re.match(r'BOOTARGS\s*=', l.strip()) and not l.strip().startswith('#')]
    ok('Нет дубля BOOTARGS вне блока') if not stale else fail(f'Дубль BOOTARGS: {stale}')
else:
    fail(f'Блок CONFIGURATION не найден (найдено сепараторов: {len(sep_lines)})')

# ── re.match для выровненных переменных ───────────────────────────────────────
for var in ['PC_IP', 'SYSUPGRADE', 'NEW_LAN_IP', 'PC_LAN_IP2', 'TAR_PREFIX', 'BOOTARGS']:
    pattern = f"re.match(r'{var}"
    ok(f're.match для {var}') if pattern in src else fail(f'Нет re.match для {var}')

# ── Патчинг _make_temp_script2 (симуляция) ────────────────────────────────────
s = {'router_ip':'10.0.0.1','pc_ip':'10.0.0.5','sysupgrade':'C:/f/s.bin',
     'new_lan_ip':'10.0.1.1','pc_lan_ip2':'10.0.1.2',
     'tar_prefix':'sysupgrade-test','root_pass':"p'q",'bootargs':'b=1'}
sp = s['sysupgrade'].replace('\\', '/')
new_lines = []
for line in lines_man:
    stripped = line.strip()
    if   re.match(r'ROUTER_INITRAMFS\s*=', stripped): new_lines.append(f"ROUTER_INITRAMFS = '{s['router_ip']}'")
    elif re.match(r'PC_IP\s*=',            stripped): new_lines.append(f"PC_IP            = '{s['pc_ip']}'")
    elif re.match(r'SYSUPGRADE\s*=',       stripped): new_lines.append(f"SYSUPGRADE  = r'{sp}'")
    elif re.match(r'NEW_LAN_IP\s*=',       stripped): new_lines.append(f"NEW_LAN_IP  = '{s['new_lan_ip']}'")
    elif re.match(r'PC_LAN_IP2\s*=',       stripped): new_lines.append(f"PC_LAN_IP2  = '{s['pc_lan_ip2']}'")
    elif re.match(r'TAR_PREFIX\s*=',       stripped): new_lines.append(f"TAR_PREFIX  = '{s['tar_prefix']}'")
    elif re.match(r'ROOT_PASS\s*=',        stripped): new_lines.append(f"ROOT_PASS   = {repr(s['root_pass'])}")
    elif re.match(r'BOOTARGS\s*=',         stripped): new_lines.append(f"BOOTARGS    = {repr(s['bootargs'])}")
    else: new_lines.append(line)
patched = '\n'.join(new_lines)
try:
    ast.parse(patched); ok('Патченый manual_flash.py синтаксически корректен')
except SyntaxError as e:
    fail(f'Патченый manual_flash.py: SyntaxError: {e}')
for expected, name in [
    (f"PC_IP            = '{s['pc_ip']}'",   'PC_IP'),
    (f"SYSUPGRADE  = r'{sp}'",               'SYSUPGRADE'),
    (f"NEW_LAN_IP  = '{s['new_lan_ip']}'",   'NEW_LAN_IP'),
    (f"TAR_PREFIX  = '{s['tar_prefix']}'",   'TAR_PREFIX'),
    (repr(s['root_pass']),                   'ROOT_PASS repr'),
    (repr(s['bootargs']),                    'BOOTARGS repr'),
]:
    ok(f'Патчинг {name}') if expected in patched else fail(f'Патчинг {name}: не найдено')

# ── http_port валидация ────────────────────────────────────────────────────────
ok('http_port валидация') if '1024 <= port_val <= 65535' in src \
    else fail('http_port: нет валидации диапазона')

# ── nand write / boot flash патчинг ───────────────────────────────────────────
# Проверяем что gui.py содержит патчинг nand write и boot flash
ok('nand write патчинг') if "nand write 0x[0-9a-fA-F]+" in src \
    else fail('Нет: nand write патчинг')
ok('boot flash патчинг') if "boot flash 0x" in src \
    else fail('Нет: boot flash патчинг')

# ── Итог ──────────────────────────────────────────────────────────────────────
print(f'\n{"="*58}')
print(f'  EC330-G5u Flasher — итоговая проверка')
print(f'{"="*58}')
for m in PASS: print(f'  [OK]   {m}')
for m in FAIL: print(f'  [FAIL] {m}')
print(f'{"="*58}')
print(f'  Итого: {len(PASS)} OK, {len(FAIL)} FAIL')
if not FAIL:
    print()
    print('  ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ')
    print('  Проект готов к использованию.')
else:
    print(f'\n  Исправьте {len(FAIL)} ошибку(-и) перед использованием.')
    sys.exit(1)
print(f'{"="*58}\n')
