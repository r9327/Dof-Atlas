"""Reconcile class bridge options without generating guides or consulting gameplay."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).parent
G = run_path(str(ROOT / "compiler-relais-de-classe.py"))
GEO = run_path(str(ROOT / "compiler-connaissance-parcours.py"))
PARSE = run_path(str(ROOT / "compiler-prerequis-global.py"))["normalized_choices"]
ARRAY = run_path(str(ROOT / "extraire-recompenses-parcours.py"))["array"]
VIEW = run_path(str(ROOT / "integrer-source-aventure.py"))["reader_view"]


def load(snapshot):
    receipt = json.loads((snapshot / "rapport.json").read_bytes())
    for name, h in receipt["sorties_sha256"].items():
        assert sha256((snapshot / name).read_bytes()).hexdigest() == h, name
    with gzip.open(snapshot / "catalogue-jeu.json.gz", "rt", encoding="utf-8") as source:
        doc = json.load(source)
    raw = {name: {int(k): v for k, v in t.items()} for name, t in doc["tables"].items()}
    report = doc["journal_compilé_depuis_le_client"]
    c = {key: {int(i): v for i, v in report[key].items()} for key in ("quêtes", "objectifs_expliqués")}
    geo = GEO["compile_all"](raw, c, ARRAY)
    plans = {mode: json.loads((snapshot / "editorial" / f"{mode}.json").read_bytes())
             for mode in ("succes", "dofus")}
    return doc, raw, geo, plans


def audit(snapshot):
    doc, raw, geo, base = load(snapshot)
    index, plans = G["prepare_profiles"](geo, base, PARSE)
    results = {}
    for mode, plan in plans.items():
        view = VIEW(plan)
        assert view == VIEW(base[mode]), "Les fiches destinées au lecteur restent identiques"
        assert plan["etapes"] == base[mode]["etapes"]
        proj = plan["relais_de_classe"]
        gas = proj["variantes"][1960]
        patt, iop = gas[21], gas[8]
        assert patt["après"] == 2009 and patt["prendre"] == 2566
        assert patt["dialogue_final_du_préalable"] == 19769 and patt["dernier_dialogue_avant_relais"] == 19687
        assert patt["départ"] == patt["prise_suivante"]
        assert patt["départ"]["carte"] == iop["départ"]["carte"] and patt["départ"]["pnj"] != iop["départ"]["pnj"]
        assert patt["fiche_ancre"] < patt["fiche_suite"]
        state = dict(classe=21, accès_confirmé=True, carte=191105024, pnj=8080)
        A = G["evaluate"]
        assert A(proj, 1960, state)["prochaine_quête"] == 2009
        assert A(proj, 1960, state | dict(quêtes_terminées=[2009]))["statut"] == "prise_de_classe_à_vérifier"
        assert A(proj, 1960, state | dict(quêtes_terminées=[2009], prises_disponibles=[2566]))["statut"] == "quête_de_classe_proposée_ici"
        assert A(proj, 1960, state | dict(quêtes_terminées=[2009], quêtes_actives=[2566]))["statut"] == "continuer_la_quête_de_classe"
        assert A(proj, 1960, state | dict(quêtes_terminées=[2009,2566], prises_disponibles=[1960]))["statut"] == "suite_proposée_ici"
        assert A(proj, 1960, state | dict(pnj=4329, quêtes_terminées=[2009,2566], prises_disponibles=[1960]))["statut"] == "prise_suivante_à_vérifier"
        for variant in gas.values():
            assert variant["relais_au_même_pnj_possible"] is False or variant["dernier_dialogue_avant_relais"]
        results[mode] = dict(fiches=len(plan["etapes"]), projection_octets=len(view),
            équivalent_lecteur=True, variantes_gaz=len(gas), patt=patt, iop=iop,
            à_vérifier=proj["ordre_à_vérifier"],
            profils_avec_options=sum(map(len, proj["variantes"].values())))
    return dict(client=doc["source"]["client"], résultats=results, écart=index["refus"],
                cibles_du_catalogue=len(index["variantes"]),
                classes_natives_du_gaz=len(PARSE(raw["quests"][1960]["startCriterion"])),
                guides_régénérés=0)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path)
    cli.add_argument("reçu", type=Path)
    args = cli.parse_args()
    facts = audit(args.snapshot)
    args.reçu.write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print({k: v for k, v in facts.items() if k != "résultats"})
    for mode, v in facts["résultats"].items():
        print(mode, v["variantes_gaz"], v["profils_avec_options"], v["patt"])
