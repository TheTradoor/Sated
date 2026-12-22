"""Public CLI coverage for checked machine words and the sBPF build boundary."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
U64 = (1 << 64) - 1
U128 = (1 << 128) - 1


class MachineWords(unittest.TestCase):
    def test_solana_entry_register_capture(self):
        from sated.checker import load
        from sated.sbpf import check_entry_capture, emit_sbpf
        from sated.syntax import SatedError

        functions = load((ROOT / "examples/solana/finance.sated").read_text())
        entry = functions["dispatch"]
        capture = "# sated entry value"
        self.assertNotIn(capture, emit_sbpf(functions, entry, version=2))
        self.assertIn(capture, emit_sbpf(functions, entry, version=2, solana_entry_r0=True))
        for target, name in ((3, "dispatch"), (2, "wrap_add")):
            with self.assertRaises(SatedError):
                emit_sbpf(functions, functions[name], version=target, solana_entry_r0=True)
        assembly = "entrypoint: # @entrypoint\n# %bb.0:\n  #APP\n  " + capture + " r0"
        check_entry_capture(assembly)
        for bad in (assembly.replace("#APP", "mov64 r0, 1"), assembly.replace(capture, ""),
                    assembly.replace("entrypoint:", "helper:"), assembly.replace("value r0", "value r6")):
            with self.assertRaises(SatedError):
                check_entry_capture(bad)

    def test_shared_ratio_lowering_matches_only_unbiased_named_operands(self):
        from sated.checker import load
        from sated.sbpf import paired_ratio_operands

        def match(second):
            functions = load(f"""
                record Pair(x:u64,y:u64)
                fn f(a:u64,b:u64,c:u64,d:u64)->Pair {{
                    Pair((a.u128*b.u128/d.u128).u64,{second})
                }}
            """)
            return paired_ratio_operands(functions["f"].body)

        self.assertEqual(match("(a.u128*c.u128/d.u128).u64"), ("a", "b", "c", "d"))
        for other in ("(a.u128*c.u128/b.u128).u64", "(b.u128*c.u128/d.u128).u64",
                      "((a.u128*c.u128+1u128)/d.u128).u64", "(a.u128*(c-b).u128/d.u128).u64"):
            self.assertIsNone(match(other))

    def test_basis_point_power_matches_rounded_square_steps(self):
        from sated.checker import load
        from sated.runtime import Machine

        functions = load((ROOT / "examples/solana/finance.sated").read_text())
        for rate in (0, 1, 17, 5000, 9401, 9996, 9999, 10000):
            for k in (*range(18), 255, 256, 21887, 65534, 65535):
                with self.subTest(rate=rate, exponent=k):
                    reference = Machine(functions).invoke(functions["scaled_power"], (rate * 10**14, k))
                    self.assertEqual(Machine(functions).invoke(functions["basis_point_power"], (rate, k)), reference)

    def test_clamps_skip_only_assignment_of_the_compared_bound(self):
        from sated.sbpf_returns import inclusive_clamps

        body = "\tjgt r4, 1, .LBB0_4\n# %bb.3:\n\tmov64 r4, 1\n.LBB0_4:\n"
        for before, after in (("jgt", "jge"), ("jlt", "jle")):
            self.assertEqual(inclusive_clamps(body.replace("jgt", before)),
                             body.replace("jgt", after))
        for changed in ("mov64 r5, 1", "mov64 r4, 2", "mov32 w4, 1",
                        "add64 r0, 1\n\tmov64 r4, 1"):
            other = body.replace("mov64 r4, 1", changed)
            self.assertEqual(inclusive_clamps(other), other)

    def test_outline_scalar_accepts_only_reachable_word_helpers(self):
        from sated.checker import load
        from sated.sbpf import emit_sbpf
        from sated.syntax import SatedError

        functions = load("""
            fn helper(x:u64)->u64 { x+1u64 }
            fn other(x:u64)->u64 { x }
            fn wide(x:u128)->u64 { x.u64 }
            fn entry(x:u64)->u64 { wide(helper(x).u128) }
        """)
        entry = functions["entry"]
        source = emit_sbpf(functions, entry, version=2, outline_scalar="helper")
        self.assertIn("__attribute__((noinline)) uint64_t sated_fn_helper(", source)
        for target in ("other", "wide", "entry", "missing"):
            with self.subTest(target=target), self.assertRaises(SatedError):
                emit_sbpf(functions, entry, version=2, outline_scalar=target)
        with self.assertRaises(SatedError):
            emit_sbpf(functions, entry, outline_scalar="helper")

    def test_only_short_outlined_v2_folds_request_unrolling(self):
        from sated.checker import load
        from sated.sbpf import emit_sbpf

        for count in (1, 2, 16, 17):
            functions = load(f"""
                fn repeat(x:u64)->u64 {{ fold i in {count} from acc=x {{ acc/2u64 }} }}
                fn entry(x:u64)->u64 {{ repeat(x) }}
            """)
            entry = functions["entry"]
            pragma = "#pragma clang loop unroll_count(2)"
            self.assertEqual(pragma in emit_sbpf(functions, entry, version=2, outline_scalar="repeat"),
                             2 <= count <= 16)
            self.assertNotIn(pragma, emit_sbpf(functions, entry, version=2))
            self.assertNotIn(pragma, emit_sbpf(functions, entry, version=3))

    def test_guarded_ratio_requires_identical_checked_operands(self):
        from sated.checker import load
        from sated.sbpf import guarded_word_ratio

        source = """fn f(a:u64,b:u64,c:u64,d:u64)->u64 {
            if a <= 4294967295u64 && b-c <= 4294967295u64 {
                a*(b-c)/d
            } else { (a.u128*(b-c).u128/d.u128).u64 }
        }"""
        node = load(source)["f"].body
        self.assertIs(guarded_word_ratio(node), node.children[2])
        for changed in (source.replace("4294967295", "4294967296"),
                        source.replace("/d.u128", "/a.u128"),
                        source.replace("a*(b-c)", "a*(c-b)"),
                        source.replace("b-c <=", "b <="),
                        "fn id(v:u64)->u64 { v } " + source.replace("b-c", "id(b)-c")):
            self.assertIsNone(guarded_word_ratio(load(changed)["f"].body))

    def test_local_return_limits_and_branch_targets(self):
        from sated.sbpf_returns import local_returns

        assembly = ("\tjne r1, 0, .LBB0_2\n\tja .LBB0_2\n.LBB0_2:\n"
                    "\tstdw [r1 + 8], 0\n.LBB0_3:\n\tmov64 r0, 0\n\texit\n")
        self.assertEqual(local_returns(assembly, 2), assembly)
        self.assertEqual(local_returns(assembly, 4),
                         assembly.replace("\tja .LBB0_2\n", "\tstdw [r1 + 8], 0\n\tmov64 r0, 0\n\texit\n"))
        for line in ("call helper", "ja .LBB0_8", ".section .text.other", "ldxdw r0, [r1 + 8]"):
            other = assembly.replace("stdw [r1 + 8], 0", line)
            self.assertEqual(local_returns(other, 8), other)

        transitive = ("entrypoint:\n\tja .LBB0_1\n.LBB0_1:\n\tstdw [r1 + 8], 0\n"
                      "\tja .LBB0_2\n.LBB0_2:\n\tmov64 r0, 0\n\texit\n")
        self.assertNotIn("\tja ", local_returns(transitive, 4))

    def test_direct_stack_offsets_preserve_entry_addresses(self):
        from sated.sbpf_returns import direct_stack_offsets

        assembly = ("entrypoint:\n# %bb.0:\n\tadd64 r10, -64\n"
                    "\tstxdw [r10 + 16], r1\n\tldxdw r2, [r10 + 56]\n"
                    "\tmov64 r1, r10\n\tadd64 r1, 52\n"
                    ".Lfunc_end0:\nhelper:\n\tadd64 r10, -32\n"
                    "\tstxdw [r10 + 8], r1\n.Lfunc_end1:\n")
        expected = ("entrypoint:\n# %bb.0:\n\tstxdw [r10 - 48], r1\n"
                    "\tldxdw r2, [r10 - 8]\n\tmov64 r1, r10\n\tadd64 r1, -12\n"
                    ".Lfunc_end0:\nhelper:\n"
                    "\tadd64 r10, -32\n\tstxdw [r10 + 8], r1\n.Lfunc_end1:\n")
        self.assertEqual(direct_stack_offsets(assembly), expected)
        self.assertEqual(direct_stack_offsets(assembly.replace(
            "stxdw [r10 + 16], r1", "mov64 r1, r10")),
            assembly.replace("stxdw [r10 + 16], r1", "mov64 r1, r10"))

    def test_direct_boolean_stores_require_a_private_terminal_tail(self):
        from sated.sbpf_returns import direct_boolean_stores

        assembly = ("entrypoint:\n\tmov32 w4, 1\n\tjle r5, r2, .LBB0_2\n"
                    "# %bb.1:\n\tmov32 w4, 0\n.LBB0_2:\n"
                    "\tstxdw [r1 + 104], r3\n\tstxdw [r1 + 120], r4\n"
                    "\tstdw [r1 + 96], 1\n\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        optimized = direct_boolean_stores(assembly)
        self.assertNotIn("mov32 w4", optimized)
        self.assertNotIn("stxdw [r1 + 120], r4", optimized)
        self.assertIn("stdw [r1 + 120], 0\n\tja .LBB0_2", optimized)
        self.assertIn(".Lsated_bool_1:\n\tstdw [r1 + 120], 1", optimized)
        self.assertEqual(direct_boolean_stores(assembly.replace(
            ".Lfunc_end0:", ".LBB0_20:\n\tmov64 r0, 7\n.Lfunc_end0:")),
            optimized.replace(".Lfunc_end0:",
                              ".LBB0_20:\n\tmov64 r0, 7\n.Lfunc_end0:"))
        shared = assembly.replace("entrypoint:\n", "entrypoint:\n\tja .LBB0_2\n")
        branching = assembly.replace("\tstdw [r1 + 96], 1", "\tjne r6, 0, .LBB0_3")
        self.assertEqual(direct_boolean_stores(shared), shared)
        self.assertEqual(direct_boolean_stores(branching), branching)

    def test_branched_boolean_stores_use_the_terminal_output_slot(self):
        from sated.sbpf_returns import branched_boolean_stores

        assembly = ("entrypoint:\n\tjgt r2, 10, .LBB0_2\n"
                    "# %bb.1:\n\tmov64 r4, 1\n\tja .LBB0_3\n"
                    ".LBB0_2:\n\tmov64 r4, 0\n.LBB0_3:\n"
                    "\tstxdw [r1 + 120], r4\n\tstdw [r1 + 96], 1\n"
                    "\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        optimized = branched_boolean_stores(assembly)
        self.assertNotIn("mov64 r4", optimized)
        self.assertNotIn("stxdw [r1 + 120], r4", optimized)
        self.assertIn("stdw [r1 + 120], 1", optimized)
        self.assertIn("stdw [r1 + 120], 0", optimized)
        shared = assembly.replace("entrypoint:\n", "entrypoint:\n\tja .LBB0_3\n")
        self.assertEqual(branched_boolean_stores(shared), shared)

    def test_dead_add_operand_replaces_a_copied_shared_addend(self):
        from sated.sbpf_returns import reuse_dead_add_operand

        assembly = ("entrypoint:\n\tmov64 r5, r2\n\tadd64 r5, r0\n"
                    "\tadd64 r2, r4\n\tjgt r5, 20, .LBB0_2\n"
                    ".LBB0_2:\n\tstxdw [r1 + 128], r5\n"
                    "\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        optimized = reuse_dead_add_operand(assembly)
        self.assertNotIn("mov64 r5, r2", optimized)
        self.assertNotIn("add64 r5, r0", optimized)
        self.assertIn("add64 r0, r2", optimized)
        self.assertIn("jgt r0, 20", optimized)
        self.assertIn("stxdw [r1 + 128], r0", optimized)
        live = assembly.replace("\tadd64 r2, r4", "\tadd64 r0, r4")
        self.assertEqual(reuse_dead_add_operand(live), live)
        relative = assembly.replace("jgt r5, 20, .LBB0_2", "jgt r5, 20, +1")
        self.assertEqual(reuse_dead_add_operand(relative), relative)
        clobbered = assembly.replace("\tadd64 r2, r4", "\tmov64 r0, r4")
        self.assertEqual(reuse_dead_add_operand(clobbered), clobbered)
        entered = assembly.replace("entrypoint:\n", "entrypoint:\n\tja .LBB0_2\n")
        self.assertEqual(reuse_dead_add_operand(entered), entered)

    def test_preferred_selector_skips_its_adjacent_fallback(self):
        from sated.sbpf_returns import preferred_selector_fallbacks

        assembly = ("entrypoint:\n\tjne r2, 1, .LBB0_2\n\tmov64 r0, 1\n"
                    ".LBB0_2:\n\tjgt r2, 2, .LBB0_4\n\tjne r2, 2, .LBB0_9\n"
                    "\tmov64 r0, 2\n.LBB0_4:\n\texit\n.LBB0_9:\n\tmov64 r0, 9\n")
        optimized = preferred_selector_fallbacks(assembly)
        self.assertIn(".LBB0_2:\n\tjeq r2, 2, +2\n\tjgt r2, 2", optimized)
        shared = assembly.replace("entrypoint:\n", "entrypoint:\n\tja .LBB0_2\n")
        self.assertEqual(preferred_selector_fallbacks(shared), shared)

    def test_record_result_return_requires_the_complete_private_tail(self):
        from sated.sbpf_returns import record_result_returns

        assembly = ("entrypoint:\n\tstxdw [r8 + 112], r9\n\tja .LBB0_2\n"
                    ".LBB0_2:\n\tstxdw [r8 + 104], r7\n\tstdw [r8 + 136], 0\n"
                    "\tstdw [r8 + 128], 0\n\tstdw [r8 + 120], 0\n"
                    "\tstdw [r8 + 96], 1\n\tmov64 r0, 0\n\texit\n")
        optimized = record_result_returns(assembly)
        self.assertNotIn("\tja .LBB0_2", optimized)
        self.assertEqual(optimized.count("stxdw [r8 + 104], r7"), 2)
        other = assembly.replace("stdw [r8 + 120], 0", "stdw [r7 + 120], 0")
        self.assertEqual(record_result_returns(other), other)

    def test_saturating_boolean_stores_split_only_terminal_outputs(self):
        from sated.sbpf_returns import saturating_boolean_stores

        assembly = ("entrypoint:\n\tmov64 r2, r3\n\tjge r2, r4, +1\n"
                    "\tmov64 r2, r4\n\tsub64 r2, r4\n"
                    "\tldxdw r5, [r1 + 40]\n\tmov32 w4, 1\n"
                    "\tjle r5, r2, .LBB0_2\n\tmov32 w4, 0\n.LBB0_2:\n"
                    "\tstxdw [r1 + 104], r3\n\tstxdw [r1 + 112], r2\n"
                    "\tstxdw [r1 + 120], r4\n\tstdw [r1 + 96], 1\n"
                    "\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        optimized = saturating_boolean_stores(assembly)
        self.assertNotIn("mov64 r2, r3", optimized)
        self.assertNotIn("stxdw [r1 + 120], r4", optimized)
        self.assertIn("stxdw [r1 + 104], r3\n\tjle r3, r4, .Lsated_sat_zero_1", optimized)
        self.assertIn("sub64 r3, r4\n\tstxdw [r1 + 112], r3", optimized)
        self.assertIn(".Lsated_sat_zero_false_1:\n\tstdw [r1 + 120], 0", optimized)
        shared = assembly.replace("entrypoint:\n", "entrypoint:\n\tja .LBB0_2\n")
        live = assembly.replace("\tstdw [r1 + 96], 1", "\tadd64 r2, 1")
        self.assertEqual(saturating_boolean_stores(shared), shared)
        self.assertEqual(saturating_boolean_stores(live), live)

    def test_v2_saturating_sum_pattern(self):
        from sated.checker import load
        from sated.sbpf import emit_sbpf

        maximum = (1 << 64) - 1
        functions = load(f"""
            fn total(a:u64,b:u64)->u64 {{
                if a > {maximum}u64-b {{ {maximum}u64 }} else {{ a+b }}
            }}
            fn ordinary(a:u64,b:u64)->u64 {{ a+b }}
        """)
        optimized = emit_sbpf(functions, functions["total"], version=2)
        ordinary = emit_sbpf(functions, functions["ordinary"], version=2)
        self.assertIn("sated_word_saturating_add(v_a, v_b)", optimized)
        self.assertNotIn("sated_word_saturating_add(v_a, v_b)", ordinary)
        self.assertIn("sated_word_add_carry(v_a, v_b", ordinary)

    def test_subtree_tag_is_local_to_one_small_subtree(self):
        from sated.sbpf_dispatch import balanced_cases

        cases = [(tag, f"arm_{tag}") for tag in range(1, 9)] + [
            (tag, f"arm_{tag}") for tag in range(10, 15)]
        source = balanced_cases("v_tag", cases, 9, root_pivot=8, subtree_tags=(1, 2))
        self.assertEqual(source.count("v_tag == UINT64_C(1)"), 1)
        self.assertEqual(source.count("v_tag == UINT64_C(2)"), 1)
        lower, upper = source.split("} else {", 1)
        self.assertIn("v_tag == UINT64_C(1)", lower)
        self.assertIn("v_tag == UINT64_C(2)", lower)
        self.assertNotIn("v_tag == UINT64_C(1)", upper)
        self.assertNotIn("v_tag == UINT64_C(2)", upper)

    def test_v2_branches_for_pure_boolean_to_word_conjunction(self):
        from sated.checker import load
        from sated.sbpf import emit_sbpf

        functions = load("""
            record Input(a:u64,b:u64,c:u64)
            fn flag(ok:bool)->u64 { if ok { 1u64 } else { 0u64 } }
            fn check(x:Input)->u64 {
                flag(x.a <= 10u64 && x.b <= 20u64 && x.c <= 30u64)
            }
        """)
        source = emit_sbpf(functions, functions["check"], version=2)
        self.assertIn("if (!((v_x.f_a <= UINT64_C(10)))) goto sated_bool_denied_", source)
        self.assertIn("if (!((v_x.f_b <= UINT64_C(20)))) goto sated_bool_denied_", source)
        self.assertIn("if (!((v_x.f_c <= UINT64_C(30)))) goto sated_bool_denied_", source)
        self.assertIn('volatile ("mov64 %0, 1"', source)
        self.assertIn('volatile ("mov64 %0, 0"', source)
        self.assertNotIn("int t1 = v_x.f_a <=", source)

    def test_v2_saturating_subtraction_pattern(self):
        from sated.checker import load
        from sated.sbpf import emit_sbpf

        functions = load("""
            record Input(a:u64,b:u64)
            fn left(a:u64,b:u64)->u64 { if b < a { a-b } else { 0u64 } }
            fn fields(x:Input)->u64 { if x.b < x.a { x.a-x.b } else { 0u64 } }
            fn ordinary(a:u64,b:u64)->u64 requires a >= b; { a-b }
            fn reversed(a:u64,b:u64)->u64 { if b < a { b-a } else { 0u64 } }
        """)
        optimized = emit_sbpf(functions, functions["left"], version=2)
        ordinary = emit_sbpf(functions, functions["ordinary"], version=2)
        fields = emit_sbpf(functions, functions["fields"], version=2)
        reversed_arms = emit_sbpf(functions, functions["reversed"], version=2)
        self.assertIn("sated_word_saturating_sub(v_a, v_b)", optimized)
        self.assertIn("sated_word_saturating_sub(v_x.f_a, v_x.f_b)", fields)
        self.assertNotIn("sated_word_saturating_sub(v_a, v_b)", ordinary)
        self.assertNotIn("sated_word_saturating_sub(v_a, v_b)", reversed_arms)

    def test_v2_direct_unsigned_range(self):
        from sated.sbpf_returns import bounded_word_ranges

        assembly = ("entrypoint:\n# %bb.0:\n\tmov64 r0, 1\n"
                    "\tjne r2, 0, .LBB0_3\n\tmov64 r3, r1\n"
                    "\tldxdw r4, [r1 + 24]\n\tmov64 r1, r4\n"
                    "\tadd64 r1, -10001\n\tjlt r1, -10000, .LBB0_3\n"
                    "# %bb.1:\n\tmov64 r1, r3\n\tldxdw r3, [r1 + 16]\n"
                    "\tmov64 r0, 0\n.LBB0_3:\n\texit\n.Lfunc_end0:\n")
        ranged = bounded_word_ranges(assembly)
        self.assertIn("jlt r4, 1, .LBB0_3\n\tjgt r4, 10000, .LBB0_3", ranged)
        self.assertNotIn("add64 r1", ranged)
        self.assertNotIn("mov64 r3, r1", ranged)
        live_fallthrough = assembly.replace("# %bb.1:\n\tmov64 r1, r3",
                                            "# %bb.1:\n\tadd64 r1, 1\n\tmov64 r1, r3")
        live_reject = assembly.replace(".LBB0_3:\n\texit",
                                       ".LBB0_3:\n\tmov64 r0, r1\n\texit")
        self.assertIn("add64 r1, -10001", bounded_word_ranges(live_fallthrough))
        self.assertIn("add64 r1, -10001", bounded_word_ranges(live_reject))

    def test_constant_terminal_tail_specializes_one_store(self):
        from sated.sbpf_returns import constant_terminal_tails

        assembly = ("entrypoint:\n\tmov64 r2, 1400000\n\tja .LBB0_2\n"
                    ".LBB0_1:\n\tmov64 r2, 7\n.LBB0_2:\n"
                    "\tstxdw [r4 + 104], r2\n\tstdw [r4 + 96], 1\n"
                    "\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        expected = ("entrypoint:\n\tstdw [r4 + 104], 1400000\n"
                    "\tstdw [r4 + 96], 1\n\tmov64 r0, 0\n\texit\n"
                    ".LBB0_1:\n\tmov64 r2, 7\n.LBB0_2:\n"
                    "\tstxdw [r4 + 104], r2\n\tstdw [r4 + 96], 1\n"
                    "\tmov64 r0, 0\n\texit\n.Lfunc_end0:\n")
        self.assertEqual(constant_terminal_tails(assembly), expected)
        self.assertEqual(constant_terminal_tails(assembly.replace(
            "mov64 r0, 0", "add64 r0, 0")), assembly.replace(
                "mov64 r0, 0", "add64 r0, 0"))
        unterminated = assembly.replace("\texit\n.Lfunc_end0:",
                                        ".Lfunc_end0:\nnext:\n\texit")
        self.assertEqual(constant_terminal_tails(unterminated), unterminated)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.file = self.work / "words.sated"
        self.file.write_text("""
            record Wide(value:u128)
            fn product(a:u64,b:u64)->Wide { Wide(a.u128*b.u128) }
            fn narrow(x:u128)->u64 { x.u64 }
            fn post(x:u128)->u128 ensures false; { x }
            fn inc(x:u128)->u128 { x + 1u128 }
            fn last(x:u128)->u16 { [u16: 123u16][x] }
            fn order(x:u128,y:u128)->u128 requires x >= y; ensures result <= x; { x-y }
            fn bad(x:text)->u64 { if x == "" { 0u64 } else { 1u64 } }
            fn id(x:u128)->u128 { x }
        """, encoding="utf-8")

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-m", "sated", *map(str, args)],
                                cwd=ROOT, capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout if code == 0 else result.stderr

    def paired(self, entry, cases):
        exe = self.work / entry
        self.cli("build", self.file, entry, "-o", exe)
        for values, expected, code in cases:
            args = list(map(str, values))
            interpreted = self.cli("run", self.file, entry, *args, code=code)
            native = subprocess.run([exe, *args], capture_output=True, text=True)
            self.assertEqual(native.returncode, code)
            self.assertEqual((native.stderr if code else native.stdout), interpreted)
            self.assertIn(expected, interpreted)

    def test_full_precision_and_checked_arithmetic(self):
        self.paired("product", [([U64, U64], str(U64*U64), 0)])
        self.paired("inc", [([U128-1], str(U128), 0), ([U128], "u128 overflow", 1)])
        self.paired("narrow", [([U64], str(U64), 0), ([U64+1], "u64 overflow", 1)])
        self.paired("post", [([U128], f"result={U128}", 1)])
        self.paired("last", [([0], "123", 0), ([U128], "list index out of bounds", 1)])

    def test_wide_proof_and_exhaustive_limit(self):
        result = self.cli("prove", self.file, "order", "--witness", U128, U128)
        self.assertIn("PROVED", result)
        self.assertIn(f"{1 << 256:,}", result)
        self.assertIn("INCONCLUSIVE", self.cli("verify", self.file, "id", code=3))

    def test_decimal_boundaries(self):
        exe = self.work / "id"
        self.cli("build", self.file, "id", "-o", exe)
        for value in [str(U128 + 1), "+0", "00", "1_0", "-1", "01", ""]:
            self.cli("run", self.file, "id", value, code=2)
            self.assertEqual(subprocess.run([exe, value], capture_output=True).returncode, 2)
        self.file.write_text(f"fn invalid()->u128 {{ {U128+1}u128 }}")
        self.assertIn("expected a decimal u128", self.cli("check", self.file, code=2))

    def test_muldiv_lowering_requires_word_bounds(self):
        from sated.sbpf_division import WIDE_DIVISION
        from sated.checker import load
        from sated.sbpf import emit_sbpf

        functions = load("""
            fn biased(a:u64,b:u64,c:u64,d:u64)->u64 { ((a.u128*b.u128+c.u128)/d.u128).u64 }
            fn wide_factor(a:u128,b:u64,d:u64)->u64 { (a*b.u128/d.u128).u64 }
            fn wide_bias(a:u64,b:u64,c:u128,d:u64)->u64 { ((a.u128*b.u128+c)/d.u128).u64 }
            fn wide_divisor(a:u64,b:u64,d:u128)->u64 { (a.u128*b.u128/d).u64 }
            fn wide_result(a:u64,b:u64,d:u64)->u128 { a.u128*b.u128/d.u128 }
        """)
        for name, fn in functions.items():
            with self.subTest(entry=name):
                source = emit_sbpf(functions, fn).split(WIDE_DIVISION, 1)[1]
                self.assertEqual("= sated_muldiv_word(" in source, name == "biased")

    def test_v2_division_prepares_the_low_divisor_digit_once(self):
        from sated.sbpf_division import WIDE_DIVISION

        self.assertIn("uint64_t sated_div_pair_prepared(\n"
                      "        uint64_t lo, uint64_t hi, uint64_t d, uint64_t dl)",
                      WIDE_DIVISION)
        self.assertIn("uint64_t dl = (uint32_t)d;", WIDE_DIVISION)
        self.assertIn("sated_quotient_digit(hi, next, d, dh, dl, &rest)", WIDE_DIVISION)
        self.assertIn("sated_quotient_digit(rest, lo & mask, d, dh, dl, 0)", WIDE_DIVISION)
        self.assertIn("#else\n        (uint32_t)d;\n#endif", WIDE_DIVISION)

    def test_budget_elision_counts_folds_and_eager_calls(self):
        from sated.checker import load
        from sated.sbpf_dispatch import fits_call_budget

        functions = load("""
            fn one()->u64 { 1u64 }
            fn cheap()->u64 { fold i in 2047u16 from total=0u64 {total + one()} }
            fn heavy()->u64 { fold i in 2048u16 from total=0u64 {total + one()} }
            fn dynamic(n:u16)->u64 { fold i in n from total=0u64 {total} }
            fn choose(b:bool)->u64 { if b { cheap() } else { cheap() } }
            fn eager()->u64 { let x=cheap(); cheap() }
        """)
        for name, fits in [("cheap", True), ("heavy", False), ("dynamic", False),
                           ("choose", True), ("eager", False)]:
            self.assertEqual(fits_call_budget(functions, functions[name]), fits, name)

    def test_sbpf_build_failures_preserve_files(self):
        out = self.work / "program.so"
        out.write_bytes(b"existing")
        opts = ("--target", "sbpf", "--platform-tools", self.work)
        self.assertIn("bounded dispatch range", self.cli("build", self.file, "id", *opts, "--first-tag", "9", "-o", out, code=2))
        self.assertIn("ABI expects", self.cli("build", self.file, "bad", *opts, "-o", out, code=2))
        self.assertIn("platform-tools", self.cli("build", self.file, "id", *opts, "-o", out, code=2))
        self.assertEqual(out.read_bytes(), b"existing")
        before = self.file.read_bytes()
        self.assertIn("different from the source", self.cli("build", self.file, "id", *opts, "-o", self.file, code=2))
        self.assertEqual(self.file.read_bytes(), before)
