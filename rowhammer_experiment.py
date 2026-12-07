import argparse
import os
import random
import tempfile
import ramulator

# --- DRAM Geometry matching DDR4_8Gb_x8 under RoBaRaCoCh ---
# Bits [5:0]   = 64B cache-line offset (6 bits)
# Bits [12:6]  = 128 column bursts per 8KB row (7 bits)
# Bits [16:13] = 16 banks across 4 bank groups (4 bits)
# Bits [32:17] = 65,536 rows per bank (16 bits)
NUM_BANKS = 16
PAGES_PER_ROW = 2          # 4KB OS page inside an 8KB DRAM row
CACHELINES_PER_PAGE = 64   # 4KB / 64B

# --- Paper Parameters (Section 4.5 & Section 6.1) ---
SUBARRAY_ROWS = 512
FSSI_PART_ROWS = 64
GUARD_ROWS = 4             # 4 guard rows on each side
BLAST_RADIUS = 4


def encode_phys_addr(bank: int, row: int, page_slot: int, cl_offset: int) -> int:
    col = page_slot * CACHELINES_PER_PAGE + cl_offset
    return (row << 17) | (bank << 13) | (col << 6)


class BaseAllocator:
    """Conventional bank-interleaved allocation (no isolation)."""
    def __init__(self):
        self.next_bank = 0
        self.bank_row = [0] * NUM_BANKS
        self.bank_slot = [0] * NUM_BANKS
        self.page_map = {}

    def allocate(self, domain: int, vpage: int, is_conf: bool):
        key = (domain, vpage)
        if key not in self.page_map:
            b = self.next_bank
            self.next_bank = (self.next_bank + 1) % NUM_BANKS
            r, s = self.bank_row[b], self.bank_slot[b]
            self.bank_slot[b] += 1
            if self.bank_slot[b] == PAGES_PER_ROW:
                self.bank_slot[b] = 0
                self.bank_row[b] += 1
            self.page_map[key] = (b, r, s, is_conf)
        return self.page_map[key]

    def capacity_stats(self):
        used_rows = len({(b, r) for b, r, _, _ in self.page_map.values()})
        return used_rows, 0, 0


class SIAllocator:
    """Subarray Isolation: each domain gets dedicated 512-row subarrays."""
    def __init__(self):
        self.next_bank = 0
        self.bank_next_sa = [0] * NUM_BANKS
        self.domain_active = {}
        self.allocated_sas = []
        self.page_map = {}

    def _new_subarray(self):
        b = self.next_bank
        self.next_bank = (self.next_bank + 1) % NUM_BANKS
        sa = self.bank_next_sa[b]
        self.bank_next_sa[b] += 1
        self.allocated_sas.append((b, sa))
        return b, sa, 0, 0

    def allocate(self, domain: int, vpage: int, is_conf: bool):
        key = (domain, vpage)
        if key not in self.page_map:
            if domain not in self.domain_active:
                self.domain_active[domain] = self._new_subarray()
            b, sa, roff, slot = self.domain_active[domain]
            if roff >= SUBARRAY_ROWS:
                b, sa, roff, slot = self._new_subarray()
            row = sa * SUBARRAY_ROWS + roff
            self.page_map[key] = (b, row, slot, is_conf)
            slot += 1
            if slot == PAGES_PER_ROW:
                slot, roff = 0, roff + 1
            self.domain_active[domain] = (b, sa, roff, slot)
        return self.page_map[key]

    def capacity_stats(self):
        used_rows = len({(b, r) for b, r, _, _ in self.page_map.values()})
        total_rows = len(self.allocated_sas) * SUBARRAY_ROWS
        return used_rows, total_rows - used_rows, 0


class SSIAllocator:
    """Selective Subarray Isolation: only confidential pages get isolated subarrays."""
    def __init__(self):
        self.next_bank = 0
        self.bank_next_sa = [0] * NUM_BANKS
        self.conf_active = {}
        self.norm_banks = {}
        self.norm_next_bank = 0
        self.allocated_sas = []
        self.page_map = {}

    def _claim_subarray(self, bank=None):
        if bank is None:
            bank = self.next_bank
            self.next_bank = (self.next_bank + 1) % NUM_BANKS
        sa = self.bank_next_sa[bank]
        self.bank_next_sa[bank] += 1
        self.allocated_sas.append((bank, sa))
        return bank, sa

    def allocate(self, domain: int, vpage: int, is_conf: bool):
        key = (domain, vpage)
        if key not in self.page_map:
            if is_conf:
                if domain not in self.conf_active or self.conf_active[domain][2] >= SUBARRAY_ROWS:
                    b, sa = self._claim_subarray()
                    self.conf_active[domain] = (b, sa, 0, 0)
                b, sa, roff, slot = self.conf_active[domain]
                row = sa * SUBARRAY_ROWS + roff
                self.page_map[key] = (b, row, slot, True)
                slot += 1
                if slot == PAGES_PER_ROW:
                    slot, roff = 0, roff + 1
                self.conf_active[domain] = (b, sa, roff, slot)
            else:
                b = self.norm_next_bank
                self.norm_next_bank = (self.norm_next_bank + 1) % NUM_BANKS
                if b not in self.norm_banks or self.norm_banks[b][1] >= SUBARRAY_ROWS:
                    _, sa = self._claim_subarray(bank=b)
                    self.norm_banks[b] = (sa, 0, 0)
                sa, roff, slot = self.norm_banks[b]
                row = sa * SUBARRAY_ROWS + roff
                self.page_map[key] = (b, row, slot, False)
                slot += 1
                if slot == PAGES_PER_ROW:
                    slot, roff = 0, roff + 1
                self.norm_banks[b] = (sa, roff, slot)
        return self.page_map[key]

    def capacity_stats(self):
        used_rows = len({(b, r) for b, r, _, _ in self.page_map.values()})
        total_rows = len(self.allocated_sas) * SUBARRAY_ROWS
        return used_rows, total_rows - used_rows, 0


