#!/usr/bin/env python3
"""Branch census of the out-of-line dalek_ff_group::field::FieldElement bodies in a
static archive. Reads `objdump -d -r -C -w --no-show-raw-insn <archive>` on stdin.
For each function whose demangled name mentions dalek_ff_group::field::FieldElement
as the receiver (`<dalek_ff_group::field::FieldElement as ...>::...` or
`<dalek_ff_group::field::FieldElement>::...`), print: member, instruction count,
conditional jumps with a classification of each, and the call targets.
A conditional jump is classed:
  panic-guard : its target block (up to the next jmp/ret/call) calls a core::panicking fn
  loop        : backward target inside the function
  other       : anything else (to be read by hand)
A last line counts the bodies and the jumps of each class.

Check mode, for the test suite: `ct-scan.py --check [--objdump OBJDUMP] <archive>` runs objdump
itself and exits 1 if any body has a panic guard, or an `other` jump outside the bodies whose
branches are on public data (Debug::fmt, from_elem, random), and 2 if there is no body at all.
x86-64 only.
"""
import re, subprocess, sys

PUBLIC_BRANCHES = ('<FieldElement as core::fmt::Debug>::fmt',
                   '<FieldElement as alloc::vec::spec_from_elem::SpecFromElem>::from_elem',
                   '<FieldElement as ff::Field>::random')
count = {'bodies': 0, 'panic-guard': 0, 'loop': 0, 'other': 0}
unexpected = []

FN = re.compile(r'^([0-9a-f]+) <(.*)>:$')
INS = re.compile(r'^\s*([0-9a-f]+):\s+([a-z][a-z0-9.]*)\s*(.*)$')
REL = re.compile(r'^\s*([0-9a-f]+):\s+(R_X86_64_\S+)\s+(.*)$')
MEMBER = re.compile(r'^(\S+\.o):\s+file format')
JCC = re.compile(r'^j(?!mp$)[a-z]+$')
TGT = re.compile(r'^([0-9a-f]+)\b')

def is_target(name):
    return (name.startswith('<dalek_ff_group::field::FieldElement as ')
            or name.startswith('<dalek_ff_group::field::FieldElement>::')
            or name.startswith('<&dalek_ff_group::field::FieldElement as '))

def report(member, name, ins):
    addrs = {a: i for i, (a, m, o, r) in enumerate(ins)}
    calls, jccs = [], []
    for i, (a, m, o, r) in enumerate(ins):
        if m.startswith('call'):
            calls.append(r or o)
        if JCC.match(m):
            t = TGT.match(o)
            ta = int(t.group(1), 16) if t else None
            cls = 'other'
            if ta is not None and ta <= a and ta in addrs:
                cls = 'loop'
            elif ta is not None and ta in addrs:
                k = addrs[ta]
                for (a2, m2, o2, r2) in ins[k:k + 16]:
                    if m2.startswith('call'):
                        if 'core::panicking' in (r2 or o2):
                            cls = 'panic-guard: ' + re.sub(r'-0x4$', '', (r2 or o2).split('::')[-1])
                        break
                    if m2 in ('ret', 'jmp') or m2.startswith('ud2'):
                        break
            jccs.append((a, m, cls))
    short = name.replace('dalek_ff_group::field::', '')
    count['bodies'] += 1
    for a, m, cls in jccs:
        count[cls.split(':')[0]] += 1
        if cls.startswith('panic-guard') or (cls == 'other' and not short.startswith(PUBLIC_BRANCHES)):
            unexpected.append(f'{short} {a:#x} {m} {cls}')
    print(f'{short}\n  member {member}, {len(ins)} instructions, {len(jccs)} conditional jumps')
    for a, m, cls in jccs:
        print(f'    {a:#x} {m:5s} {cls}')
    cs = sorted(set(re.sub(r'-0x4$', '', c) for c in calls))
    if cs:
        print('  calls: ' + '; '.join(cs))

check = len(sys.argv) > 1 and sys.argv[1] == '--check'
if check:
    argv = sys.argv[2:]
    objdump = 'objdump'
    if len(argv) == 3 and argv[0] == '--objdump':
        objdump, argv = argv[1], argv[2:]
    if len(argv) != 1:
        sys.exit('usage: ct-scan.py --check [--objdump OBJDUMP] <archive>')
    lines = subprocess.run([objdump, '-d', '-r', '-C', '-w', '--no-show-raw-insn', argv[0]],
                           capture_output=True, text=True, check=True).stdout.splitlines()
else:
    lines = sys.stdin

member, name, ins = None, None, []
for line in lines:
    line = line.rstrip('\n')
    mm = MEMBER.match(line)
    if mm:
        member = mm.group(1)
        continue
    fm = FN.match(line)
    if fm:
        if name and is_target(name):
            report(member, name, ins)
        name, ins = fm.group(2), []
        continue
    if name is None:
        continue
    rm = REL.match(line)
    if rm and ins:
        a, m, o, _ = ins[-1]
        ins[-1] = (a, m, o, rm.group(3))
        continue
    im = INS.match(line)
    if im:
        ins.append((int(im.group(1), 16), im.group(2), im.group(3), None))
if name and is_target(name):
    report(member, name, ins)
print(f"TOTAL {count['bodies']} FieldElement bodies; conditional jumps: panic-guard {count['panic-guard']}, "
      f"loop {count['loop']}, other {count['other']}")
if check:
    for u in unexpected:
        print('UNEXPECTED ' + u)
    if count['bodies'] == 0:
        print('FAIL: no FieldElement body in the input')
        sys.exit(2)
    if unexpected:
        print('FAIL: a panic guard or an unexpected branch in a FieldElement body')
        sys.exit(1)
    print('PASS')
