#!/usr/bin/env python3
"""SAHAY pin check: schematic netlist vs ESP32 firmware pins vs hardware/WIRING.md.

Exits 0 only if every check passes; exits 1 on any mismatch, 2 on a setup error.

Usage (from the repo root):
    python3 hardware/pin_check.py                          # firmware from the working tree
    python3 hardware/pin_check.py --fw-git-ref agy/c3-esp32-compile
    KICAD_CLI=/path/to/kicad-cli python3 hardware/pin_check.py
    python3 hardware/pin_check.py --netlist my.net         # skip kicad-cli, use an exported netlist

The netlist is exported with `kicad-cli sch export netlist` (KiCad s-expression format).
"""
import argparse, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FW_PATH = 'firmware/esp32/src/main.cpp'

# ---- design intent: firmware constant -> (schematic net, partner pins that must share that net)
ESP_REF = 'U20'
FW_EXPECT = {
    'PIN_IR_TX':        ('/P2_IR_TX',      [('R28', None)]),
    'PIN_IR_RX':        ('/P2_IR_RX',      [('U21', '1')]),     # TSOP38238 pin 1 = OUT
    'PIN_I2C_SDA':      ('/P2_I2C_SDA',    [('J23', '3')]),
    'PIN_I2C_SCL':      ('/P2_I2C_SCL',    [('J23', '4')]),
    'PIN_RING_DATA':    ('/P2_RING_3V3',   [('U24', '2')]),     # 74AHCT125 gate 1, input 1A
    'PIN_LAMP_GATE':    ('/P2_LAMP_GATE',  [('R24', None)]),
    'PIN_OVERRIDE_BTN': ('/P2_STOP_N',     [('SW23', None)]),
    'PIN_STATUS_LED':   (None,             []),                 # on-board LED: header pin must stay unconnected
}
# WIRING.md reference designators -> this schematic
WIRING_REFMAP = {'R1': 'R28', 'R2': 'R29', 'R3': 'R26', 'R4': 'R24', 'R5': 'R25'}
# component pins named in a WIRING.md row "Pin N", per firmware constant -> schematic ref
WIRING_PINREF = {'PIN_IR_RX': 'U21', 'PIN_I2C_SDA': 'J23', 'PIN_I2C_SCL': 'J23'}
# ESP32 pins that must stay unconnected (strapping + internal flash), WIRING.md section "Strapping"
MUST_BE_OPEN = ['IO0', 'IO2', 'IO12', 'IO15', 'D0', 'D1', 'D2', 'D3', 'CMD', 'CLK']

# ---- Jetson Orin Nano J12 header. Source: NVIDIA jetson-gpio lib/python/Jetson/GPIO/gpio_pin_data.py,
# JETSON_ORIN_NX_PIN_DEFS (CVM names; same table is used for JETSON_ORIN_NANO). Power/GND/I2C/UART pins are
# not in that table; they follow the JetsonHacks "Jetson Orin Nano J12 pinout" page.
J12 = {1: '3.3V', 2: '5.0V', 3: 'I2C1_SDA', 4: '5.0V', 5: 'I2C1_SCL', 6: 'GND', 7: 'GPIO09', 8: 'UART1_TX',
       9: 'GND', 10: 'UART1_RX', 11: 'UART1_RTS', 12: 'I2S0_SCLK', 13: 'SPI1_SCK', 14: 'GND', 15: 'GPIO12',
       16: 'SPI1_CS1', 17: '3.3V', 18: 'SPI1_CS0', 19: 'SPI0_MOSI', 20: 'GND', 21: 'SPI0_MISO', 22: 'SPI1_MISO',
       23: 'SPI0_SCK', 24: 'SPI0_CS0', 25: 'GND', 26: 'SPI0_CS1', 27: 'I2C0_SDA', 28: 'I2C0_SCL', 29: 'GPIO01',
       30: 'GND', 31: 'GPIO11', 32: 'GPIO07', 33: 'GPIO13', 34: 'GND', 35: 'I2S0_FS', 36: 'UART1_CTS',
       37: 'SPI1_MOSI', 38: 'I2S0_SDIN', 39: 'GND', 40: 'I2S0_SDOUT'}
