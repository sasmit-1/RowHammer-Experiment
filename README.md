# RowHammer Isolation Experiment

Simulation harness evaluating DRAM subarray and partition isolation strategies against RowHammer attacks (**Baseline**, **SI**, **SSI**, and **FSSI**) using **Ramulator 2.1**.

The experiment script is located in [`rowhammer_experiment.py`](rowhammer_experiment.py) (corresponding to the `fssi_sim.py` paper implementation).

---

## Environment & Toolchain

| Component | Details |
| --- | --- |
| **Host OS** | Windows 11 (WSL 2, package v3.0.5) |
| **Linux Distro Used** | Ubuntu 24.04 LTS |
| **Compiler / Build System** | g++ 13.3.0 (C++20), CMake 3.28.3 |
| **Python Environment** | Python 3.12.3 (isolated venv: `ramulator2-venv`) |
| **DRAM Simulator** | Ramulator 2.1 (`CMU-SAFARI/ramulator2`, built from source with Python bindings) |

---

## Ramulator 2.1 Configuration

| Parameter | Value |
| --- | --- |
| **Frontend** | `LoadStoreTrace` (`clock_ratio = 8`) |
| **Memory System** | `GenericDRAM` (`clock_ratio = 3`) |
| **Channel Mapper** | `CacheLineInterleave` |
| **Memory Controller** | `GenericDDR` |
| **Scheduler** | FR-FCFS (`FRFCFS`) |
| **Row Policy** | Open-Row (`Open`) |
| **Refresh Manager** | All-Bank Refresh (`AllBank`) |
| **Address Mapper** | `RoBaRaCoCh` (64B line `[5:0]`, 128 cols `[12:6]`, 16 banks `[16:13]`, rows `[32:17]`) |

---

## DRAM Specification

| Parameter | Value |
| --- | --- |
| **DRAM Standard** | DDR4 |
| **Organization Preset** | `DDR4_8Gb_x8` (1 Channel, 1 Rank, 4 Bank Groups, 16 Banks, 65,536 rows/bank, 8 KB row size) |
| **Timing Preset** | `DDR4_2400R` (2400 MT/s, `tCK = 0.833 ns`) |
| **Key Timings (nCK)** | `nCL=16`, `nRCD=16`, `nRP=16`, `nRAS=39`, `nRC=55`, `nWR=18`, `nRFC=421`, `nREFI=9363` |

---

## Paper Implementation (`fssi_sim.py` / `rowhammer_experiment.py`)

- **Strategies Implemented**:
  - `Baseline` (`BaseAllocator`): Conventional bank-interleaved allocation (no isolation)
  - `SI` (`SIAllocator`): Subarray Isolation — each domain receives dedicated 512-row subarrays
  - `SSI` (`SSIAllocator`): Selective Subarray Isolation — only confidential pages receive isolated subarrays
  - `FSSI` (`FSSIAllocator`): Finer SSI — 64-row partitions interleaved across banks with guard rows
- **OS Page Size**: 4 KB (2 pages per 8 KB DRAM row; 64 cache lines per page)
- **Subarray Size**: 512 rows
- **FSSI Partition Size**: 64 rows (56 usable rows + 4 guard rows on top + 4 guard rows on bottom)
- **Assumed Blast Radius**: 4 rows (verified via automated cross-domain subarray layout auditor, `audit_rowhammer_isolation`)

---

## Workload & Runs

- **Security Domains**: 4 concurrent domains (interleaved traces, `seed = 42`)
- **Access Pattern**: 75% Load (`LD`) / 25% Store (`ST`), spatial bursts of 2–5 cache lines
- **Confidentiality Sweep**: 10%, 20%, and 50% confidential pages per domain
- **Primary Sweep Size**: 4,000 pages/domain (16 MB/domain), 40,000 accesses/domain (160,000 total requests)
- **Small-Footprint Run**: 1,200 pages/domain (4.7 MB/domain), 25,000 accesses/domain (100,000 total requests) at 20% conf
- **Metrics Collected**:
  - Cycles
  - Normalized Performance (`NormPerf`)
  - Avg Read Latency (`AvgLat`)
  - Row Hit / Conflict % (`Hit%`, `Conf%`)
  - Fragmentation % (`Frag%`)
  - Guard Row Overhead % (`Guard%`)
  - RowHammer Violations (`RH_Viol`)

---

## Usage

Run with default small-footprint parameters (`--conf 0.20 --pages 1200 --accesses 25000`):

```bash
python rowhammer_experiment.py
```

Run the primary sweep configurations:

```bash
python rowhammer_experiment.py --conf 0.10 --pages 4000 --accesses 40000
python rowhammer_experiment.py --conf 0.20 --pages 4000 --accesses 40000
python rowhammer_experiment.py --conf 0.50 --pages 4000 --accesses 40000
```
