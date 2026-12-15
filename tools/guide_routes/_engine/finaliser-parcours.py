"""Reconcile permanent Dofus and remove exact nonfunctional imported captions."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
from runpy import run_path

HOME = Path(__file__).resolve().parent
load = lambda file: json.loads(file.read_bytes())
ACTION_END = re.compile(r"(?:^|\s+)Mini-carte\s+L[’']aperçu de la carte sera affiché ici sur le site\.?\s*$")
KEKE = (1199, 1200, 1201)
DOTRUCHE = 1517
BOARD = 103548416


def index_native(file):
    return {entry["data"]["id"]: entry["data"] for entry in load(file)["references"]["RefIds"]
            if "id" in entry.get("data", {})}


def checked_native(assets):
    qu, ac, obj, steps, rewards = (index_native(assets / f"{n}.json") for n in
                                  ("quests", "achievements", "achievement_objectives",
                                   "quest_steps", "quest_step_rewards"))
    assert [obj[i]["criterion"] for i in ac[586]["objectiveIds"]["Array"]] == [
        "(Qf=1199)", "(Qf=1201)", "(QF>1200,0)"]
    assert qu[DOTRUCHE]["startCriterion"] == "OA=586&Sc=830&PL>109"
    for q in (*KEKE, DOTRUCHE):
        assert qu[q]["isEvent"] == 0
        assert qu[q]["startPosition"]["Array"] == [{"mapId": BOARD, "npcId": 1901}]
    assert 2131 in qu[DOTRUCHE]["stepIds"]["Array"]
    assert steps[2131]["rewardsIds"]["Array"] == [5252]
    assert rewards[5252]["itemsReward"]["Array"] == [{"values": {"Array": [15235, 1]}}]
    names = load(assets / "languages/fr.json")["entries"]
    return qu, names, steps


INSTRUCTIONS = {
    1199: [
        "Préparation Dotruche · à Astrub [3, -17], propose à Kerubim de réparer son plumeau.",
        "[1, -17] Entre dans la mine et combats le tofu de Gaztronom.",
        "[7, -19] Écoute Herdegrize jusqu’à la dédicace, puis demande-lui une plume.",
        "[4, -18] Parle au banquier puis à Snori dehors. À la taverne [6, -18], examine le balai à l’étage.",
        "[3, -17] Donne les trois plumes à Kerubim. Tu peux prendre les deux quêtes suivantes ensemble.",
    ],
    1200: [
        "[3, -17] Après « Scène de ménage », interroge Kerubim sur les copies d’objets légendaires.",
        "Bats les trois Xélors : [6, -16], [-3, -24] et [3, 1]. Les combats sont en solo. Si tu fais « Shushu et Lulu » au même moment, groupe [6, -16] avec ses passages dans Astrub ; fais les deux autres arrêts à tes passages dans les zones.",
        "[3, -17] Rapporte les trois caisses à Kerubim. Une seule réalisation suffit pour « Faire le keke ».",
    ],
    1201: [
        "[3, -17] Demande à Kerubim ce qui l’inquiète. À la taverne [6, -18], donne une bière d’Astrub à Gralahad ; raconte sa mission à Kerubim.",
        "[4, -15] Bats Gilou Aychwesh et ramène-le à Kerubim [3, -17]. Préviens Gralahad à la taverne [6, -18].",
        "[1, -19] Entre dans la maison de Marp. Combats avec Gralahad, reparle-lui, puis interagis avec le tonneau où est Kerubim.",
        "[0, -18] Montre le ticket à Hassen Cehef pour terminer et ouvrir les diligences d’Astrub.",
    ],
    DOTRUCHE: [
        "Dotruche · si tu as pris la quête chez Kerubim au passage pour « L’anneau de Tot », utilise le passage à la Volière de la fiche précédente. Vérifie que le boss t’a bien donné l’Œuf Fécondé de Haute Truche.",
        "Si tu as déjà l’œuf, ne refais pas le donjon. Si la quête n’était pas ouverte, vérifie les conditions au premier étage chez Kerubim [3, -17] avant de prévoir un nouveau combat.",
        "[3, -17] Au prochain passage à Astrub, rapporte l’œuf à Kerubim pour obtenir le Dotruche. Tu n’as pas besoin de bloquer la suite du Pourpre sur ce rendu.",
    ],
}


def new_card(qid, rules, native, *, family=(KEKE, DOTRUCHE)):
    prep, egg = family
    qu, names, steps = native
    fact = rules[str(qid)]
    plain = lambda q: names[str(qu[q]["nameId"])]
    starts = fact["depart_canon"]
    assert starts["map_id"] == BOARD
    need = list(fact["pre"])
    notes = [f"Niveau requis : {fact['niveau']}", *(f"Quête terminée : {plain(q)}" for q in need)]
    if qid == 1200:
        notes.append("Abonnement requis ; si le dialogue ou les combats ne sont pas accessibles, reviens au bon moment.")
    if qid == egg:
        need = list(prep)
        notes += ["Succès requis : Faire le keke.",
                  "Condition supplémentaire conservée : si Kerubim ne propose pas la quête, vérifie au PNJ avant de te rendre à la Volière."]
    return {
        "quete": qid, "nom": plain(qid), "zone": "Astrub - Cité d'Astrub",
        "niveau_indicatif": fact["niveau_indicatif"], "depart": [3, -17],
        "xp_source": None, "objectifs_documentes": sum(len(steps[s]["objectiveIds"]["Array"])
                                                       for s in qu[qid]["stepIds"]["Array"]),
        "prerequis_textuels_a_relire": 0, "metadonnees_source": "jeu_epingle_et_recoupement",
        "niveau_requis": fact["niveau"], "conditions_a_verifier": fact["conditions"], "depart_canon": starts,
        "guides": ["dotruche"], "prerequis": need, "ordre_avant": [1527] if qid == egg else [2004],
        "indices_fiches": [], "a_verifier": [], "prealables_affichables": notes,
        "actions_locales": list(INSTRUCTIONS[qid]),
    }


def finish(plan, rules, native, gate_tools):
    rows = plan["etapes"]
    orig = [r["quete"] for r in rows]
    by_id = {r["quete"]: r for r in rows}
    cleaned = 0
    for row in rows:
        result = []
        for action in row["actions_locales"]:
            value, changed = ACTION_END.subn("", action)
            if value.strip():
                result.append(value)
            cleaned += changed
        assert result, row["quete"]
        row["actions_locales"] = result
    assert not set((*KEKE, DOTRUCHE)) & by_id.keys() and cleaned > 0
    assert by_id[1977]["zone"] == "Astrub" and by_id[1977]["niveau_indicatif"] >= 25
    assert by_id[1526]["depart_canon"]["map_id"] == BOARD and by_id[1526]["niveau_indicatif"] >= 110
    early = orig.index(1977) + 1
    rows[early:early] = [new_card(q, rules, native) for q in KEKE]
    before = gate_tools["locate"](rows)
    rows.insert(before[1527] + 1, new_card(DOTRUCHE, rules, native))
    note = ("Même visite [3, -17] : dès le niveau 110, si « Faire le keke » est validé, prends « Un œuf pour "
            "Ecaflip » auprès de Kerubim à l’étage. Garde-la ouverte pour la Volière de « Comment perdre ses plumes ». "
            "Si elle n’est pas proposée, ne bloque pas le Pourpre.")
    gate_tools["add_at"](by_id[1526], "Mériana", note)
    gate_tools["add_at"](by_id[1527], "Donjon : Volière de la Haute Truche",
        "Dotruche, même combat : avec « Un œuf pour Ecaflip » active, vérifie l’œuf dans tes objets de quête après la Haute Truche. "
        "Ne quitte pas la salle avant le dialogue avec Janseb demandé par le Pourpre.", after=True)
    by_id[1977]["actions_locales"].append(
        "Si tu as atteint le niveau 25, profite de ton passage à Astrub pour préparer « Faire le keke », "
        "avant le futur passage à la Volière. Tu peux reporter les combats solo si ton personnage est trop juste.")
    rank = gate_tools["locate"](rows)
    assert [r["quete"] for r in rows if r["quete"] in by_id] == orig
    assert rank[2004] < rank[1977] < rank[1199] < min(rank[1200], rank[1201])
    assert max(rank[q] for q in KEKE) < rank[1526] < rank[1527] < rank[DOTRUCHE]
    old = plan["objectifs_guides"]["dofus_kaliptus"]
    assert old["quetes"] == [2035] and old["objet"] is None
    old["objet"] = 8072
    plan["objectifs_guides"]["dotruche"] = {
        "titre": "Dotruche", "objet": 15235, "quetes": [*KEKE, DOTRUCHE],
        "succes_associes": [586], "statut_source": "recoupe_non_certifie", "bloquees_sans_evenement": [],
    }
    for target in plan["objectifs_guides"].values():
        assert set(target["quetes"]) <= rank.keys()
        target["fin_du_lot_documente"] = max((rank[q] + 1 for q in target["quetes"]), default=0)
    for notice in plan["avis_reperes"].values():
        notice["fiche"] = rank[notice["ancre"]] + 1
    proxy = gate_tools["proxy"](rows)
    plan["couverture"].update(quetes_source_distinctes=len(rows), quetes_planifiees=len(rows),
        changements_zone_proxy=proxy["zones_source"], zones_renseignees=proxy["zones_connues"],
        changements_aires_depart_canon=proxy["changements_zone_canon"], dotruche_reperes=3)
    report = {
        "fiches": len(rows), "lots_documentes": len(plan["objectifs_guides"]),
        "ordre_controle": gate_tools["gates"](rows, rules),
        "variantes_structurelles": len(gate_tools["CLASSES"]),
        "residus_minicarte_supprimes": cleaned, "texte_action": sum(len(r["actions_locales"]) for r in rows),
        "itineraire_journal_seul": [r["quete"] for r in rows if any(
            t.startswith("Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.") for t in r["actions_locales"])],
        "dotruche_fiches": {str(q): rank[q] + 1 for q in (*KEKE, 1526, 1527, DOTRUCHE)},
    }
    return plan, report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--sortie", required=True, type=Path)
    args = parser.parse_args()
    args.sortie.mkdir(parents=True, exist_ok=True)
    assert args.base.resolve() != args.sortie.resolve()
    gate_tools = run_path(str(HOME / "auditer-detours.py"))
    native = checked_native(HOME / ".assets-3.7.10.10")
    rules = load(HOME / "criteres-quest.json")
    catalog = load(args.base / "avis.json")
    output = {}
    report = {}
    for key in ("dofus", "succes"):
        output[key], report[key] = finish(load(args.base / f"{key}.json"), rules, native, gate_tools)
    succes = output["succes"]
    for notice in catalog["avis"]:
        marker = succes["avis_reperes"][str(notice["id"])]
        assert notice["repere_aventure"]["nom"] == succes["etapes"][marker["fiche"]-1]["nom"]
        notice["repere_aventure"]["fiche"] = marker["fiche"]
    output["avis"] = catalog
    report["SHA256"] = {}
    for key, document in output.items():
        raw = (json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        assert len(raw) <= (512 * 1024 if key == "avis" else 4 * 1024 * 1024)
        (args.sortie / f"{key}.json").write_bytes(raw)
        report["SHA256"][key] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