JET_REF = 'U10'
JET_EXPECT = {  # optional Jetson-GPIO block: net -> pins that must be on it
    '/JET_I2C1_SDA': [(JET_REF, '3'), ('J30', '3')],
    '/JET_I2C1_SCL': [(JET_REF, '5'), ('J30', '4')],
    '/JET_STOP_N':   [('R30', None), ('R31', None), ('SW30', None)],
    '/JET_LAMP':     [(JET_REF, '32'), ('R32', None)],
    '+3V3_JET':      [(JET_REF, '1'), ('J30', '1'), ('R30', None)],
}
# pin -> component that must share its net (series parts between header pin and a named net)
JET_VIA = [((JET_REF, '31'), 'R31')]
# ESP32 flash GPIOs carry flash names on the DevKitC header
FLASH_NAME = {6: 'CLK', 7: 'D0', 8: 'D1', 9: 'D2', 10: 'D3', 11: 'CMD'}
# ESP32-DevKitC V4 header (Espressif user guide, Header Block): J2 left, J3 right.
DK_J2 = ['3V3', 'EN', 'VP', 'VN', 'IO34', 'IO35', 'IO32', 'IO33', 'IO25', 'IO26', 'IO27', 'IO14', 'IO12', 'GND',
         'IO13', 'D2', 'D3', 'CMD', '5V']
DK_J3 = ['GND', 'IO23', 'IO22', 'TX', 'RX', 'IO21', 'GND', 'IO19', 'IO18', 'IO5', 'IO17', 'IO16', 'IO4', 'IO0',
         'IO2', 'IO15', 'D1', 'D0', 'CLK']


def sexp(text):
    stack = [[]]
    for m in re.finditer(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text):
        t = m.group(0)
        if t == '(':
            stack.append([])
        elif t == ')':
            x = stack.pop(); stack[-1].append(x)
        else:
            stack[-1].append(t[1:-1] if t.startswith('"') else t)
    return stack[0][0]


def kids(node, key):
    return [e for e in node if isinstance(e, list) and e and e[0] == key]


def val(node, key):
    k = kids(node, key)
    return k[0][1] if k else None


def load_netlist(args):
    if args.netlist:
        return open(args.netlist, encoding='utf-8').read()
    cli = args.kicad_cli or os.environ.get('KICAD_CLI', 'kicad-cli')
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, 'sahay.net')
        try:
            r = subprocess.run([cli, 'sch', 'export', 'netlist', '-o', out, args.sch], capture_output=True, text=True)
        except FileNotFoundError:
            print('SETUP ERROR: kicad-cli not found; set KICAD_CLI or pass --netlist'); sys.exit(2)
        if r.returncode != 0:
            print('SETUP ERROR: netlist export failed:\n' + r.stdout + r.stderr); sys.exit(2)
        return open(out, encoding='utf-8').read()


def load_firmware(args):
    if args.fw_git_ref:
        r = subprocess.run(['git', '-C', REPO, 'show', '%s:%s' % (args.fw_git_ref, FW_PATH)], capture_output=True, text=True)
        if r.returncode != 0:
            print('SETUP ERROR: ' + r.stderr.strip()); sys.exit(2)
        return r.stdout, '%s:%s' % (args.fw_git_ref, FW_PATH)
    path = args.firmware or os.path.join(REPO, FW_PATH)
    return open(path, encoding='utf-8').read(), os.path.relpath(path, REPO)


def fw_pins(src):
    src = re.sub(r'//[^\n]*', '', src)
    pins = {}
    for m in re.finditer(r'#define\s+(PIN_\w+)\s+(\d+)\b', src):
        pins[m.group(1)] = int(m.group(2))
    for m in re.finditer(r'\bconst(?:expr)?\b[^;=]*?\b(PIN_\w+)\s*=\s*(\d+)\s*;', src):
        pins[m.group(1)] = int(m.group(2))
    return pins


