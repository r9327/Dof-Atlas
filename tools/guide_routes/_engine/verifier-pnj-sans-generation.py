"""Reconcile NPC visits without writing a route or changing player state."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
ROOT=Path(__file__).parent


def read_old(source, lock, *, tables=("quests","quest_steps","quest_objectives")):
    old={}
    for key in tables:
        file=key+".json"
        data=(source/file).read_bytes()
        stamp=lock["assets"][file]
        assert len(data)==stamp["size"] and sha256(data).hexdigest()==stamp["sha256"]
        body=json.loads(data)
        refs={t["rid"]:t["data"] for t in body["references"]["RefIds"] if "data" in t}
        index=body["objectsById"]
        rows={}
        for q,p in zip(index["m_keys"]["Array"],index["m_values"]["Array"],strict=True):
            if (r:=refs.get(p["rid"])) is not None:
                rows[q]=r
        old[key]=rows
    return old


def audit(snapshot, lock):
    api=run_path(str(ROOT/"compiler-passages-pnj.py"))
    array=run_path(str(ROOT/"extraire-recompenses-parcours.py"))["array"]
    parse=run_path(str(ROOT/"compiler-prerequis-global.py"))["normalized_choices"]
    with gzip.open(snapshot/"catalogue-jeu.json.gz","rt", encoding="utf-8") as source:
        r=json.load(source)
    raw={name:{int(k):v for k,v in rows.items()} for name,rows in r["tables"].items()}
    report=r["journal_compilé_depuis_le_client"]
    c={key:{int(i):v for i,v in report[key].items()} for key in ("quêtes","objectifs_expliqués")}
    old=read_old(ROOT/".assets-3.7.10.10",lock)
    index=api["witness"](raw,c,old,array,parse,excluded=lambda _:False)
    results={}
    for mode in ("succes","dofus"):
        base=json.loads((snapshot/"editorial"/f"{mode}.json").read_bytes())
        out,proof=api["analyze"](base,raw,index,render=True)
        assert [x["quete"] for x in out]==[x["quete"] for x in base["etapes"]]
        for pair in proof["rendus_potentiels"]:
            assert not api["ready_returns"](pair,None)
            fake=dict(carte=pair["carte"],pnj=pair["pnj"],objectifs_de_rendu_disponibles={
                t["quête"]:t["objectif"] for t in pair["objectifs"]})
            assert api["ready_returns"](pair,fake)
            fake["objectifs_de_rendu_disponibles"].pop(pair["objectifs"][0]["quête"])
            assert not api["ready_returns"](pair,fake)
        assert all(m["avant"]<len(v["actions_locales"]) for v in out for m in v.get("succes_donjons",()))
        for item in proof["prises_au_passage"]:
            item["quête_pendant_le_passage"]=raw["quests"][item["source"]]["nom"]
            item["quête_à_prendre"]=raw["quests"][item["suivante"]]["nom"]
        results[mode]=proof|dict(fiches_inchangées=len(out))
    return dict(catalogue=dict(quêtes_lues=len(raw["quests"]),
                dialogues_intermédiaires_recoupés=sum(map(len,index["passages"].values())),
                rendus_recoupés=sum(map(len,index["rendus"].values())),écarts=dict(index["limites"])),
                profils=results,profils_régénérés=0)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for key in ("catalogue","verrou","reçu"):
        cli.add_argument(key,type=Path)
    p=cli.parse_args()
    facts=audit(p.catalogue,json.loads(p.verrou.read_bytes()))
    p.reçu.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    print(facts["catalogue"])
    for mode,r in facts["profils"].items():
        print(mode,len(r["prises_au_passage"]),len(r["rendus_potentiels"]),r["à_revoir"])
        print([(t["quête_pendant_le_passage"],t["quête_à_prendre"],t["nom_pnj"],t["position"],t["niveau"])
               for t in r["prises_au_passage"][:8]])
