"""Reconcile bundled pickups on the two frozen routes; do not generate output guides."""
from argparse import ArgumentParser
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).parent
G = run_path(str(ROOT / "compiler-prises-au-depart.py"))
LOAD = run_path(str(ROOT / "verifier-relais-de-classe.py"))
PARSE, VIEW = LOAD["PARSE"], LOAD["VIEW"]


def audit(snapshot):
    _, raw, geo, plans = LOAD["load"](snapshot)
    results = {}
    for mode, plan in plans.items():
        rows, proof = G["project"](plan, raw, geo, PARSE)
        after = {**plan, "etapes": rows}
        again, _ = G["project"](after, raw, geo, PARSE)
        assert again == rows
        assert [x["quete"] for x in rows] == [x["quete"] for x in plan["etapes"]]
        for old, new in zip(plan["etapes"], rows, strict=True):
            clean = [x for x in new["actions_locales"] if not x.startswith(G["START"])]
            assert old["actions_locales"] == clean
            assert all(old[k] == new[k] for k in old if k not in ("succes_donjons", "actions_locales"))
        results[mode] = proof | dict(fiches=len(rows), octets_lecteur=len(VIEW(after)),
                                     prises=sum(len(x["quêtes"]) for x in proof["arrêts_groupés"]))
    return dict(profils=results, guides_régénérés=0)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path)
    cli.add_argument("reçu", type=Path)
    args = cli.parse_args()
    facts = audit(args.snapshot)
    args.reçu.write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n")
    for p,r in facts["profils"].items():
        print(p, len(r["arrêts_groupés"]),r["prises"],r["non_proposés"])
        for g in r["arrêts_groupés"]:
            print(g["ancre"],g["consigne"])
