"""Insert the permanent Source circuit then project a bounded Atlas review."""
from argparse import ArgumentParser
from hashlib import sha1, sha256
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent
LIMIT = 4 * 1024 * 1024
IDS = (2551, 2552, *range(2568, 2575))
ANCRE = 161  # Pinta returns to Amakna [2,-1]; next card is in the Bwork camp.
READER_FIELDS = ("quete", "nom", "actions_locales", "prealables_affichables", "succes_donjons")
READER_META = ("profil", "non_certifie", "couverture", "avis_reperes")

def load(path):
    return json.loads(path.read_bytes())

def encode(data):
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

def tables(directory, names):
    names_in_manifest = {
        row["path"].split("/")[-1].removeprefix("data_assets_").removesuffix("dataroot.asset.bundle"): row
        for row in load(directory / "dofus3-files.json")
    }
    manifest_digest = sha256((directory / "stable.manifest").read_bytes()).hexdigest()
    baseline = load(ROOT / "preuves-debut-aventure/releve-stable-3.8.2.5.json")
    if manifest_digest != baseline["manifeste_sha256"]:
        raise ValueError("Manifeste stable différent")
    result = {}
    witness = {}
    # Reparse the same bytes whose digest is checked; do not rely on an edited JSON extraction.
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = "6000.3.16f1"
    for name in names:
        raw = (directory / f"{name}.bundle").read_bytes()
        digest = sha1(raw).hexdigest()
        if digest != names_in_manifest[name]["sha"]:
            raise ValueError(f"Hash client invalide : {name}")
        witness[name] = digest
        content = next(obj.read_typetree()["references"]["RefIds"]
                       for obj in UnityPy.load(raw).objects if obj.type.name == "MonoBehaviour")
        key = "resultId" if name == "recipes" else "id"
        result[name] = {row["data"][key]: row["data"] for row in content
                        if key in row.get("data", {})}
    return result, {"client": "3.8.2.5", "sha256_manifeste": manifest_digest, "sha1_fichiers": witness}

def make_cards(table):
    q, s, o, h, f, r, items, maps = (
        table[n] for n in ("quests","queststeps","questobjectives","achievements",
                           "achievementobjectives","achievementrewards","items","mapsinformation"))
    authored = load(ROOT / "source-aventure-cartes.json")
    assert tuple(card["quete"] for card in authored) == IDS
    assert {f[i]["criterion"] for i in h[9104]["objectiveIds"]} == {f"(Qf={i})" for i in IDS}
    rewards = [i for aid in h[9104]["rewardIds"] for i in r[aid]["itemsReward"]]
    assert 34577 in rewards and items[34577]["level"] == 40
    source_rows = []
    observed = {}
    prev = None
    for card in authored:
        i = card["quete"]
        native = q[i]
        cond = "PZ=1" if prev is None else f"PZ=1&Qf={prev['quete']}"
        assert native["categoryId"] == 59 and not native["isEvent"] and native["startCriterion"] == cond
        assert len(native["startPosition"]) == 1
        start = native["startPosition"][0]
        m = maps[start["mapId"]]
        xy = [m["posX"], m["posY"]]
        assert xy == card["position"], (i, xy, card["position"])
        objectives = [o[oid] for sid in native["stepIds"] for oid in s[sid]["objectiveIds"]]
        deps = [] if prev is None else [prev["quete"]]
        zone = "Village d’Amakna" if prev is None else "La Source"
        source_rows.append({
            "quete": i, "nom": card["nom"], "zone": zone,
            "metadonnees_source": "client_pc_3.8.2.5_et_reperes_recoupes",
            "niveau_indicatif": native["levelMin"], "niveau_requis": None,
            "objectifs_documentes": len(objectives), "guides": ["dofus_de_la_source"],
            "depart_canon": {"map_id": start["mapId"], "position": f"[{xy[0]}, {xy[1]}]",
                             "monde": m["worldMap"], "zone": zone},
            "conditions_a_verifier": [cond], "prerequis": deps, "ordre_avant": [],
            "prealables_affichables": ([] if prev is None else [f"Termine d’abord « {prev['nom']} »."]),
            "actions_locales": [f"La Source · {len(source_rows)+1}/9. "
                + ("Donjons de la quête en mode aventure, pas en avancé." if prev else
                   "Chaîne permanente, indépendante du défi temporaire Bellaphone.")]
                + card["actions"],
        })
        observed[i] = {"prerequis": cond, "depart": start, "coord": xy,
                       "objectifs": [x["id"] for x in objectives]}
        prev = card
    assert sum(len(v["objectifs"]) for v in observed.values()) == 108
    return source_rows, observed

def reader_view(plan):
    data = {k: plan[k] for k in READER_META}
    data["etapes"] = [{k: row[k] for k in READER_FIELDS if k in row}
                      for row in plan["etapes"]]
    raw = encode(data)
    if not 1 <= len(data["etapes"]) <= 1500 or len(raw) > LIMIT:
        raise ValueError("Aperçu Atlas hors limite")
    return raw

