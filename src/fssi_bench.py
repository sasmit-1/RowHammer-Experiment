import argparse
import os
import random
import tempfile
import ramulator
from afssi import AFSSIAllocator

# --- DRAM Geometry matching DDR4_8Gb_x8 under RoBaRaCoCh ---
NUM_BANKS = 16
PAGES_PER_ROW = 2          # 4KB OS page inside an 8KB DRAM row
CACHELINES_PER_PAGE = 64   # 4KB / 64B

# --- Paper Parameters (Section 4.5 & Section 6.1) ---
SUBARRAY_ROWS = 512
FSSI_PART_ROWS = 64
GUARD_ROWS = 4             # 4 guard rows on each side
BLAST_RADIUS = 4
TRH = 500                  # RowHammer threshold used in Section 6.1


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


def estimate_ddr4_energy_nJ(cs):
    """Analytical Micron TN-40-07 DDR4-2400 (8Gb x8, 1 rank = 8 chips, 1.2V) energy in nJ."""
    cycles = cs["cycles"]
    acts = cs["row_misses"] + cs["row_conflicts"]
    rds = cs["num_read_reqs"]
    wrs = cs["num_write_reqs"]
    refs = cycles / 9363.0  # nREFI = 9363 nCK for DDR4-2400R

    e_bg  = cycles * 0.320   # Background standby (~40 mA/chip * 1.2V * 0.833ns * 8 chips)
    e_act = acts   * 6.600   # ACT + PRE dynamic energy per row activation
    e_rd  = rds    * 3.200   # Read burst energy (4 nCK)
    e_wr  = wrs    * 3.000   # Write burst energy (4 nCK)
    e_ref = refs   * 673.0   # All-bank refresh energy (nRFC = 421 nCK)
    return e_bg + e_act + e_rd + e_wr + e_ref


