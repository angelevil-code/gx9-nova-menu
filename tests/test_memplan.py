#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_memplan.py -- contract tests for kit/memplan.py.

The hard contract (T06):
  * no candidate slot may intersect any section with type in {2,3}
    (`load_addr .. load_addr+size`), nor osdover/osddata/Linux/focus_selec;
  * the chosen layout must satisfy NOVA's own relative asserts;
  * a too-small payload cap (the 0x3F000 figure from the brief) must produce
    "no candidate", never a silently-shrunk plan (fail closed);
  * hole finding must be exact on synthetic tables.

Run:  python tests/test_memplan.py
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))

import memplan  # noqa: E402

TOC = os.path.join(ROOT, "reports", "gx9_toc.json")


def _overlap(a0, a1, b0, b1):
    return a0 < b1 and b0 < a1


class TestSections(unittest.TestCase):
    def setUp(self):
        self.toc = memplan.load_toc(TOC)
        self.occ = memplan.load_ranges(self.toc)

    def test_toc_shape(self):
        self.assertEqual(len(self.toc["sections"]), 36)
        # type 2/3 only, zero-sized `storage` filtered
        self.assertTrue(all(t in (2, 3) for t in (s["type"] for s in self.toc["sections"])))
        self.assertNotIn("storage", [n for _a, _b, n in self.occ])

    def test_program_range_matches_the_brief(self):
        prog = next((a, b) for a, b, n in self.occ if n == "program")
        self.assertEqual(prog, (0x80000, 0x9F0000))

    def test_occupied_is_disjoint_and_sorted(self):
        for (a0, b0, n0), (a1, b1, n1) in zip(self.occ, self.occ[1:]):
            self.assertLessEqual(b0, a1, "sections overlap: %s / %s" % (n0, n1))

    def test_holes_are_the_complement(self):
        span_lo, span_hi = self.occ[0][0], self.occ[-1][1]
        holes = memplan.find_holes(self.occ, span_lo, span_hi)
        covered = sum(b - a for a, b, _n in self.occ)
        hole_bytes = sum(b - a for a, b in holes)
        self.assertEqual(covered + hole_bytes, span_hi - span_lo)
        for (h0, h1) in holes:
            for a, b, n in self.occ:
                self.assertFalse(_overlap(h0, h1, a, b), "hole overlaps %s" % n)


