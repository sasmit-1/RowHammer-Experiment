# Selective Subarray Isolation for Mitigating RowHammer Attacks

A cycle-accurate **Ramulator 2.1** (DDR4-2400) implementation and experimental evaluation of **Subarray Isolation (SI)**, **Selective Subarray Isolation (SSI)**, and **Finer Selective Subarray Isolation (FSSI)**—originally proposed in *Praseetha M et al., ACM TECS (Sept. 2025)*—benchmarked against hardware RowHammer trackers (**AQUA** and **Graphene**) under uniform, heterogeneous, and active attack workloads.

---

## Key Highlights

- **Zero Cross-Domain RowHammer Exposure:** SI, SSI, and FSSI eliminate 100% of cross-domain blast-radius violations (0 violations vs. 1,511–7,524 exposed confidential rows in unprotected Baseline).
- **Threshold-Independent Defense ($T_{RH}$ Scaling):** Under an active RowHammer attack at $T_{RH}=128$, migration-based **AQUA** fires 270 row migrations and drops to **0.656× speed (+11.6% DRAM energy)**. **FSSI** stays locked at **0.989× speed** on commodity DDR4 with zero hardware counters.
- **Adaptive Partition Sizing (AFSSI):** Replaces static 64-row partitions with demand-driven buddy slabs (16–128 rows) and subarray-boundary guard elision, cutting unused DRAM capacity by **43.3%–53.1%** across `HETERO` (**18.0% → 10.2%**), `ATTACK` (**23.0% → 12.5%**), and 8-service `MICRO` (**28.6% → 13.4%**) workloads while maintaining **0.990×–0.999×** speed and **0 RowHammer violations**.

![Uniform Confidentiality Sweep](figures/fig1_uniform_sweep.png)
![Active Attack Threshold Scaling](figures/fig2_attack_trh.png)
![AFSSI vs Static FSSI](figures/fig3_afssi_comparison.png)

---

## Repository Layout

| Path | Description |
| :--- | :--- |
| `src/fssi_sim.py` | Phase 1 reproduction of Baseline, SI, SSI, and FSSI with physical address encoding (`RoBaRaCoCh`) and an automated subarray RowHammer layout auditor. |
| `src/afssi.py` | **Adaptive FSSI (AFSSI)** allocator with power-of-two subarray buddy slabs (16–128 rows), boundary guard elision, and domain reclamation. |
| `src/fssi_bench.py` | Phase 2–3 benchmark comparing **AFSSI**, **FSSI**, **SSI**, **SI**, **AQUA** (`RITAddrMapper`), and **Graphene** (`DDR4_VRR`) across `hetero`, `attack`, and `micro` workloads with Micron TN-40-07 energy modeling. |
| `scripts/generate_plots.py` | Reproduces the charts in `figures/`. |
| `figures/` | Generated comparison plots for uniform sweeps and $T_{RH}$ attack scaling. |

---

## Simulation Environment & Parameters

