from __future__ import annotations

import os
import textwrap
import unittest

from tools.test_audit import mutation

SOURCE = textwrap.dedent('''\
    LIMIT = 3

    class Store:
        def ready(self, count: int = 1) -> bool:
            """Docstring is not a behaviour."""
            def inner():
                return count + 1
            if not inner() > LIMIT:
                raise ValueError(count)
            return True and count == 4
''')


class MutationTests(unittest.TestCase):
    def test_only_function_behaviour_is_mutated(self) -> None:
        rows = mutation.mutants(SOURCE)
        self.assertEqual({row["function"] for row in rows}, {"Store.ready"})
        self.assertTrue(all(row["line"] >= 7 for row in rows))
        self.assertEqual({row["operator"] for row in rows}, {
            "compare", "and_or", "drop_not", "arithmetic", "constant", "return_none", "drop_statement"})

    def test_every_mutant_compiles_into_different_code(self) -> None:
        namespace: dict = {}
        exec(compile(SOURCE, "store.py", "exec"), namespace)
        original = namespace["Store"].ready.__code__
        for mutant in mutation.mutants(SOURCE):
            code = mutation.mutated_code(SOURCE, "store.py", mutant)
            self.assertEqual((code.co_qualname, code.co_firstlineno), ("Store.ready", original.co_firstlineno))
            self.assertNotEqual(code, original, mutant)

    def test_critical_paths_have_one_domain(self) -> None:
        self.assertEqual(mutation.domain_of("app/network/progress_bridge.py"), "progression")
        self.assertEqual(mutation.domain_of("app/network/wire.py"), "capture_reseau")
        self.assertEqual(mutation.domain_of("app/distribution/user_data.py"), "sauvegardes")
        self.assertIsNone(mutation.domain_of("app/ui/theme.py"))
        for domain, patterns in mutation.CRITICAL.items():
            for pattern in patterns:
                self.assertTrue(list(mutation.ROOT.glob(pattern)), f"{domain}: {pattern} matches nothing")

    @unittest.skipUnless(hasattr(os, "fork"), "mutants run in forked processes")
    def test_fork_reports_detection_without_touching_the_parent(self) -> None:
        from app.core import character_identity

        test = ("tests.test_character_identity_contract.CharacterIdentityContractTests."
                "test_character_key_is_the_single_canonical_business_format")
        broken = compile("def character_key(character_id): return None", "x", "exec").co_consts[0]
        self.assertEqual(mutation._child([test], [], 60), {test: "ok"})
        self.assertEqual(mutation._child([test], [(character_identity.character_key, broken)], 60), {test: "bad"})
        self.assertEqual(character_identity.character_key(3), "character:3")


if __name__ == "__main__":
    unittest.main()
