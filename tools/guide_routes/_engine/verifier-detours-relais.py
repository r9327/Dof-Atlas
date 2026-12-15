"""Measure documented sublegs, preserving both frozen editorial views."""
from argparse import ArgumentParser
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
ROOT=Path(__file__).parent
G=run_path(str(ROOT/"mesurer-detours-relais.py"))
V=run_path(str(ROOT/"verifier-relais-de-classe.py"))


def audit(snapshot, *, validate_projection=False):
    doc,native,geo,plans=V["load"](snapshot)
    projected={}
    pipeline=run_path(str(ROOT/"verifier-passages-atlas-ensembles.py"))["audit"](
        snapshot,include_phase_pickups=True,include_post_return=True, include_dungeon_modes=True,
        include_inventory_alternatives=True, include_threshold_preparations=True,
        include_mixed_stops=validate_projection,include_farm_zones=validate_projection,
        observe_projection=projected.__setitem__ if validate_projection else None)
    links={int(i):r for i,r in doc["déplacements_client"]["sorties"].items()}
    c={"objectifs_expliqués":{int(o):r for o,r in
        doc["journal_compilé_depuis_le_client"]["objectifs_expliqués"].items()}}
    proof=ROOT/"preuves-raccourcis-sans-generation"
    data=(proof/"audit.json").read_bytes()
    stamps=dict((n.removeprefix("*"),h) for h,n in (s.split(maxsplit=1)
                for s in (proof/"SHA256SUMS").read_text().splitlines()))
    expected=stamps.get("audit.json") or stamps.get("preuves-raccourcis-sans-generation/audit.json")
    assert sha256(data).hexdigest()==expected
    landmarks={int(i):v for i,v in json.loads(data)["catalogue"]["zaaps"].items()}
    output={}
    for mode,r in pipeline["profils"].items():
        k=r["preuves"]["relais_après_rendu"]["relais"]
        data=G["assess"](plans[mode],native,geo,links,k,compiled=c,landmarks=landmarks)
        for t in data["relais"]:
            for name in ("via_prise","direct"):
                maps=t.get(name)
                if maps:
                    assert all(q in {e["destination"] for e in links[p]} for p,q in zip(maps,maps[1:]))
        output[mode]=data
    result=dict(profils=output,empreintes_des_sorties_intactes=pipeline["empreintes_des_sorties_intactes"],
                guides_régénérés=0)
    if validate_projection:
        result["après_annotations_en_mémoire"]={
            mode:G["assess"](p,native,geo,links,pipeline["profils"][mode]["preuves"]["relais_après_rendu"]["relais"],
                             compiled=c,landmarks=landmarks) for mode,p in projected.items()}
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("snapshot",type=Path)
    cli.add_argument("reçu",type=Path)
    cli.add_argument("--valider-projection",action="store_true")
    args=cli.parse_args()
    facts=audit(args.snapshot,validate_projection=args.valider_projection)
    args.reçu.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n")
    for mode, r in facts["profils"].items():
        print(mode,r["états"])
        for t in r["relais"]:
            if "écart_documenté" in t:
                print(t["titre"],t["changements_avec_prise"],t["changements_sans_prise"])