def generate_workload(mode, accesses_per_domain, conf_ratio, seed=42):
    rng = random.Random(seed)
    conf_flags = {}

    if mode == "uniform":
        domain_specs = [(4000, conf_ratio, "uniform") for _ in range(4)]
    elif mode == "hetero":
        # Heterogeneous domains: varying footprint sizes, secret ratios, and hot-row skew
        domain_specs = [
            (1200, 0.05, "hot"),     # Small service, tiny secret footprint (5%)
            (3000, 0.15, "uniform"), # Medium app, moderate secrets (15%)
            (5000, 0.35, "hot"),     # Large memory-intensive app, high secrets (35%)
            (2400, 0.25, "uniform"), # Medium app, 25% secrets
        ]
    elif mode == "attack":
        # 3 benign domains + 1 RowHammer attacker hammering alternating rows past T_RH=500
        domain_specs = [
            (2500, 0.20, "uniform"),
            (3500, 0.20, "hot"),
            (2000, 0.20, "uniform"),
            (64,   0.00, "hammer"),  # Unprivileged attacker hammering its own pages
        ]
    elif mode == "micro":
        domain_specs = [
            (400, 0.05, "hot"), (600, 0.08, "uniform"),
            (300, 0.10, "hot"), (500, 0.04, "uniform"),
            (800, 0.06, "hot"), (250, 0.12, "uniform"),
            (450, 0.05, "uniform"), (350, 0.08, "hot"),
        ]
    else:
        raise ValueError(f"Unknown workload mode: {mode}")

    per_dom = (accesses_per_domain * 4) // len(domain_specs)
    per_domain = []
    for d, (num_pages, c_ratio, pattern) in enumerate(domain_specs):
        num_conf = int(num_pages * c_ratio)
        conf_set = set(rng.sample(range(num_pages), num_conf))
        for p in range(num_pages):
            conf_flags[(d, p)] = (p in conf_set)

        reqs = []
        if pattern == "hammer":
            # Cycle across 16 pages so accesses continuously force row conflicts in the same banks
            aggressors = [i for i in range(0, min(num_pages, 64), 2)]
            idx = 0
            while len(reqs) < per_dom:
                vpage = aggressors[idx % len(aggressors)]
                reqs.append(("LD", d, vpage, 0))
                idx += 1
        elif pattern == "hot":
            # 40% of traffic targets a hot 2% subset of pages (triggers high row activations)
            hot_pages = list(range(max(8, num_pages // 50)))
            while len(reqs) < per_dom:
                if rng.random() < 0.40:
                    vpage = rng.choice(hot_pages)
                    reqs.append(("LD", d, vpage, rng.randrange(CACHELINES_PER_PAGE)))
                else:
                    vpage = rng.randrange(num_pages)
                    burst = rng.randint(2, 5)
                    base_cl = rng.randrange(CACHELINES_PER_PAGE - burst)
                    for k in range(burst):
                        if len(reqs) >= per_dom:
                            break
                        op = "ST" if rng.random() < 0.25 else "LD"
                        reqs.append((op, d, vpage, base_cl + k))
        else:
            while len(reqs) < per_dom:
                vpage = rng.randrange(num_pages)
                burst = rng.randint(2, 5)
                base_cl = rng.randrange(CACHELINES_PER_PAGE - burst)
                for k in range(burst):
                    if len(reqs) >= per_dom:
                        break
                    op = "ST" if rng.random() < 0.25 else "LD"
                    reqs.append((op, d, vpage, base_cl + k))
        per_domain.append(reqs)

    merged = []
    for step in range(per_dom):
        for d in range(len(domain_specs)):
            merged.append(per_domain[d][step])
    return merged, conf_flags


def run_strategy(name, allocator, requests, conf_flags, plugin_kind=None):
    with tempfile.TemporaryDirectory() as tmpdir:
        trace_path = os.path.join(tmpdir, f"{name}.trace")
        with open(trace_path, "w") as f:
            for op, d, vpage, cl in requests:
                b, r, slot, _ = allocator.allocate(d, vpage, conf_flags[(d, vpage)])
                phys = encode_phys_addr(b, r, slot, cl)
                f.write(f"{op} {phys}\n")

        violations = 0 if plugin_kind else audit_rowhammer_isolation(allocator.page_map)
        used_r, frag_r, guard_r = allocator.capacity_stats()
        tot_r = max(1, used_r + frag_r + guard_r)

        plugins = []
        dram_cls = ramulator.dram.DDR4
        mapper = ramulator.addr_mapper.RoBaRaCoCh()
        if plugin_kind == "AQUA":
            mapper = ramulator.addr_mapper.RITAddrMapper(
                reserved_rows_per_bank=2800,
                addr_mapper=ramulator.addr_mapper.RoBaRaCoCh(),
            )
            plugins.append(
                ramulator.controller_plugin.AQUA(
                    num_art_entries=2800,
                    num_fpt_entries=2800,
                    num_qrows_per_bank=2800,
                    art_threshold=TRH,
                    reset_period_ns=64000000,
                )
            )
        elif plugin_kind == "Graphene":
            dram_cls = ramulator.dram.DDR4_VRR
            plugins.append(
                ramulator.controller_plugin.Graphene(
                    num_table_entries=3000,
                    activation_threshold=TRH,
                    reset_period_ns=64000000,
                )
            )

        try:
            frontend = ramulator.frontend.LoadStoreTrace(
                clock_ratio=8,
                path=trace_path,
            )
            ddr4 = dram_cls(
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
                addr_mapper=mapper,
                controller_plugins=plugins,
            )
            mem = ramulator.memory_system.GenericDRAM(
                clock_ratio=3,
                controllers=[ctrl],
                channel_mapper=ramulator.channel_mapper.CacheLineInterleave(),
            )
            sim = ramulator.Simulation(frontend, mem)
            sim.run()
        except Exception as exc:
            print(f"  [!] {name} skipped due to plugin/DRAM mismatch: {exc}")
            return None

        cs = sim.stats["memory_system"]["controller"]
        hits = cs["row_hits"]
        misses = cs["row_misses"]
        conflicts = cs["row_conflicts"]
        total_ops = max(1, hits + misses + conflicts)
        energy_nj = estimate_ddr4_energy_nJ(cs)

        # Capture any plugin mitigation stats if reported by Ramulator
        extra_keys = {k: v for k, v in cs.items() if any(t in k.lower() for t in ("aqua", "graphene", "vrr", "migrat", "mitig", "quarantine", "swap", "plugin"))}

        return {
            "name": name,
            "cycles": cs["cycles"],
            "avg_lat": cs["avg_read_latency"],
            "energy_nj": energy_nj,
            "hit_rate": 100.0 * hits / total_ops,
            "frag_pct": 100.0 * frag_r / tot_r,
            "guard_pct": 100.0 * guard_r / tot_r,
            "waste_pct": 100.0 * (frag_r + guard_r) / tot_r,
            "violations": violations,
            "extra": extra_keys,
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workload", choices=["hetero", "attack", "micro", "uniform"], default="hetero")
    parser.add_argument("--conf", type=float, default=0.20, help="Confidential ratio (used in uniform mode)")
    parser.add_argument("--accesses", type=int, default=40000, help="Memory accesses per domain")
    parser.add_argument("--trh", type=int, default=500, help="RowHammer activation threshold")
    args = parser.parse_args()
    global TRH
    TRH = args.trh

    print(f"Generating '{args.workload}' 4-domain workload ({args.accesses * 4:,} total requests)...")
    requests, conf_flags = generate_workload(args.workload, args.accesses, args.conf)

    configs = [
        ("Baseline", BaseAllocator(), None),
        ("AQUA",     BaseAllocator(), "AQUA"),
        ("Graphene", BaseAllocator(), "Graphene"),
        ("SI",       SIAllocator(),   None),
        ("SSI",      SSIAllocator(),  None),
        ("FSSI",     FSSIAllocator(),  None),
        ("AFSSI",    AFSSIAllocator(), None),
    ]

    results = []
    for name, alloc, pkind in configs:
        print(f"Running {name}...")
        res = run_strategy(name, alloc, requests, conf_flags, plugin_kind=pkind)
        if res:
            results.append(res)

    base_cycles = results[0]["cycles"]
    base_energy = results[0]["energy_nj"]

    print("\n" + "=" * 102)
    print(f"Workload: {args.workload.upper()} | T_RH = {TRH} | Blast Radius = {BLAST_RADIUS}")
    print("-" * 102)
    print(f"{'Strategy':<10} {'Cycles':>10} {'NormPerf':>9} {'AvgLat':>8} {'NormEnrg':>9} {'Hit%':>7} {'Frag%':>7} {'Guard%':>7} {'Waste%':>7} {'RH_Viol':>8}")
    print("-" * 102)
    for r in results:
        norm_perf = base_cycles / max(1, r["cycles"])
        norm_enrg = r["energy_nj"] / max(1e-9, base_energy)
        print(
            f"{r['name']:<10} {r['cycles']:>10} {norm_perf:>9.3f} {r['avg_lat']:>8.1f} "
            f"{norm_enrg:>9.3f} {r['hit_rate']:>6.1f}% "
            f"{r['frag_pct']:>6.1f}% {r['guard_pct']:>6.1f}% {r['waste_pct']:>6.1f}% {r['violations']:>8}"
        )
    print("=" * 102)

    for r in results:
        if r["extra"]:
            print(f"[{r['name']} plugin stats]: {r['extra']}")


if __name__ == "__main__":
    main()