| Category | Configuration |
| :--- | :--- |
| **OS & Toolchain** | Ubuntu 24.04 LTS (WSL2), GCC 13.3 (C++20), CMake 3.28, Python 3.12 |
| **DRAM Simulator** | [Ramulator 2.1](https://github.com/CMU-SAFARI/ramulator2) (`LoadStoreTrace`, `GenericDRAM`, `GenericDDR`) |
| **DRAM Spec** | `DDR4_8Gb_x8` (`DDR4_2400R`), 1 Channel, 1 Rank, 4 Bank Groups, 16 Banks, 8 KB Row Size |
| **Controller Policy** | `FRFCFS` Scheduler, `Open` Row Policy, `AllBank` Refresh, `RoBaRaCoCh` Address Mapper |
| **Isolation Geometry** | 512 rows/subarray; 64-row FSSI partitions (56 usable + 4 guard rows/side); Blast Radius = 4 |

---

## Experimental Results

### 1. Uniform Confidentiality Sweep (4 Domains, 4,000 Pages/Domain, 160k Requests)

| Strategy | 10% Conf (`NormPerf` / `Waste`) | 20% Conf (`NormPerf` / `Waste`) | 50% Conf (`NormPerf` / `Waste`) | `RH_Viol` |
| :--- | :---: | :---: | :---: | :---: |
| **Baseline** | `1.000` / 0.0% | `1.000` / 0.0% | `1.000` / 0.0% | 1,511 → 7,524 |
| **SI** | `0.923` / 8.0% | `0.921` / 8.0% | `0.923` / 8.2% | **0** |
| **SSI** | `0.992` / 26.4% | `0.957` / 26.4% | `0.916` / 38.8% | **0** |
| **FSSI** | **`0.996` / 8.0%** | **`0.991` / 5.0%** | **`0.965` / 10.9%** | **0** |

*(Waste = Internal Fragmentation % + Guard Row %)*

### 2. Heterogeneous & Active Attack Benchmarks (vs. AQUA and Graphene)

| Strategy | `HETERO` ($T_{RH}=500$) Perf / Waste | `ATTACK` ($T_{RH}=500$) Perf / Enrg | `ATTACK` ($T_{RH}=128$) Perf / Enrg | Hardware Requirement |
| :--- | :---: | :---: | :---: | :--- |
| **Baseline** | `1.000` / 0.0% (2,586 viol) | `1.000` / `1.000` (1,546 viol) | `1.000` / `1.000` (1,546 viol) | None (Vulnerable) |
| **AQUA** | `1.000` / 0 mig | `0.906` / `1.023` (54 mig) | `0.656` / `1.116` (270 mig) | `RITAddrMapper` + ART/FPT SRAM + Quarantine rows |
| **Graphene** | `1.000` | `0.999` / `1.000` | `0.995` / `0.999` | Modified `DDR4_VRR` DRAM + per-bank SRAM tables |
| **SI** | `0.648` / 18.9% | `0.738` / `0.908` | `0.738` / `0.908` | Commodity DDR4 (OS-level allocator) |
| **SSI** | `0.933` / 49.7% | `0.950` / `1.001` | `0.950` / `1.001` | Commodity DDR4 (OS-level allocator) |
| **FSSI** | `0.988` / 18.0% | `0.989` / `1.005` | `0.989` / `1.005` | Commodity DDR4 (OS-level allocator, 0 trackers) |
| **AFSSI (Ours)** | **`0.991` / 10.2%** | **`0.990` / `1.006`** | **`0.990` / `1.006`** | **Commodity DDR4 (Adaptive buddy slabs, 0 trackers)** |

*On an 8-service `MICRO` workload (4%–12% secrets), **AFSSI** slashes total memory waste from **28.6%** (FSSI) and **85.1%** (SSI) down to **13.4%** (`-53.1%` vs. FSSI) at **0.999×** baseline speed with `RH_Viol = 0`.*

---

## Reproducing the Experiments

### Prerequisites
Build [Ramulator 2](https://github.com/CMU-SAFARI/ramulator2) with Python bindings installed inside a virtual environment:

```bash
git clone https://github.com/CMU-SAFARI/ramulator2.git
cd ramulator2
python3 -m venv ramulator2-venv && source ramulator2-venv/bin/activate
mkdir -p build && cd build && cmake .. && make -j4 && cd ..
pip install -e .
```

### Running the Benchmarks
With `ramulator2-venv` active, run from the root of this repository:

```bash
# Phase 1: Uniform confidentiality sweep (10%, 20%, 50%)
for c in 0.10 0.20 0.50; do
  python3 src/fssi_sim.py --conf $c --pages 4000 --accesses 40000
done

# Phase 2: Heterogeneous & active RowHammer attack benchmarks
python3 src/fssi_bench.py --workload hetero
python3 src/fssi_bench.py --workload attack --trh 500
python3 src/fssi_bench.py --workload attack --trh 128

# Regenerate charts
python3 scripts/generate_plots.py
```

---

## Scope & Current Limitations

- **Cache-Free Traces:** Uses synthetic multi-domain `LoadStoreTrace` streams fed directly into DDR4 rather than full-CPU gem5 OoO simulations with licensed SPEC CPU 2017 benchmarks.
- **Analytical Energy:** DDR4 energy is estimated from controller event counters using Micron TN-40-07 datasheet parameters (Ramulator 2.1's `Ayna` power plugin targets HBM2/3/4).
- **Unmodeled Edge Cases:** Memory-pressure zone eviction, coupled-subarray pairing (Marionette x4 attacks), and bare-metal DIMM bit-flip testing are outside the current simulation scope.

---

## Research Roadmap

- [x] Implement and verify SI, SSI, and FSSI allocators with automated RowHammer distance auditing
- [x] Benchmark against Ramulator 2.1 hardware trackers (AQUA, Graphene) under active attacks and dropping $T_{RH}$
- [x] **Adaptive Partition Sizing (AFSSI):** Implemented buddy slabs (16/32/64/128 rows), boundary guard elision, and reclamation—cutting mixed-workload capacity waste by **43.3%–53.1%**
- [ ] **Tiered Protection:** Combine FSSI for confidential pages with lightweight probabilistic/approximate mitigation for ordinary shared memory

---

## Reference

Praseetha M, et al. *"Selective Subarray Isolation for Mitigating RowHammer Attack."* ACM Transactions on Embedded Computing Systems (TECS), September 2025.
