# Export the hub's tables for the Atom node for the four R5 runs (full window, B N N B; B = .8 e7bae3ecf, N = .9 22c1f9ee7).
# Run windows (monerod start .. stopped) come from the box's driver.log. Block window: blocks 3,102,001-3,103,451
# (log Height 3,102,002-3,103,452), first add of each height only.
# Usage: python3 -I export_r5.py <driver.log> <outdir> <monitor parquet dir> <node id>
import pyarrow.dataset as ds, pyarrow.compute as pc, datetime as dt, csv, re, sys
U = dt.timezone.utc; DL, OUT, P, NODE = sys.argv[1], sys.argv[2], sys.argv[3].rstrip('/') + '/', sys.argv[4]
H0, H1 = 3102001, 3103451
log = open(DL).read()
starts = {int(m[0]): (m[1], dt.datetime.fromisoformat(m[2].replace(' ', 'T')).replace(tzinfo=U))
          for m in re.findall(r'run (\d) arm (\w): monerod started (\S+ \S+) UTC', log)}
stops = {int(i): dt.datetime.fromisoformat(ts.replace('Z', '+00:00'))
         for ts, i in re.findall(r'^(\S+) run (\d) arm \w: stopped$', log, re.M)}
RUNS = [(f"run{i}-{starts[i][0]}", starts[i][1], stops[i]) for i in sorted(starts) if i in stops]
def tz(t): return t if t.tzinfo else t.replace(tzinfo=U)
DATES = ['2026-11-19', '2026-11-20', '2026-11-21']
N = (pc.field('node_id') == NODE) & pc.field('date').isin(DATES)
COLS = {'block_timing': ['time', 'log_time', 'height', 'coinbase_weight', 'cumulative_weight', 'block_processing_ms', 'target_ms', 'longhash_ms', 't1_ms', 't2_ms', 't3_ms', 't_exists_ms', 't_pool_ms', 't_checktx_ms', 't_dblspnd_ms', 'tac_ms', 'vmt_ms', 'addblock_ms', 'advance_tree_ms', 'total_ms'],
        'process_info': ['time', 'pid', 'cpu_time_user', 'cpu_time_system', 'num_threads', 'mem_rss_anon', 'mem_rss_file', 'mem_swap', 'majflt', 'minflt', 'io_read_bytes', 'io_write_bytes', 'voluntary_ctxt_switches', 'nonvoluntary_ctxt_switches'],
        'host_sample': ['time', 'cpu_user', 'cpu_nice', 'cpu_system', 'cpu_idle', 'cpu_iowait', 'cpu_irq', 'cpu_softirq', 'ctxt', 'procs_running', 'procs_blocked', 'mem_avail_kb', 'cached_kb', 'dirty_kb', 'load1', 'pgmajfault', 'psi_cpu_some_us', 'psi_io_some_us', 'psi_io_full_us', 'psi_memory_some_us', 'psi_memory_full_us']}
tabs = {t: ds.dataset(P + t, partitioning='hive').to_table(filter=N, columns=c).to_pylist() for t, c in COLS.items()}
for name, a, b in RUNS:
    for t, c in COLS.items():
        rows = [r for r in tabs[t] if a <= tz(r['time']) <= b + dt.timedelta(seconds=10)]
        if t == 'block_timing':
            first = {}
            for r in sorted(rows, key=lambda r: r['time']):
                if H0 <= r['height'] <= H1 and r['height'] not in first: first[r['height']] = r
            rows = [first[h] for h in sorted(first)]
        else:
            rows.sort(key=lambda r: r['time'])
        with open(f"{OUT}/n450_r5_{name}_{t}.csv", 'w', newline='') as f:
            w = csv.writer(f); w.writerow(c)
            for r in rows: w.writerow([r[k].isoformat() if hasattr(r[k], 'isoformat') else r[k] for k in c])
        extra = ''
        if t == 'block_timing':
            miss = [h for h in range(H0, H1 + 1) if h not in first]
            extra = f" heights {rows[0]['height'] if rows else None}..{rows[-1]['height'] if rows else None} missing {len(miss)}"
        if t == 'process_info' and rows:
            extra = ' pids ' + ' '.join(sorted({str(r['pid']) for r in rows}))
        print(f"{name} {a:%m-%d %H:%M:%S}..{b:%m-%d %H:%M:%S} {t}: {len(rows)} rows{extra}")
