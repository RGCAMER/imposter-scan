import unittest

from imposter_scan.variants import (
    RULE_FAMILIES,
    Variant,
    generate_variants,
    normalize,
    parse_families,
)


def handles(variants):
    return [variant.handle for variant in variants]


class NormalizeTests(unittest.TestCase):
    def test_lowercases_and_strips_at_sign(self):
        self.assertEqual(normalize("@TeamTox"), "teamtox")

    def test_keeps_allowed_punctuation(self):
        self.assertEqual(normalize("  team-tox_eg.official "), "team-tox_eg.official")

    def test_drops_characters_no_handle_allows(self):
        self.assertEqual(normalize("Team Tox!/#"), "teamtox")

    def test_strips_leading_and_trailing_punctuation(self):
        self.assertEqual(normalize("--brand__"), "brand")

    def test_empty_input(self):
        self.assertEqual(normalize("   @  "), "")


class ConfusableTests(unittest.TestCase):
    def test_m_becomes_rn(self):
        variants = generate_variants("amer", families=["confusable"])
        self.assertIn("arner", handles(variants))

    def test_rn_becomes_m(self):
        variants = generate_variants("burn", families=["confusable"])
        self.assertIn("bum", handles(variants))

    def test_letter_l_becomes_digit_one_and_capital_i(self):
        variants = generate_variants("glass", families=["confusable"])
        self.assertIn("g1ass", handles(variants))
        self.assertIn("gIass", handles(variants))

    def test_digit_one_becomes_letter_l(self):
        variants = generate_variants("brand1", families=["confusable"])
        self.assertIn("brandl", handles(variants))

    def test_letter_o_becomes_zero_and_back(self):
        variants = generate_variants("boom", families=["confusable"])
        self.assertIn("b0om", handles(variants))
        back = generate_variants("b0om", families=["confusable"])
        self.assertIn("boom", handles(back))

    def test_rule_names_the_swap(self):
        variants = generate_variants("omen", families=["confusable"])
        rule = dict((v.handle, v.rule) for v in variants)["0men"]
        self.assertEqual(rule, "confusable o->0")


class AffixTests(unittest.TestCase):
    def test_suffix_with_each_joiner(self):
        variants = generate_variants("brand", families=["affix"])
        found = handles(variants)
        for expected in ("brandofficial", "brand-official", "brand_official", "brand.official"):
            self.assertIn(expected, found)

    def test_prefix(self):
        variants = generate_variants("brand", families=["affix"])
        found = handles(variants)
        for expected in ("officialbrand", "official-brand", "thebrand", "realbrand"):
            self.assertIn(expected, found)

    def test_common_suffixes_are_present(self):
        found = handles(generate_variants("brand", families=["affix"]))
        for suffix in ("support", "help", "eg", "2026"):
            self.assertIn("brand-%s" % suffix, found)

    def test_rule_mentions_the_affix(self):
        variants = generate_variants("brand", families=["affix"])
        rule = dict((v.handle, v.rule) for v in variants)["brand-official"]
        self.assertEqual(rule, "suffix -official")


class DoubledAndSeparatorTests(unittest.TestCase):
    def test_doubled_letter(self):
        found = handles(generate_variants("brand", families=["doubled"]))
        self.assertIn("bbrand", found)
        self.assertIn("brandd", found)

    def test_collapsing_an_existing_double(self):
        found = handles(generate_variants("brandd", families=["doubled"]))
        self.assertIn("brand", found)

    def test_separators_are_inserted_inside_the_word(self):
        found = handles(generate_variants("brand", families=["separator"]))
        for expected in ("b-rand", "br-and", "bra-nd", "bran-d", "b_rand", "b.rand"):
            self.assertIn(expected, found)

    def test_no_leading_or_trailing_separator(self):
        found = handles(generate_variants("brand", families=["separator"]))
        for handle in found:
            self.assertFalse(handle.startswith(("-", "_", ".")), handle)
            self.assertFalse(handle.endswith(("-", "_", ".")), handle)


class DeletionTests(unittest.TestCase):
    def test_single_character_removed(self):
        found = handles(generate_variants("brand", families=["deletion"]))
        self.assertIn("rand", found)
        self.assertIn("brnd", found)
        self.assertIn("bran", found)

    def test_short_handles_are_left_alone(self):
        self.assertEqual(generate_variants("abc", families=["deletion"]), [])


class GenerateVariantsTests(unittest.TestCase):
    def test_original_is_never_returned(self):
        variants = generate_variants("teamtox", max_variants=500)
        self.assertNotIn("teamtox", handles(variants))

    def test_duplicates_are_removed(self):
        variants = generate_variants("teamtox", max_variants=500)
        found = handles(variants)
        self.assertEqual(len(found), len(set(found)))

    def test_max_variants_caps_the_list(self):
        variants = generate_variants("teamtox", max_variants=7)
        self.assertEqual(len(variants), 7)

    def test_priority_order_starts_with_confusables(self):
        variants = generate_variants("omen", max_variants=2)
        self.assertEqual([v.rule.split()[0] for v in variants], ["confusable"] * 2)

    def test_family_order_is_respected(self):
        variants = generate_variants("bond", families=["deletion", "confusable"])
        rules = [v.rule for v in variants]
        self.assertTrue(rules[0].startswith("deleted"))
        first_confusable = next(i for i, rule in enumerate(rules) if rule.startswith("confusable"))
        self.assertGreater(first_confusable, 0)
        self.assertFalse(any(rule.startswith("deleted") for rule in rules[first_confusable:]))

    def test_short_results_are_dropped(self):
        variants = generate_variants("ab", max_variants=500)
        for variant in variants:
            self.assertGreaterEqual(len(variant.handle), 3)

    def test_variant_is_hashable_and_carries_its_rule(self):
        variant = Variant("brand1", "suffix 1")
        self.assertEqual(variant.handle, "brand1")
        self.assertEqual(len({variant, Variant("brand1", "suffix 1")}), 1)

    def test_every_variant_has_a_rule(self):
        for variant in generate_variants("teamtox", max_variants=100):
            self.assertTrue(variant.rule)

    def test_empty_brand_raises(self):
        with self.assertRaises(ValueError):
            generate_variants("  ")


class ParseFamiliesTests(unittest.TestCase):
    def test_default_is_every_family(self):
        self.assertEqual(parse_families(None), list(RULE_FAMILIES))

    def test_subset_keeps_canonical_order(self):
        self.assertEqual(parse_families("deletion,confusable"), ["confusable", "deletion"])

    def test_unknown_family_raises(self):
        with self.assertRaises(ValueError):
            parse_families("confusable,nope")


if __name__ == "__main__":
    unittest.main()
