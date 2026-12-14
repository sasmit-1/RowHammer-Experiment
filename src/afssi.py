"""Adaptive Finer Selective Subarray Isolation (AFSSI) DRAM allocator."""

NUM_BANKS = 16
PAGES_PER_ROW = 2
SUBARRAY_ROWS = 512
GUARD_ROWS = 4


class AFSSIAllocator:
    """
    Adaptive FSSI allocator:
      1) Subarray-aligned buddy slabs (16, 32, 64, 128 rows) inside 512-row subarrays.
      2) Demand-driven confidential tiering (16 -> 32 -> 64 -> 128 rows per domain).
      3) Subarray-boundary guard elision at physical sense-amp edges (offset 0 / 512).
      4) 16-row bank-interleaved normal slabs + buddy coalescing via free_domain().
    """
    MIN_SLAB = 16

    def __init__(self):
        self.next_conf_bank = 0
        self.norm_next_bank = 0
        self.free_blocks = [{s: [] for s in (16, 32, 64, 128, 256, 512)} for _ in range(NUM_BANKS)]
        self.bank_next_sa = [0] * NUM_BANKS
        self.slabs = {}
        self.next_slab_id = 0
        self.conf_active = {}
        self.domain_conf_rows = {}
        self.norm_active = {}
        self.page_map = {}
        self.page_slab = {}

    def _open_subarray(self, bank):
        sa = self.bank_next_sa[bank]
        self.bank_next_sa[bank] += 1
        self.free_blocks[bank][SUBARRAY_ROWS].append(sa * SUBARRAY_ROWS)

    def _alloc_buddy(self, bank, size):
        s = size
        while s <= SUBARRAY_ROWS and not self.free_blocks[bank][s]:
            s *= 2
        if s > SUBARRAY_ROWS:
            self._open_subarray(bank)
            s = SUBARRAY_ROWS
        self.free_blocks[bank][s].sort()
        start = self.free_blocks[bank][s].pop(0)
        while s > size:
            s //= 2
            self.free_blocks[bank][s].append(start + s)
        return start

    def _free_buddy(self, bank, start, size):
        s, addr = size, start
        while s < SUBARRAY_ROWS:
            buddy = addr ^ s
            if buddy in self.free_blocks[bank][s]:
                self.free_blocks[bank][s].remove(buddy)
                addr = min(addr, buddy)
                s *= 2
            else:
                break
        self.free_blocks[bank][s].append(addr)

    def _choose_conf_slab_size(self, domain):
        rows = self.domain_conf_rows.get(domain, 0)
        if rows < 16:
            return 16
        if rows < 64:
            return 32
        if rows < 256:
            return 64
        return 128

    def _claim_slab(self, bank, size, is_conf, domain=None):
        start = self._alloc_buddy(bank, size)
        sa_off = start % SUBARRAY_ROWS
        bot_guard = 0 if (not is_conf or sa_off == 0) else GUARD_ROWS
        top_guard = 0 if (not is_conf or (sa_off + size) == SUBARRAY_ROWS) else GUARD_ROWS
        sid = self.next_slab_id
        self.next_slab_id += 1
        self.slabs[sid] = {
            "bank": bank, "start": start, "size": size,
            "is_conf": is_conf, "domain": domain,
            "guard_rows": bot_guard + top_guard,
            "usable_end": start + size - top_guard,
            "cur_row": start + bot_guard, "cur_slot": 0, "live_pages": 0,
        }
        return sid

    def allocate(self, domain: int, vpage: int, is_conf: bool):
        key = (domain, vpage)
        if key not in self.page_map:
            if is_conf:
                sid = self.conf_active.get(domain)
                if sid is None or sid not in self.slabs or self.slabs[sid]["cur_row"] >= self.slabs[sid]["usable_end"]:
                    b = self.next_conf_bank
                    self.next_conf_bank = (self.next_conf_bank + 1) % NUM_BANKS
                    sid = self._claim_slab(b, self._choose_conf_slab_size(domain), True, domain)
                    self.conf_active[domain] = sid
                slab = self.slabs[sid]
                self.page_map[key] = (slab["bank"], slab["cur_row"], slab["cur_slot"], True)
                self.page_slab[key] = sid
                slab["live_pages"] += 1
                slab["cur_slot"] += 1
                if slab["cur_slot"] == PAGES_PER_ROW:
                    slab["cur_slot"] = 0
                    slab["cur_row"] += 1
                    self.domain_conf_rows[domain] = self.domain_conf_rows.get(domain, 0) + 1
            else:
                b = self.norm_next_bank
                self.norm_next_bank = (self.norm_next_bank + 1) % NUM_BANKS
                sid = self.norm_active.get(b)
                if sid is None or sid not in self.slabs or self.slabs[sid]["cur_row"] >= self.slabs[sid]["usable_end"]:
                    sid = self._claim_slab(b, self.MIN_SLAB, False)
                    self.norm_active[b] = sid
                slab = self.slabs[sid]
                self.page_map[key] = (b, slab["cur_row"], slab["cur_slot"], False)
                self.page_slab[key] = sid
                slab["live_pages"] += 1
                slab["cur_slot"] += 1
                if slab["cur_slot"] == PAGES_PER_ROW:
                    slab["cur_slot"] = 0
                    slab["cur_row"] += 1
        return self.page_map[key]

    def free_domain(self, domain: int):
        for k in [k for k in self.page_map if k[0] == domain]:
            self.page_map.pop(k)
            sid = self.page_slab.pop(k)
            slab = self.slabs[sid]
            slab["live_pages"] -= 1
            if slab["live_pages"] == 0:
                if slab["is_conf"] and self.conf_active.get(domain) == sid:
                    del self.conf_active[domain]
                if not slab["is_conf"] and self.norm_active.get(slab["bank"]) == sid:
                    del self.norm_active[slab["bank"]]
                self._free_buddy(slab["bank"], slab["start"], slab["size"])
                del self.slabs[sid]
        self.domain_conf_rows.pop(domain, None)

    def capacity_stats(self):
        used_rows = len({(b, r) for b, r, _, _ in self.page_map.values()})
        guard_rows = sum(s["guard_rows"] for s in self.slabs.values())
        total_rows = sum(s["size"] for s in self.slabs.values())
        return used_rows, total_rows - used_rows - guard_rows, guard_rows