class FSSIAllocator:
    """Finer SSI: 64-row partitions interleaved across banks with 4 guard rows per side."""
    def __init__(self):
        self.next_bank = 0
        self.bank_next_part = [0] * NUM_BANKS
        self.conf_active = {}
        self.norm_banks = {}
        self.norm_next_bank = 0
        self.conf_parts = []
        self.norm_parts = []
        self.page_map = {}

    def _claim_partition(self, is_conf: bool, bank=None):
        if bank is None:
            bank = self.next_bank
            self.next_bank = (self.next_bank + 1) % NUM_BANKS
        p = self.bank_next_part[bank]
        self.bank_next_part[bank] += 1
        if is_conf:
            self.conf_parts.append((bank, p))
        else:
            self.norm_parts.append((bank, p))
        return bank, p

    def allocate(self, domain: int, vpage: int, is_conf: bool):
        key = (domain, vpage)
        if key not in self.page_map:
            if is_conf:
                usable_end = FSSI_PART_ROWS - GUARD_ROWS
                if domain not in self.conf_active or self.conf_active[domain][2] >= usable_end:
                    b, p = self._claim_partition(is_conf=True)
                    self.conf_active[domain] = (b, p, GUARD_ROWS, 0)
                b, p, roff, slot = self.conf_active[domain]
                row = p * FSSI_PART_ROWS + roff
                self.page_map[key] = (b, row, slot, True)
                slot += 1
                if slot == PAGES_PER_ROW:
                    slot, roff = 0, roff + 1
                self.conf_active[domain] = (b, p, roff, slot)
            else:
                b = self.norm_next_bank
                self.norm_next_bank = (self.norm_next_bank + 1) % NUM_BANKS
                if b not in self.norm_banks or self.norm_banks[b][1] >= FSSI_PART_ROWS:
                    _, p = self._claim_partition(is_conf=False, bank=b)
                    self.norm_banks[b] = (p, 0, 0)
                p, roff, slot = self.norm_banks[b]
                row = p * FSSI_PART_ROWS + roff
                self.page_map[key] = (b, row, slot, False)
                slot += 1
                if slot == PAGES_PER_ROW:
                    slot, roff = 0, roff + 1
                self.norm_banks[b] = (p, roff, slot)
        return self.page_map[key]

    def capacity_stats(self):
        used_rows = len({(b, r) for b, r, _, _ in self.page_map.values()})
        guard_rows = len(self.conf_parts) * (2 * GUARD_ROWS)
        total_rows = (len(self.conf_parts) + len(self.norm_parts)) * FSSI_PART_ROWS
        frag_rows = total_rows - used_rows - guard_rows
        return used_rows, frag_rows, guard_rows


def audit_rowhammer_isolation(page_map):
    """Count confidential rows within BLAST_RADIUS of another domain in the same subarray."""
    by_subarray = {}
    for (dom, _), (b, r, _, is_conf) in page_map.items():
        sa = r // SUBARRAY_ROWS
        by_subarray.setdefault((b, sa), []).append((r, dom, is_conf))

    violations = 0
    for entries in by_subarray.values():
        conf_rows = [(r, d) for r, d, c in entries if c]
        for cr, cd in conf_rows:
            if any(od != cd and abs(cr - orow) <= BLAST_RADIUS for orow, od, _ in entries):
                violations += 1
    return violations


