"""Regressions for the proof audit, native outcome decoding and comparison protocol."""
from io import StringIO
from pathlib import Path
import re
import unittest
from tools.check_formal import decode_native, decode_value, parse_audit, read_row


class FormalGate(unittest.TestCase):
    def test_axiom_audit_requires_every_theorem_and_rejects_unexpected_axioms(self):
        spec = "theorem a : True := by trivial\ntheorem b : True := by trivial\n"
        a = "'Sated.a' does not depend on any axioms"
        b = "'Sated.b' depends on axioms: [propext, Quot.sound]"
        self.assertEqual(parse_audit(a + "\n" + b, spec), {"a": [], "b": ["propext", "Quot.sound"]})
        for log in (a, b, a + "\n" + a, a + "\n" + b.replace("propext", "sorryAx"),
                    a + "\n" + b.replace("Quot.sound", "Custom.assume"), "unrecognized"):
            with self.subTest(log=log), self.assertRaises(RuntimeError):
                parse_audit(log, spec)

    def test_required_laws_stay_in_the_audit(self):
        formal = Path(__file__).resolve().parents[1] / "formal"
        required = set("""
            add_exact add_overflow sub_exact sub_underflow mul_exact mul_overflow
            div_exact div_zero rem_exact rem_zero all_true_iff first_false_stops first_fault_stops
            pre_false_run pre_false_verify pre_fault body_fault post_fault post_false
            call_success success_iff withdraw_accepted withdraw_rejected withdraw_conserves
            fold_empty fold_exhausted fold_step_error fold_pure
            widen_narrow narrow_word_overflow word_exact word_overflow add16_exact add16_overflow
            mul16_exact mul16_overflow sub16_exact sub16_underflow div16_exact div16_zero
            rem16_exact rem16_zero index_valid index_outside index_empty length_exact
            attendance_spec attendance_empty attendance_exact attendance_overflow attendance_sample
            text_too_long text_invalid scalar_count_append byte_count_exact text_jose
            file_empty file_first_error file_total_overflow file_exact
            resolve_local resolve_import resolve_unknown_alias resolve_missing_export resolve_same_target
            row_valid row_bad_count row_empty_name row_example row_overflow_example
        """.split())
        audited = set(re.findall(r"^#print axioms Sated\.(\w+)$", (formal/"Audit.lean").read_text(), re.M))
        self.assertLessEqual(required, audited)

    def test_native_outcomes_preserve_boolean_and_callee_identity(self):
        self.assertEqual(decode_native(["R", "0"], "bool").value, "ok/false")
        fault = decode_native(["F", "4", "postcondition failed in child", "0", "1", "9", "14"], "u8")
        self.assertEqual((fault.value, fault.location), ("post/child/false", (9,14)))
        for ty, value in [("bool", "2"), ("u8", "-1"), ("u8", "256")]:
            with self.assertRaises(RuntimeError):
                decode_value(value, ty)
        with self.assertRaises(RuntimeError):
            decode_native(["F", "3", "function-call budget exhausted", "0", "0", "1", "1"], "u8")

    def test_row_identity_and_arity(self):
        prefix = ["mul", "37", "6"]
        self.assertEqual(read_row(StringIO("mul\t37\t6\tok/222\n"), prefix, 1), ["ok/222"])
        for row in ("", "mul\t6\t37\tok/222\n", "add\t37\t6\tok/43\n",
                    "mul\t37\t6\tok/222\textra\n"):
            with self.assertRaises(RuntimeError):
                read_row(StringIO(row), prefix, 1)
