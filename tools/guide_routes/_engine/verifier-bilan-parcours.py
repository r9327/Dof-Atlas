"""One read-only release check for both fixed guides and the reusable engine."""
import argparse
from collections import Counter
import inspect
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import re
from time import monotonic

ROOT=Path(__file__).parent
LOAD=lambda path:json.loads(path.read_bytes())
ids=lambda rows:{int(k):v for k,v in rows.items()}

def verify(snapshot):
    started=monotonic()
    v=run_path(str(ROOT/"verifier-relais-de-classe.py"))
    d,n,geo,plans=v["load"](snapshot)
    s=LOAD(snapshot/"rapport.json")
    cc=run_path(str(ROOT/"compiler-bilan-parcours.py"))
    cc["verify_compact_receipt"](s,d)
    official=run_path(str(ROOT/"compiler-progressions-dofus.py"))
    order=run_path(str(ROOT/"ordonner-conditions.py"))
    extract=run_path(str(ROOT/"extraire-recompenses-parcours.py"))
    ref=d["progressions_dofus_officielles"]
    ref={**ref,"progressions":ids(ref["progressions"])}
    pure=ids(d["index"]["succès_réductibles_à_des_quêtes"])
    emit=official["objective_quests"](n["achievementobjectives"],n["quests"],pure,extract["required"])
    overlap=official["compare"](ref,pure,{m:p["etapes"] for m,p in plans.items()},objective_refs=emit)
    assert overlap=={m:ids(a) for m,a in d["comparaison_aux_progressions_dofus_officielles"].items()}
    journal={k:ids(d["journal_compilé_depuis_le_client"][k]) for k in ("quêtes","objectifs_expliqués")}
    w=d["fenêtres_de_lancement_temporelles"]
    cond=d["conditions_de_lancement_compilées"]
    gaps=official["explain_gaps"](overlap,n,{**cond,"quêtes":ids(cond["quêtes"])},journal,
                                  {**w,"fenêtres":ids(w["fenêtres"])})
    scope=ids(d["dofus_récompensés_par_le_client"])
    result=cc["reconcile"](ref,overlap,gaps,scope,plans,n,journal,emit)
    classes=sorted({int(token[3:]) for b in v["PARSE"](n["quests"][1960]["startCriterion"])
                    for token in b if re.fullmatch(r"PG=\d+",token)})
    assert len(classes)==20 and 21 in classes
    geo_analyzer=run_path(str(ROOT/"compiler-connaissance-parcours.py"))
    linker=run_path(str(ROOT/"indexer-sorties-cartes.py"))
    routes=ids(d["déplacements_client"]["sorties"])
    geo_analyze=geo_analyzer["create_analyzer"](n,routes,linker["paths"])
    exits={a:{b["destination"] for b in edges} for a,edges in routes.items()}
    early=run_path(str(ROOT/"compiler-lot-depart.py"))
    engine_class=run_path(str(ROOT/"compiler-variantes-classe.py"))
    _,with_bridge=v["G"]["prepare_profiles"](geo,plans,v["PARSE"])
    for mode,plan in plans.items():
        rows=plan["etapes"]
        rank={row["quete"]:i for i,row in enumerate(rows)}
        assert len(rank)==len(rows)
        hard={row["quete"]:set(row["prerequis"])|set(row.get("ordre_avant",())) for row in rows}
        edges=sum(map(len,hard.values()))
        assert edges==s["profils"][mode]["liens_ordres_validés"]
        assert all(p in rank and rank[p]<rank[q] for q,ps in hard.items() for p in ps)
        results=result[mode]
        repaired,variants=engine_class["project"](with_bridge[mode],n,journal,v["PARSE"],engine_class["pinned_labels"](ROOT))
        assert {(r["classe"],r["quête"],r["pnj"]) for r in variants}=={(21,1960,8080),(21,1938,8043)}
        assert v["VIEW"](repaired)!=v["VIEW"](plan)
        assert [x["quete"] for x in repaired["etapes"]]==[x["quete"] for x in rows]
        replay,added=engine_class["project"](repaired,n,journal,v["PARSE"],engine_class["pinned_labels"](ROOT))
        assert repaired==replay and not added
        sim=engine_class["structural_rows"](repaired)
        scenarios={}
        for klass in classes:
            sequence=order["chronology"](sim,klass)
            if klass==21:
                points=[(2009,"rendu"),(2566,"prise"),(2566,"rendu"),(1960,"prise")]
                assert [sequence.index(p) for p in points]==sorted(sequence.index(p) for p in points)
            else:
                assert (2566,"prise") not in sequence
            started_quests=set()
            completed_quests=set()
            for q,action in sequence:
                if action=="prise":
                    assert q not in started_quests
                    started_quests.add(q)
                else:
                    assert action=="rendu" and q in started_quests and q not in completed_quests
                    completed_quests.add(q)
            assert started_quests==completed_quests
            scenarios[klass]=len(completed_quests)
        trip=d["déplacements_client"]["profils"][mode]
        for x in trip["transferts_candidats_dans_le_sous_graphe"]:
            assert rank[x["quête_suivante"]]==rank[x["quête_précédente"]]+1
            assert len(x["cartes"])>1 and x["changements"]==len(x["cartes"])-1
            assert all(b in exits[a] for a,b in zip(x["cartes"],x["cartes"][1:]))
        wcoverage=cc["walking_coverage"](plan,trip)
        # Separate the coverage of in-quest legs from the old frozen
        # between-card metrics: they have different endpoints and totals.
        interior=geo_analyze(geo,plan)
        results.update(liens_d_ordre_vérifiés=edges, scénarios_structurels_de_classe=scenarios,
                       lot_incarnam_astrub_wabbits=early["audit"](plan,n,geo,journal,routes),
                       variantes_affichées_en_mémoire=variants,
                       entre_fiches=wcoverage, liaisons_entre_phases=interior["stats"],
                       validation_en_jeu=False)
        assert not results["obligations_identifiées_absentes"]  # Known checkpoint, not a universal SLA.
        assert not results["écarts_de_checklist_non_expliqués"]
    pipeline=run_path(str(ROOT/"verifier-passages-atlas-ensembles.py"))["audit"]
    flags={k:True for k in inspect.signature(pipeline).parameters if k.startswith("include_")}
    full=pipeline(snapshot,**flags)
    for mode,checks in full["profils"].items():
        result[mode]["rejeu_du_moteur"]=dict(
            fiches=checks["fiches"], rappels_en_mémoire=checks["notes"],
            fiches_visées_par_les_rappels=checks["fiches_annotées"],
            marqueurs_de_succès=checks["marqueurs_de_succès"],
            deux_passages_identiques=not checks["cartes_différentes_au_second_passage"],
            contrôles_dans_le_pipeline=sorted(checks["preuves"]))
        assert checks["fiches"]==result[mode]["fiches"]
        assert result[mode]["rejeu_du_moteur"]["deux_passages_identiques"]
    assert full["empreintes_des_sorties_intactes"] and not full["guides_régénérés"]
    assert all(sha256((snapshot/k).read_bytes()).hexdigest()==v for k,v in s["sorties_sha256"].items())
    return dict(client=d["source"]["client"], profils=result, couverture_de_checklist=ref["stats"],
                sorties_intactes=len(s["sorties_sha256"]), guides_régénérés=0,
                secondes_en_local=round(monotonic()-started,2), certifié_en_jeu=False)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot",type=Path)
    cli.add_argument("rapport",type=Path)
    p=cli.parse_args()
    facts=verify(p.snapshot)
    p.rapport.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n")
    for mode,f in facts["profils"].items():
        print(mode,f["fiches"],"fiches",f["liens_d_ordre_vérifiés"],"liens d'ordre",
              len(f["scénarios_structurels_de_classe"]),"variantes de classe",
              f["quêtes_obligatoires_identifiées_et_présentes"],"prérequis récompenses",
              f["rejeu_du_moteur"]["rappels_en_mémoire"],"rappels",
              f["entre_fiches"], f["liaisons_entre_phases"])
        lot=f["lot_incarnam_astrub_wabbits"]
        print("  lot de départ",lot["transitions"],lot["avant"],lot["après"])
    print("Contrôle local en",facts["secondes_en_local"],"s ; sorties inchangées",facts["sorties_intactes"])
