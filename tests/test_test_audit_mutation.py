from __future__ import annotations

import os
import textwrap
import types
import unittest
from unittest import mock

from app.core import character_identity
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
DETECTOR = ("tests.test_character_identity_contract.CharacterIdentityContractTests."
            "test_character_key_is_the_single_canonical_business_format")
BROKEN = next(item for item in compile("def character_key(character_id): return None", "x", "exec").co_consts
              if isinstance(item, types.CodeType))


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

    def test_guards_and_clauses_are_removed_only_on_request(self) -> None:
        extra = {row["operator"] for row in mutation.mutants(SOURCE, guards=True)} - {
            row["operator"] for row in mutation.mutants(SOURCE)}
        self.assertEqual(extra, {"drop_guard", "drop_clause_0", "drop_clause_1"})
        guard = next(row for row in mutation.mutants(SOURCE, guards=True) if row["operator"] == "drop_guard")
        namespace: dict = {"LIMIT": 3}
        exec(compile(SOURCE, "store.py", "exec"), namespace)
        with self.assertRaises(ValueError):
            namespace["Store"]().ready(1)
        namespace["Store"].ready.__code__ = mutation.mutated_code(SOURCE, "store.py", guard).replace(co_freevars=())
        self.assertFalse(namespace["Store"]().ready(1))

    def test_critical_paths_have_one_domain(self) -> None:
        self.assertEqual(mutation.domain_of("app/network/progress_bridge.py"), "progression")
        self.assertEqual(mutation.domain_of("app/network/wire.py"), "capture_reseau")
        self.assertEqual(mutation.domain_of("app/distribution/user_data.py"), "sauvegardes")
        self.assertIsNone(mutation.domain_of("app/ui/theme.py"))
        for domain, patterns in mutation.CRITICAL.items():
            for pattern in patterns:
                self.assertTrue(list(mutation.ROOT.glob(pattern)), f"{domain}: {pattern} matches nothing")

    def test_broken_function_is_detected_then_restored(self) -> None:
        for swaps, expected in (([], "ok"), ([(character_identity.character_key, BROKEN)], "bad")):
            reader, writer = os.pipe()
            try:
                mutation._run_swapped([DETECTOR], swaps, writer)
            finally:
                os.close(writer)
            with os.fdopen(reader, encoding="utf-8") as stream:
                self.assertEqual(stream.read().split("\n"), [f"start {DETECTOR}", f"{expected} {DETECTOR}", ""])
            self.assertEqual(character_identity.character_key(3), "character:3")

    def test_mutants_run_in_a_fork_or_are_refused(self) -> None:
        swaps = [(character_identity.character_key, BROKEN)]
        if hasattr(os, "fork"):
            self.assertEqual(mutation._child([DETECTOR], [], 60), {DETECTOR: "ok"})
            self.assertEqual(mutation._child([DETECTOR], swaps, 60), {DETECTOR: "bad"})
        with mock.patch.object(mutation, "os", types.SimpleNamespace()):
            with self.assertRaisesRegex(RuntimeError, "os.fork"):
                mutation._child([DETECTOR], swaps, 60)
        self.assertEqual(character_identity.character_key(3), "character:3")


if __name__ == "__main__":
    unittest.main()
