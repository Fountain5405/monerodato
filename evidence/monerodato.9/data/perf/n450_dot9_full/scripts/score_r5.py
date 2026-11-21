# Per-run figures for Atom R5 (full window), same method as the Q6600/G6950 .9 rows: monerod start -> first add of
# block 3,103,451 (log Height 3,103,452) for wall; node CPU from the driver's pass reading (ticks/100); peaks of
# RssAnon/swap and host iowait / PSI io full over start..that add; gaps between consecutive first adds (stall check).
# Usage: python3 -I score_r5.py <export dir> <driver.log>
import csv, datetime as dt, re, statistics as st, sys
E, DL = sys.argv[1], sys.argv[2]; H0, H1 = 3102001, 3103451
P = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
log = open(DL).read()
starts = {int(m[0]): (m[1], P(m[2].replace(' ', 'T') + '+00:00')) for m in re.findall(r'run (\d) arm (\w): monerod started (\S+ \S+) UTC', log)}
ticks = {int(m[0]): int(m[1]) / 100 for m in re.findall(r'run (\d) arm \w: passed Height \d+; node cpu ticks (\d+)', log)}
match = {int(m[0]): m[1] for m in re.findall(r'run (\d) arm \w: top block .*match=(\w+)', log)}
R = {}
print("| run | arm | start (UTC) | wall to block 3,103,451 | node CPU | peak RssAnon | peak swap | host iowait | PSI io full | longest gap between adds | gaps > 10 min | hash = reference node |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
for i, (arm, t0) in sorted(starts.items()):
    pre = f"{E}/n450_r5_run{i}-{arm}_"
    bt = {int(r['height']): r for r in csv.DictReader(open(pre + 'block_timing.csv'))}
    tt = lambda h: P(bt[h]['log_time'] or bt[h]['time'])
    t1 = tt(H1)
    hs_ = sorted(bt); seq = [t0] + [tt(h) for h in hs_]
    gaps = [b - a for a, b in zip(seq, seq[1:])]
    pi = [r for r in csv.DictReader(open(pre + 'process_info.csv')) if t0 <= P(r['time']) <= t1]
    hs = [r for r in csv.DictReader(open(pre + 'host_sample.csv')) if t0 <= P(r['time']) <= t1]
    f = lambda r, k: float(r[k] or 0)
    tot = lambda r: sum(f(r, k) for k in ('cpu_user', 'cpu_nice', 'cpu_system', 'cpu_idle', 'cpu_iowait', 'cpu_irq', 'cpu_softirq'))
    iow = 100 * (f(hs[-1], 'cpu_iowait') - f(hs[0], 'cpu_iowait')) / (tot(hs[-1]) - tot(hs[0]))
    psi = (f(hs[-1], 'psi_io_full_us') - f(hs[0], 'psi_io_full_us')) / 1e6
    rss = max(f(r, 'mem_rss_anon') for r in pi) / 2**20; sw = max(f(r, 'mem_swap') for r in pi) / 2**20
    R[i] = dict(arm=arm, wall=t1 - t0, cpu=ticks[i], rss=rss, sw=sw)
    hm = lambda s: f"{int(s // 3600)} h {int(s % 3600 // 60):02d} min {int(s % 60):02d} s"
    print(f"| {i} | {arm} | {dt.datetime.fromtimestamp(t0, dt.timezone.utc):%m-%d %H:%M:%S} | {t1 - t0:,.0f} s ({hm(t1 - t0)}) | {ticks[i]:,.0f} s | "
          f"{rss:,.1f} MiB | {sw:,.1f} MiB | {iow:.1f} % | {psi:,.0f} s | {max(gaps):,.0f} s | {sum(g > 600 for g in gaps)} | {match.get(i, '?')} |")
    if len(bt) != H1 - H0 + 1: print(f"  run {i}: {H1 - H0 + 1 - len(bt)} heights missing in the export")
for k in ('wall', 'cpu', 'rss'):
    B = [r[k] for r in R.values() if r['arm'] == 'B']; N = [r[k] for r in R.values() if r['arm'] == 'N']
    ov = not (max(N) < min(B) or min(N) > max(B))
    print(f"{k}: B {min(B):,.1f}..{max(B):,.1f} (mean {st.mean(B):,.1f})  N {min(N):,.1f}..{max(N):,.1f} (mean {st.mean(N):,.1f})  "
          f"N vs B {100 * (st.mean(N) / st.mean(B) - 1):+.1f}%  ranges {'OVERLAP: no measurable change' if ov else 'do not overlap'}")
