#!/usr/bin/env python3
"""Task C: tampered-proof corpus generator for the folded fcmps verifier.

Offline: reads h2-accept-parents.jsonl, emits systematically tampered
cases into <corpus>/proofmut-h2/corpus-parm-mut/ with a labels.json
compatible with fork_compare.py's parm-mut mode. No RPC.

Usage: python3 -I proof_mut.py <corpus-dir> <parents.jsonl>
  <corpus-dir> is the corpus data root; output goes to
  <corpus-dir>/proofmut-h2/.
"""
import hashlib
import json
import os
import random
import sys

# ---- copied verbatim from mutant_gen.py (plus its TARGET_LEN and
# ---- write_varint dependency); do not import mutant_gen ----
TARGET_LEN = {1: 51, 2: 32, 3: 33}


def read_varint(b, i):
    v = 0
    s = 0
    while True:
        if i >= len(b):
            raise ValueError("varint past end")
        c = b[i]
        i += 1
        v |= (c & 0x7f) << s
        s += 7
        if s > 63:
            raise ValueError("varint too long")
        if not c & 0x80:
            return v, i


def write_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7f
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def parse_prefix(b):
    """Parse the tx prefix; the rct signature blob is kept as an opaque tail."""
    i = 0
    version, i = read_varint(b, i)
    unlock_time, i = read_varint(b, i)
    vin_count, i = read_varint(b, i)
    vins = []
    for _ in range(vin_count):
        t, i = read_varint(b, i)
        if t != 2:
            raise ValueError("vin type %d at %d" % (t, i))
        amount, i = read_varint(b, i)
        oc, i = read_varint(b, i)
        offsets = []
        for _ in range(oc):
            o, i = read_varint(b, i)
            offsets.append(o)
        ki = b[i:i + 32]
        if len(ki) != 32:
            raise ValueError("k_image short at %d" % i)
        i += 32
        vins.append({"amount": amount, "offsets": offsets, "ki": ki})
    vout_count, i = read_varint(b, i)
    vouts = []
    for _ in range(vout_count):
        amount, i = read_varint(b, i)
        t, i = read_varint(b, i)
        n = TARGET_LEN.get(t)
        if n is None:
            raise ValueError("vout type %d at %d" % (t, i))
        tgt = b[i:i + n]
        if len(tgt) != n:
            raise ValueError("target short at %d" % i)
        i += n
        vouts.append({"amount": amount, "type": t, "target": tgt})
    es, i = read_varint(b, i)
    extra = b[i:i + es]
    if len(extra) != es:
        raise ValueError("extra short at %d" % i)
    i += es
    return {"version": version, "unlock_time": unlock_time, "vins": vins,
            "vouts": vouts, "extra": extra, "tail": b[i:]}


def serialize_prefix(tx):
    o = write_varint(tx["version"]) + write_varint(tx["unlock_time"]) \
        + write_varint(len(tx["vins"]))
    for vin in tx["vins"]:
        o += write_varint(2) + write_varint(vin["amount"]) \
            + write_varint(len(vin["offsets"]))
        for x in vin["offsets"]:
            o += write_varint(x)
        o += vin["ki"]
    o += write_varint(len(tx["vouts"]))
    for vout in tx["vouts"]:
        o += write_varint(vout["amount"]) + write_varint(vout["type"]) \
            + vout["target"]
    o += write_varint(len(tx["extra"])) + tx["extra"] + tx["tail"]
    return bytes(o)

# ---- task C logic ----

BUCKETS = [(1, 1), (2, 2), (3, 4), (5, 8), (9, 16), (17, 32), (33, 64), (65, 128)]


def bucket_counts(all_parents):
    counts = {}
    for p in all_parents:
        n = p["n"]
        for lo, hi in BUCKETS:
            if lo <= n <= hi:
                counts[(lo, hi)] = counts.get((lo, hi), 0) + 1
                break
    return counts