class TestSyntheticHoles(unittest.TestCase):
    def test_exact_gap(self):
        occ = [(0x1000, 0x2000, "a"), (0x5000, 0x6000, "b")]
        self.assertEqual(memplan.find_holes(occ, 0x1000, 0x6000), [(0x2000, 0x5000)])

    def test_touching_sections_merge(self):
        occ = [(0x1000, 0x2000, "a"), (0x2000, 0x3000, "b")]
        self.assertEqual(memplan.find_holes(occ, 0x1000, 0x3000), [])

    def test_zero_sized_section_is_ignored(self):
        occ = [(0x1000, 0x2000, "a"), (0x2000, 0x2000, "z"), (0x4000, 0x5000, "b")]
        self.assertEqual(memplan.find_holes(occ, 0x1000, 0x5000), [(0x2000, 0x4000)])


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = memplan.build_plan(TOC)
        cls.occ = memplan.load_ranges(memplan.load_toc(TOC))

    def test_a_candidate_is_chosen(self):
        self.assertIsNotNone(self.plan["chosen"], "no hole fits the current NOVA layout")
        self.assertTrue(self.plan["chosen"]["fits"])

    def test_chosen_hole_is_the_program_tail(self):
        # the only documented-free region of the GX9 map (program ends 0x9f0000,
        # postboot1 starts 0xc40000)
        self.assertEqual(self.plan["chosen"]["hole_start"], "0x009f0000")
        self.assertEqual(self.plan["chosen"]["hole_end"], "0x00c40000")

    def test_slot_never_intersects_a_section(self):
        lay = self.plan["layout"]
        s0, s1 = int(lay["slot_start"], 16), int(lay["slot_end"], 16)
        for a, b, n in self.occ:
            self.assertFalse(_overlap(s0, s1, a, b), "slot overlaps section %s" % n)

    def test_slot_never_intersects_the_protected_ranges(self):
        lay = self.plan["layout"]
        s0, s1 = int(lay["slot_start"], 16), int(lay["slot_end"], 16)
        for name, lo, hi, _why in memplan.NOADDR_RULES:
            self.assertFalse(_overlap(s0, s1, lo, hi), "slot overlaps protected %s" % name)

    def test_every_fitting_candidate_is_disjoint(self):
        for c in self.plan["candidates"]:
            if not c["fits"]:
                continue
            s0, s1 = int(c["slot_start"], 16), int(c["slot_end"], 16)
            for a, b, n in self.occ:
                self.assertFalse(_overlap(s0, s1, a, b),
                                 "candidate 0x%x overlaps %s" % (s0, n))
            for name, lo, hi, _why in memplan.NOADDR_RULES:
                self.assertFalse(_overlap(s0, s1, lo, hi),
                                 "candidate 0x%x overlaps protected %s" % (s0, name))

    def test_layout_checks(self):
        lay = self.plan["layout"]
        for k, v in lay["checks"].items():
            self.assertTrue(v, "layout check failed: %s" % k)
        # NOVA's own relative asserts, re-derived here independently
        nova = int(lay["nova_base"], 16)
        self.assertLessEqual(nova + memplan.REQ_DEFAULT["nova_span"], int(lay["journal"], 16))
        self.assertLessEqual(nova + memplan.REQ_DEFAULT["nova_span"], int(lay["nova_high"], 16))
        self.assertEqual(int(lay["nova_high"], 16) - nova, 0x104000)

    def test_low_ram_does_not_hit_a_section(self):
        lr = memplan.REQ_DEFAULT["low_ram"]
        for a, b, n in self.occ:
            self.assertFalse(_overlap(lr[0], lr[1], a, b), "low RAM overlaps %s" % n)

    def test_original_addresses_are_inside_program(self):
        # the "why the GX80 addresses cannot be used" claim, mechanically
        for v in (0x80C000, 0x800000, 0x7DD300, 0x910000, 0x90A800, 0x90FF00):
            self.assertIn("program", [n for a, b, n in self.occ if a <= v < b],
                          "0x%x is no longer inside program -- re-read the brief" % v)

    def test_noaddr_rules_cover_the_danger_zones(self):
        names = {n for n, _a, _b, _w in memplan.NOADDR_RULES}
        for must in ("osdover", "osddata", "linux_apu", "focus_selec"):
            self.assertIn(must, names)
        osd = next((lo, hi) for n, lo, hi, _w in memplan.NOADDR_RULES if n == "osdover")
        self.assertEqual(osd, (0x01E00000, 0x02660000))
        # the misclassification extract_addrs.region() would make (0x1c00000..0x8000000 -> ram)
        self.assertTrue(0x01C00000 <= 0x01E00000 < 0x08000000)


class TestFailClosed(unittest.TestCase):
    def test_3f000_cap_yields_no_candidate(self):
        # the brief's "payload image <= 0x3F000 B" is smaller than the real image;
        # the planner must refuse instead of pretending.
        plan = memplan.build_plan(TOC, payload_max=memplan.SPEC_CLAIM_PAYLOAD_MAX)
        self.assertIsNone(plan["chosen"], "planner accepted a payload cap the tree cannot meet")
        self.assertEqual(plan["spec_claim"]["verdict"], "CONTRADICTED by the built tree")

    def test_1MiB_cap_is_accepted(self):
        plan = memplan.build_plan(TOC, payload_max=0x100000)
        self.assertIsNotNone(plan["chosen"])

    def test_cli_exit_code_with_impossible_cap(self):
        r = memplan.main(["--toc", TOC, "--out", os.devnull, "--md", os.devnull,
                          "--payload-max", "0x3F000", "--check", "--no-md"])
        self.assertNotEqual(r, 0)

    def test_cli_writes_json_and_md(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "plan.json")
        md = os.path.join(d, "map.md")
        rc = memplan.main(["--toc", TOC, "--out", out, "--md", md])
        self.assertEqual(rc, 0)
        with open(out, encoding="utf-8") as f:
            p = json.load(f)
        self.assertIn("chosen", p)
        self.assertIn("layout", p)
        self.assertIn("noaddr_regions", p)
        self.assertIn("risks", p)
        with open(md, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("为什么原地址不能用", text)
        self.assertIn("0x009f0000", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