def generate_interleaved_workload(num_domains, pages_per_domain, accesses_per_domain, conf_ratio, seed=42):
    """Generate a 4-domain interleaved memory stream (75% LD, 25% ST)."""
    rng = random.Random(seed)
    conf_flags = {}
    per_domain = []
    for d in range(num_domains):
        num_conf = int(pages_per_domain * conf_ratio)
        conf_set = set(rng.sample(range(pages_per_domain), num_conf))
        for p in range(pages_per_domain):
            conf_flags[(d, p)] = (p in conf_set)

        reqs = []
        while len(reqs) < accesses_per_domain:
            vpage = rng.randrange(pages_per_domain)
            burst = rng.randint(2, 5)
            base_cl = rng.randrange(CACHELINES_PER_PAGE - burst)
            for k in range(burst):
                if len(reqs) >= accesses_per_domain:
                    break
                op = "ST" if rng.random() < 0.25 else "LD"
                reqs.append((op, d, vpage, base_cl + k))
        per_domain.append(reqs)

    # Interleave requests across the 4 domains to emulate concurrent multi-core traffic
    merged = []
    for step in range(accesses_per_domain):
        for d in range(num_domains):
            merged.append(per_domain[d][step])
    return merged, conf_flags


def run_strategy(name, allocator, requests, conf_flags):
    with tempfile.TemporaryDirectory() as tmpdir:
        trace_path = os.path.join(tmpdir, f"{name}.trace")
        with open(trace_path, "w") as f:
            for op, d, vpage, cl in requests:
                b, r, slot, _ = allocator.allocate(d, vpage, conf_flags[(d, vpage)])
                phys = encode_phys_addr(b, r, slot, cl)
                f.write(f"{op} {phys}\n")

        violations = audit_rowhammer_isolation(allocator.page_map)
        used_r, frag_r, guard_r = allocator.capacity_stats()
        tot_r = max(1, used_r + frag_r + guard_r)

        frontend = ramulator.frontend.LoadStoreTrace(
            clock_ratio=8,
            path=trace_path,
        )
        ddr4 = ramulator.dram.DDR4(
            org_preset="DDR4_8Gb_x8",
            timing_preset="DDR4_2400R",
            rank=1,
            verbose=False,
        )
        ctrl = ramulator.controller.GenericDDR(
            dram=ddr4,
            scheduler=ramulator.scheduler.FRFCFS(),
            refresh_manager=ramulator.refresh_manager.AllBank(),
            row_policy=ramulator.row_policy.Open(),
            addr_mapper=ramulator.addr_mapper.RoBaRaCoCh(),
        )
        mem = ramulator.memory_system.GenericDRAM(
            clock_ratio=3,
            controllers=[ctrl],
            channel_mapper=ramulator.channel_mapper.CacheLineInterleave(),
        )

        sim = ramulator.Simulation(frontend, mem)
        sim.run()
        cs = sim.stats["memory_system"]["controller"]

        hits = cs["row_hits"]
        misses = cs["row_misses"]
        conflicts = cs["row_conflicts"]
        total_ops = max(1, hits + misses + conflicts)

        return {
            "name": name,
            "cycles": cs["cycles"],
            "avg_lat": cs["avg_read_latency"],
            "hit_rate": 100.0 * hits / total_ops,
            "conflict_rate": 100.0 * conflicts / total_ops,
            "violations": violations,
            "frag_pct": 100.0 * frag_r / tot_r,
            "guard_pct": 100.0 * guard_r / tot_r,
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--conf", type=float, default=0.20, help="Fraction of confidential pages (e.g. 0.1, 0.2, 0.5)")
    parser.add_argument("--pages", type=int, default=1200, help="Virtual pages per domain (4KB each)")
    parser.add_argument("--accesses", type=int, default=25000, help="Memory accesses per domain")
    args = parser.parse_args()

    print(f"Generating 4-domain workload ({int(args.conf * 100)}% confidential, {args.pages} pages/domain)...")
    requests, conf_flags = generate_interleaved_workload(4, args.pages, args.accesses, args.conf)

    configs = [
        ("Baseline", BaseAllocator()),
        ("SI",       SIAllocator()),
        ("SSI",      SSIAllocator()),
        ("FSSI",     FSSIAllocator()),
    ]

    results = []
    for name, alloc in configs:
        print(f"Running {name}...")
        results.append(run_strategy(name, alloc, requests, conf_flags))

    base_cycles = results[0]["cycles"]
    print("\n" + "=" * 96)
    print(f"{'Strategy':<10} {'Cycles':>10} {'NormPerf':>9} {'AvgLat':>8} {'Hit%':>7} {'Conf%':>7} {'Frag%':>7} {'Guard%':>7} {'RH_Viol':>8}")
    print("-" * 96)
    for r in results:
        norm_perf = base_cycles / max(1, r["cycles"])
        print(
            f"{r['name']:<10} {r['cycles']:>10} {norm_perf:>9.3f} {r['avg_lat']:>8.1f} "
            f"{r['hit_rate']:>6.1f}% {r['conflict_rate']:>6.1f}% "
            f"{r['frag_pct']:>6.1f}% {r['guard_pct']:>6.1f}% {r['violations']:>8}"
        )
    print("=" * 96)


if __name__ == "__main__":
    main()