def integrate(plan, avis, new_rows):
    gate = runpy.run_path(str(ROOT / "auditer-detours.py"))
    rules = load(ROOT / "criteres-quest.json")
    original = list(plan["etapes"])
    old_idx = gate["locate"](original)
    ix = old_idx[ANCRE] + 1
    assert original[ix]["quete"] == 163 and not (set(IDS) & old_idx.keys())
    # This is an insertion on a visit, not a prerequisite for the rest of the route.
    combined = original[:ix] + new_rows + original[ix:]
    for card in new_rows:
        rules[str(card["quete"])] = {"pre": card["prerequis"]}
    count = gate["gates"](combined, rules)
    rank = gate["locate"](combined)
    assert [r["quete"] for r in combined if r["quete"] not in IDS] == list(old_idx)
    assert rank[2551] == ix and rank[2574] + 1 == rank[163] and rank[163] < rank[827]
    plan["etapes"] = combined
    plan["objectifs_guides"]["dofus_de_la_source"] = {
        "titre": "Dofus de la Source", "objet": 34577, "succes_associes": [9104],
        "statut_source": "ordre_client_stable_apercu_non_certifie",
        "quetes": list(IDS), "bloquees_sans_evenement": [],
    }
    for objective in plan["objectifs_guides"].values():
        objective["fin_du_lot_documente"] = max((rank[q]+1 for q in objective["quetes"]), default=0)
    for cue in plan["avis_reperes"].values():
        cue["fiche"] = rank[cue["ancre"]] + 1
    for entry in avis["avis"]:
        cue = plan["avis_reperes"][str(entry["id"])]
        entry["repere_aventure"]["fiche"] = cue["fiche"]
        assert combined[cue["fiche"]-1]["nom"] == entry["repere_aventure"]["nom"]
    plan["couverture"]["quetes_planifiees"] = len(combined)
    plan["couverture"]["source_aventure_20261208"] = len(new_rows)
    proxy = gate["proxy"](combined)
    plan["couverture"].update(changements_zone_proxy=proxy["zones_source"],
                             zones_renseignees=proxy["zones_connues"],
                             changements_aires_depart_canon=proxy["changements_zone_canon"])
    return {"fiches": len(combined), "liens_ordre": count, "rang_source": [ix+1, rank[2574]+1],
            "repères_avis": len(plan["avis_reperes"]), "préexistant_ordre_identique": True}

def main():
    arg = ArgumentParser(description=__doc__)
    for name in ("base","stable","audit","editorial","sortie","preuves"):
        arg.add_argument("--"+name, type=Path, required=True)
    opt = arg.parse_args()
    project = runpy.run_path(str(ROOT / "generer-checklist-zones.py"))["project"]
    names = ("quests","queststeps","questobjectives","achievements",
             "achievementobjectives","achievementrewards","items","mapsinformation")
    table, proof = tables(opt.stable, names)
    cards, observed = make_cards(table)
    adventure, avis = (load(opt.base / f"{name}.json") for name in ("succes","avis"))
    input_hash = sha256((opt.base/"succes.json").read_bytes()).hexdigest()
    baseline = load(opt.audit)
    assert baseline["succes"]["fiches"] == len(adventure["etapes"])
    assert baseline["succes"]["octets"] == (opt.base/"succes.json").stat().st_size
    report = integrate(adventure, avis, cards)
    display = reader_view(adventure)
    output_hash = sha256(display).hexdigest()
    companion = project(adventure, baseline["succes"], output_hash)
    prep = encode(companion)
    assert len(prep) <= 512 * 1024
    report.update({"avant_octets": (opt.base/"succes.json").stat().st_size,
                   "lecteur_octets": len(display), "checklist_visites": len(companion["visites"]),
                   "avant_sha256": input_hash, "lecteur_sha256": output_hash})
    baseline["succes"]["fiches"] = len(adventure["etapes"])
    editorial = encode(adventure)
    baseline["succes"]["octets"] = len(editorial)
    for folder in (opt.sortie,opt.editorial,opt.preuves):
        folder.mkdir(parents=True, exist_ok=True)
    for name, data in {"succes.json": display, "avis.json": encode(avis),
                       "succes-preparatifs.json": prep}.items():
        (opt.sortie/name).write_bytes(data)
    for name in ("dofus.json", "dofus-preparatifs.json"):
        (opt.sortie/name).write_bytes((opt.base/name).read_bytes())
    for name in ("avis.json", "dofus.json", "dofus-preparatifs.json"):
        (opt.editorial/name).write_bytes((opt.sortie/name).read_bytes())
    (opt.editorial/"succes.json").write_bytes(editorial)
    (opt.preuves/"rapport.json").write_bytes(encode(report))
    (opt.preuves/"stable.json").write_bytes(encode(dict(proof, quetes=observed)))
    (opt.preuves/"audit-preparatifs-editorial.json").write_bytes(encode(baseline))
    print(json.dumps(report, ensure_ascii=False))

if __name__ == "__main__":
    main()