def main():
    corpus_dir, parents_path = sys.argv[1], sys.argv[2]
    out_root = os.path.join(corpus_dir, "proofmut-h2")
    outdir = os.path.join(out_root, "corpus-parm-mut")
    os.makedirs(outdir, exist_ok=True)

    skipped = []
    parents = []
    for line in open(parents_path):
        rec = json.loads(line)
        b = bytes.fromhex(rec["as_hex"])
        try:
            tx = parse_prefix(b)
        except ValueError:
            skipped.append(rec["tx_hash"])
            continue
        if serialize_prefix(tx) != b:
            skipped.append(rec["tx_hash"])
            continue
        L = len(b)
        P = L - len(tx["tail"])
        R = L - P
        n = len(tx["vins"])
        parents.append({"rec": rec, "b": b, "tx": tx, "L": L, "P": P, "R": R, "n": n})

    counts = bucket_counts(parents)

    chosen = []
    for lo, hi in BUCKETS:
        in_bucket = [p for p in parents if lo <= p["n"] <= hi]
        in_bucket.sort(key=lambda p: p["rec"]["tx_hash"])
        chosen.extend(in_bucket[:3])

    cases = []
    counters = {}

    def add(cls, blob, parent, height, mut):
        counters[cls] = counters.get(cls, 0) + 1
        cid = "%s%05d" % (cls, counters[cls])
        open(os.path.join(outdir, cid + ".hex"), "w").write(blob.hex())
        cases.append({
            "id": cid,
            "parent": parent,
            "parent_height": height,
            "mutation": mut,
            "label": None,
            "class": cls,
            "sha256": hashlib.sha256(blob).hexdigest(),
        })

    def flip_bit(buf, off, bit):
        buf = bytearray(buf)
        buf[off] ^= 1 << bit
        return bytes(buf)

    for p in chosen:
        rec, b, L, P, R = p["rec"], p["b"], p["L"], p["P"], p["R"]
        h = rec["height"]
        th = rec["tx_hash"]

        # orig: control
        add("orig", b, th, h, "orig")

        # flip: 64 evenly spread single-bit flips inside the RingCT part
        for i in range(64):
            off = P + (i * R) // 64
            add("flip", flip_bit(b, off, i % 8), th, h,
                "flip off=%d bit=%d" % (off, i % 8))

        # rnd: 32 seeded random single-bit flips inside the RingCT part
        rng = random.Random(int(rec["tx_hash"][:8], 16))
        for _ in range(32):
            off = rng.randrange(P, L)
            bit = rng.randrange(8)
            add("rnd", flip_bit(b, off, bit), th, h,
                "rnd off=%d bit=%d" % (off, bit))

        # set: byte-value pins at 16 offsets, 0x00 and 0xFF each
        for i in range(16):
            off = P + ((2 * i + 1) * R) // 32
            if b[off] != 0x00:
                buf = bytearray(b)
                buf[off] = 0x00
                add("set", bytes(buf), th, h, "set off=%d val=00" % off)
            if b[off] != 0xFF:
                buf = bytearray(b)
                buf[off] = 0xFF
                add("set", bytes(buf), th, h, "set off=%d val=ff" % off)

        # tail: bit 0 flipped in the last 64 bytes
        for j in range(1, 65):
            add("tail", flip_bit(b, L - j, 0), th, h,
                "tail off=%d bit=0" % (L - j))

    # splice: window transplants between chosen parents of identical (L, P, n)
    groups = {}
    for p in chosen:
        groups.setdefault((p["L"], p["P"], p["n"]), []).append(p)
    for key, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        members.sort(key=lambda p: p["rec"]["tx_hash"])
        A, B = members[0], members[1]
        L, P, R = A["L"], A["P"], A["R"]
        for i in range(16):
            off = P + (i * R) // 16
            w = min(64, L - off)
            if A["b"][off:off + w] == B["b"][off:off + w]:
                continue
            blob = A["b"][:off] + B["b"][off:off + w] + A["b"][off + w:]
            add("splice", blob, A["rec"]["tx_hash"], A["rec"]["height"],
                "splice off=%d w=%d from=%s" % (off, w, B["rec"]["tx_hash"]))

    json.dump(cases, open(os.path.join(outdir, "labels.json"), "w"), indent=1)

    # ---- summary ----
    print("=== chosen parents ===")
    for p in chosen:
        print("%s h=%d n=%d L=%d P=%d" % (p["rec"]["tx_hash"][:16],
                                           p["rec"]["height"], p["n"], p["L"], p["P"]))
    print("=== bucket counts available (before choosing, take first 3 each) ===")
    for lo, hi in BUCKETS:
        print("%3d-%3d: %d" % (lo, hi, counts.get((lo, hi), 0)))
    print("=== skipped (round-trip or parse failure) ===")
    for s in skipped:
        print(s)
    print("(none)" if not skipped else "")
    print("=== cases per class ===")
    total = 0
    for cls in ("orig", "flip", "rnd", "set", "tail", "splice"):
        c = counters.get(cls, 0)
        total += c
        print("%-7s %d" % (cls, c))
    print("TOTAL %d" % total)


if __name__ == "__main__":
    main()
