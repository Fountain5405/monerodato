#!/bin/bash
# coordinator driver, runs ON the Atom node (Atom N450, 1 core / 2 threads, 950 MB RAM, HDD). Owner 2026-11-19 ("do #3"):
# rerun G018 (Atom .9 against .8) on the full slow-box window, as on the Q6600 and G6950: from the database popped to
# 3,102,000 until the log passes Height 3,103,452 (block 3,103,451 added). Order B N N B. B = .8 release e7bae3ecf
# (/opt/monero/dot9-B), N = .9 22c1f9ee7 (/opt/monero/dot9-N): the same builds as G018 and the other slow boxes.
# Each run: scratch lmdb copied from the master (sha256 checked), /opt/monero/current -> the arm, the unchanged unit
# (its flags incl. --db-cache-drop stay as they are). Sampling: hub sidecar (block_timing, process_info), pidstat -t -u
# every 5 s, clock/load every 5 min, a 30 s top-hash recorder. After the pass: top hash vs the reference node, 60 s grace, monerod
# stops, sidecar 90 s later.
# At the end (or after an abort) the box goes back to the owner-approved whole .9 sync: a fresh copy of the same master,
# the public .9 tag build, monerod + sidecar started. A scratch lmdb carries the marker .atomw-scratch; only a directory
# with that marker is ever removed. The kept DBs (lmdb.stock-synced-20261111, lmdb.dato7-tip-20261115,
# lmdb.dot8-tip-20261119) are never touched.
set -u
DD=/var/lib/monero/testnet; M=/var/lib/monero/win-master/data.mdb; O=$HOME/n450-win; L=$DD/bitmonero.log
REFA=http://<reference-node>:28089
SHA=7b661486e2e5e05b7fa2d1513e8f6c10eff7b252d1c242b8880177baf73cc47b; STOP_AT=3103452; ORDER="B N N B"
REL9=/opt/monero/v0.19.0.0-beta.3.1-monerodato.9; RUN_MAX=86400; STALL_MAX=10800
declare -A EXE=([B]=184041c30e61ab46 [N]=c44c62f156ef33c6)
KEPT="lmdb.stock-synced-20261111 lmdb.dato7-tip-20261115 lmdb.dot8-tip-20261119"
PS=""; FINISHING=""
lg() { echo "$(date -u +%FT%TZ) $*" | tee -a "$O/driver.log"; }
height() { sudo -n tail -c 3000000 "$L" | awk -v s="$1" '$0 >= s' | grep -a "Height:" | tail -1 | grep -oE "Height: [0-9]+" | grep -oE "[0-9]+$"; }
rpc_wait() { for _ in $(seq 1 300); do r=$(curl -s -m 5 http://127.0.0.1:28081/get_info | grep -oE '"(height|version)": *"?[^,"]+' | tr -d ' \n'); [ -n "$r" ] && { echo "$r"; return 0; }; sleep 2; done; return 1; }
kept_ok() { for k in $KEPT; do sudo -n test -e "$DD/$k/data.mdb" || return 1; done; }
rm_scratch() {  # 0 = no lmdb or scratch removed; 1 = lmdb present without the marker (left alone)
  sudo -n test -e "$DD/lmdb" || return 0
  sudo -n test -e "$DD/lmdb/.atomw-scratch" || return 1
  sudo -n rm -rf "$DD/lmdb"; }
fresh_copy() {  # $1 = marker file name or empty
  sudo -n -u monero mkdir -m 775 "$DD/lmdb" || return 1
  [ -n "$1" ] && { sudo -n -u monero touch "$DD/lmdb/$1" || return 1; }
  sudo -n -u monero cp "$M" "$DD/lmdb/data.mdb" && sudo -n chmod 644 "$DD/lmdb/data.mdb" || return 1
  [ "$(sudo -n sha256sum "$DD/lmdb/data.mdb" | cut -d' ' -f1)" = "$SHA" ]; }
top_hash() { local th hq mine refa; for _ in $(seq 1 10); do th=$(curl -s -m 60 http://127.0.0.1:28081/get_height | grep -oE '"height": *[0-9]+' | grep -oE '[0-9]+$'); [ -n "$th" ] && break; sleep 20; done
  [ -n "$th" ] || { echo "top block none hash  the reference node  match=NO (get_height gave no answer in 10 tries; see hashwatch.txt)"; return; }; th=$((th-1))
  hq='{"jsonrpc":"2.0","id":0,"method":"get_block_header_by_height","params":{"height":'$th'}}'
  mine=$(curl -s -m 60 http://127.0.0.1:28081/json_rpc -d "$hq" | grep -oE '"hash": *"[0-9a-f]{64}"' | grep -oE '[0-9a-f]{64}')
  refa=$(curl -s -m 20 $REFA/json_rpc -d "$hq" | grep -oE '"hash": *"[0-9a-f]{64}"' | grep -oE '[0-9a-f]{64}')
  if [ -n "$mine" ] && [ "$mine" = "$refa" ]; then echo "top block $th hash $mine the reference node $refa match=yes"; else echo "top block $th hash $mine the reference node $refa match=NO"; fi; }
finish() {  # back to the whole .9 sync (owner-approved R3), from a fresh copy of the master
  [ -n "$FINISHING" ] && return 1; FINISHING=1
  [ -n "$PS" ] && kill "$PS" 2>/dev/null
  sudo -n systemctl stop msnm-sidecar; sudo -n systemctl stop monerod
  rm_scratch || { lg "ATOMW_FINISH_FAILED lmdb has no scratch marker; box left stopped"; return 1; }
  kept_ok || { lg "ATOMW_FINISH_FAILED a kept DB is missing; box left stopped"; return 1; }
  fresh_copy "" || { lg "ATOMW_FINISH_FAILED copy of the master; box left stopped"; return 1; }
  sudo -n ln -sfn "$REL9" /opt/monero/current
  local t0; t0=$(date -u +%FT%TZ); sudo -n systemctl start monerod || { lg "ATOMW_FINISH_FAILED start monerod"; return 1; }
  local v; v=$(rpc_wait) || lg "RPC did not answer after the whole-sync start (monerod $(systemctl is-active monerod))"
  sudo -n systemctl start msnm-sidecar
  printf '\n## %s coordinator (driver): Atom full-window B N N B finished; whole .9 sync restarted from the database popped to 3,102,000 (sha 7b661486) with the public .9 tag build (%s), unit unchanged; monerod started %s.\n' "$(date -u +%FT%TZ)" "$REL9" "$t0" >> "$HOME/SERVER-NOTES.md"
  lg "ATOMW_WHOLE9_STARTED $t0 exe $(sha256sum /opt/monero/current/monerod | cut -c1-12) ${v:-}"; }
abort() { lg "ATOMW_ABORT $*"; finish; exit 1; }
mkdir -p "$O"
lg "driver start; order $ORDER; master $(sudo -n stat -c %s "$M") bytes; stop at log Height $STOP_AT; run max $RUN_MAX s; stall max $STALL_MAX s"
systemctl is-active -q monerod && { lg "ATOMW_ABORT monerod is running (prep should have stopped it); nothing changed"; exit 1; }
kept_ok || { lg "ATOMW_ABORT a kept DB is missing; nothing changed"; exit 1; }
[ "$(sudo -n sha256sum "$M" | cut -d' ' -f1)" = "$SHA" ] || { lg "ATOMW_ABORT master sha256; nothing changed"; exit 1; }
for a in B N; do s=$(sha256sum /opt/monero/dot9-$a/monerod | cut -c1-16)
  lg "arm $a: $s $(/opt/monero/dot9-$a/monerod --version | tail -1)"
  [ "$s" = "${EXE[$a]}" ] || { lg "ATOMW_ABORT arm $a exe $s != ${EXE[$a]}; nothing changed"; exit 1; }; done
nohup bash "$O/hashwatch.sh" > /dev/null 2>&1 < /dev/null &
i=0
for a in $ORDER; do
  i=$((i+1)); R="$O/run$i-$a"
  rm_scratch || abort "lmdb has no scratch marker before run $i: not removed"
  lg "run $i arm $a: copy start"
  fresh_copy .atomw-scratch || abort "copy or sha256 of the copy, run $i"
  sudo -n ln -sfn /opt/monero/dot9-$a /opt/monero/current
  S=$(date -u '+%F %T'); sudo -n systemctl start monerod || abort "start monerod, run $i"
  v=$(rpc_wait) || abort "RPC did not answer, run $i"
  sudo -n systemctl start msnm-sidecar
  p=$(systemctl show -p MainPID --value monerod)
  lg "run $i arm $a: monerod started $S UTC pid $p exe $(sha256sum /opt/monero/current/monerod | cut -c1-12) $v"
  LC_ALL=C pidstat -t -u -p "$p" 5 > "$R.pidstat.txt" 2>&1 &
  PS=$!
  n=0; t0=$(date +%s); hl=""; tl=$t0
  while :; do
    sleep 30; n=$((n+1)); h=$(height "$S"); now=$(date +%s)
    [ "$(systemctl is-active monerod)" = active ] || abort "monerod not active in run $i at height ${h:-none}"
    if [ $((n % 10)) -eq 0 ]; then
      { echo "== $(date -u +%FT%TZ) height ${h:-none} load $(cut -d' ' -f1-3 /proc/loadavg) throttle $(cat /sys/devices/system/cpu/cpu[0-9]*/thermal_throttle/core_throttle_count 2>/dev/null | tr '\n' ' ')"
        grep -E '^cpu MHz' /proc/cpuinfo; } >> "$R.clock.txt"
    fi
    [ $((n % 120)) -eq 0 ] && lg "run $i arm $a: at log Height ${h:-none}"
    [ -n "$h" ] && [ "$h" -ge $STOP_AT ] && break
    [ -n "$h" ] && [ "$h" != "$hl" ] && { hl=$h; tl=$now; }
    [ $((now - tl)) -gt $STALL_MAX ] && abort "run $i: no new Height for $STALL_MAX s (last ${hl:-none})"
    [ $((now - t0)) -gt $RUN_MAX ] && abort "run $i over $RUN_MAX s at height ${h:-none}"
  done
  cpu=$(awk '{print $14+$15}' /proc/$p/stat); rss=$(grep RssAnon /proc/$p/status | awk '{print $2}'); sw=$(grep VmSwap /proc/$p/status | awk '{print $2}')
  lg "run $i arm $a: passed Height $h; node cpu ticks $cpu; RssAnon $rss kB; VmSwap $sw kB"
  lg "run $i arm $a: $(top_hash)"
  vf=$(sudo -n bash -c "cat $DD/bitmonero.log-* $L 2>/dev/null" | awk -v s="$S" '$0 >= s' | grep -a -c -E "Failed to verify|verification failed|Maximum packet size")
  lg "run $i arm $a: verify/max-packet lines $vf; grace 60 s before the stop"
  sleep 60
  sudo -n systemctl stop monerod; lg "run $i arm $a: monerod stopped; sidecar stops in 90 s"
  kill $PS 2>/dev/null; PS=""
  sleep 90; sudo -n systemctl stop msnm-sidecar
  lg "run $i arm $a: stopped"
done
finish || exit 1
lg "ATOMW_ALL_DONE"