def ohms(s):
    s = s.replace('Ω', '').replace('ohm', '').strip().replace(' ', '')
    m = re.fullmatch(r'([\d.]+)([kKmM]?)', s)
    if not m: return None
    return float(m.group(1)) * {'': 1, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'm': 1e6}[m.group(2)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sch', default=os.path.join(HERE, 'sahay.kicad_sch'))
    ap.add_argument('--netlist', help='use this exported netlist instead of running kicad-cli')
    ap.add_argument('--kicad-cli')
    ap.add_argument('--firmware', help='path to main.cpp (default: %s in this repo)' % FW_PATH)
    ap.add_argument('--fw-git-ref', help='read %s from this git ref instead of the working tree' % FW_PATH)
    ap.add_argument('--wiring', default=os.path.join(HERE, 'WIRING.md'))
    args = ap.parse_args()

    fails, passes = [], []
    def check(ok, msg):
        (passes if ok else fails).append(msg)
        print(('PASS  ' if ok else 'FAIL  ') + msg)

    net = sexp(load_netlist(args))
    pin_net, pin_func, values = {}, {}, {}
    for comp in kids(kids(net, 'components')[0], 'comp'):
        values[val(comp, 'ref')] = val(comp, 'value')
    for n in kids(kids(net, 'nets')[0], 'net'):
        name = val(n, 'name')
        for node in kids(n, 'node'):
            ref, pin = val(node, 'ref'), val(node, 'pin')
            fn = val(node, 'pinfunction') or ''
            if fn.endswith('_' + pin): fn = fn[:-len(pin) - 1]
            pin_net[(ref, pin)] = name
            pin_func[(ref, pin)] = fn
    def on_net(netname, ref, pin):
        if pin is not None:
            return pin_net.get((ref, pin)) == netname
        return any(r == ref and n == netname for (r, p), n in pin_net.items())
    esp_by_name = {}
    for (r, p), fn in pin_func.items():
        if r == ESP_REF: esp_by_name.setdefault(fn, []).append(p)
    def esp_pin(name):
        ps = esp_by_name.get(name, [])
        return ps[0] if len(ps) == 1 else None

    # 0. symbol pin tables vs their source documents
    for i, nm in enumerate(DK_J2):
        check(pin_func.get((ESP_REF, 'J2.%d' % (i + 1))) == nm, 'U20 J2.%d is %s (Espressif DevKitC V4 table)' % (i + 1, nm))
    for i, nm in enumerate(DK_J3):
        check(pin_func.get((ESP_REF, 'J3.%d' % (i + 1))) == nm, 'U20 J3.%d is %s (Espressif DevKitC V4 table)' % (i + 1, nm))
    for n, nm in J12.items():
        check(pin_func.get((JET_REF, str(n))) == nm, 'U10 J12 pin %d is %s (NVIDIA jetson-gpio / J12 pinout)' % (n, nm))

    # 1. firmware constants vs schematic
    src, fw_name = load_firmware(args)
    fw = fw_pins(src)
    print('\nfirmware %s: %s' % (fw_name, ', '.join('%s=%d' % kv for kv in sorted(fw.items()))))
    check(bool(fw), 'firmware defines PIN_* constants')
    for name, gpio in sorted(fw.items()):
        if name not in FW_EXPECT:
            check(False, '%s=%d is in firmware but not in this checker / schematic' % (name, gpio)); continue
        netname, partners = FW_EXPECT[name]
        p = esp_pin('IO%d' % gpio)
        if p is None:
            check(False, '%s: GPIO%d not found on %s' % (name, gpio, ESP_REF)); continue
        actual = pin_net.get((ESP_REF, p))
        if netname is None:
            check(actual is None or actual.startswith('unconnected-'),
                  '%s=GPIO%d (%s %s) is left unconnected (on-board LED)' % (name, gpio, ESP_REF, p))
            continue
        check(actual == netname, '%s=GPIO%d -> %s %s is on net %s (found %s)' % (name, gpio, ESP_REF, p, netname, actual))
        for ref, pp in partners:
            check(on_net(netname, ref, pp), '%s: %s%s is on net %s' % (name, ref, '' if pp is None else ' pin ' + pp, netname))
        others = [q for (r, q), n in pin_net.items() if r == ESP_REF and n == netname and q != p]
        check(not others, '%s: no other ESP32 pin shares net %s %s' % (name, netname, others or ''))
    for name in FW_EXPECT:
        check(name in fw, '%s expected by the schematic is defined in firmware' % name)

    # 2. strapping / flash pins open
    for nm in MUST_BE_OPEN:
        p = esp_pin(nm)
        n = pin_net.get((ESP_REF, p)) if p else None
        check(p is not None and (n is None or n.startswith('unconnected-')), 'ESP32 %s (%s) is left open' % (nm, p))

    # 3. WIRING.md vs firmware and schematic
    wiring = open(args.wiring, encoding='utf-8').read()
    rows = [l for l in wiring.splitlines() if l.startswith('|') and 'PIN_' in l]
    seen = set()
    for row in rows:
        m_pin = re.search(r'`(PIN_\w+)`', row)
        m_gpio = re.search(r'GPIO\s*(\d+)', row)
        if not m_pin or not m_gpio: continue
        name, gpio = m_pin.group(1), int(m_gpio.group(1))
        seen.add(name)
        check(fw.get(name) == gpio, 'WIRING.md %s = GPIO %d matches firmware (%s)' % (name, gpio, fw.get(name)))
        m_cpin = re.search(r'\bPin\s+(\d+)\b', row)
        if name in WIRING_PINREF and m_cpin:
            ref = WIRING_PINREF[name]
            check(on_net(FW_EXPECT[name][0], ref, m_cpin.group(1)),
                  'WIRING.md %s -> %s pin %s is on net %s' % (name, ref, m_cpin.group(1), FW_EXPECT[name][0]))
    for name in fw:
        check(name in seen, 'firmware %s appears in a WIRING.md wire-table row' % name)
    for wref, sref in WIRING_REFMAP.items():
        m = re.search(r'`%s`\s*\(([^)]+)\)' % wref, wiring)
        if not m:
            check(False, 'WIRING.md value for %s not found' % wref); continue
        check(ohms(m.group(1)) == ohms(values.get(sref, '')),
              'WIRING.md %s (%s) = schematic %s (%s)' % (wref, m.group(1).strip(), sref, values.get(sref)))
    m = re.search(r'no_connect.*?:\*\*(.*)', wiring)
    if m:
        gl = []
        for a, b in re.findall(r'GPIO\s*(\d+)(?:\s*[\u2013-]\s*(\d+))?', m.group(1)):
            gl += list(range(int(a), int(b) + 1)) if b else [int(a)]
        for g in gl:
            p = esp_pin(FLASH_NAME.get(g, 'IO%d' % g))
            n = pin_net.get((ESP_REF, p)) if p else None
            check(p is not None and (n is None or n.startswith('unconnected-')), 'WIRING.md strapping GPIO %s is open in schematic' % g)

    # 4. optional Jetson-GPIO block
    for netname, members in JET_EXPECT.items():
        for ref, pp in members:
            check(on_net(netname, ref, pp), 'optional block: %s%s on net %s' % (ref, '' if pp is None else ' pin ' + pp, netname))

    for (ref, pp), via in JET_VIA:
        n = pin_net.get((ref, pp))
        check(n is not None and on_net(n, via, None), 'optional block: %s pin %s connects to %s (net %s)' % (ref, pp, via, n))

    print('\n%d passed, %d failed' % (len(passes), len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
