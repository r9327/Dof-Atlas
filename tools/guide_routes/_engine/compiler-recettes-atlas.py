"""Read the pinned recipe bundle and keep stock opt-in, never assumed."""
from collections import defaultdict, Counter
from hashlib import sha1,sha256
import json

STABLE="5f9820a52677123f815439ba9c2d274141fb77f25f000e5124090f7a9eb0cc2b"
BASENAME="data_assets_recipesdataroot.asset.bundle"


def client_rows(stable_manifest, bundle, listing):
    if sha256(stable_manifest.read_bytes()).hexdigest()!=STABLE:
        raise ValueError("Version de fabrication non recoupée")
    matches=[r for r in json.loads(listing.read_bytes()) if r["path"].split("/")[-1]==BASENAME]
    raw=bundle.read_bytes()
    stamp=sha1(raw).hexdigest()
    if len(matches)!=1 or matches[0]["sha"]!=stamp or matches[0].get("size",len(raw))!=len(raw):
        raise ValueError("Bundle de fabrication hors verrou")
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION="6000.3.16f1"
    refs=next(o.read_typetree()["references"]["RefIds"] for o in UnityPy.load(raw).objects
              if o.type.name=="MonoBehaviour")
    return [r["data"] for r in refs if "resultId" in r.get("data",{})], stamp


def compile_all(rows, items, names):
    def integer(v):
        return type(v) is int and v>0
    selected=defaultdict(list)
    rejected=Counter()
    for r in rows:
        result, job, skill=(r.get(key) for key in ("resultId","jobId","skillId"))
        if not all(integer(x) for x in (result,job,skill)) or result not in items:
            rejected["résultat ou métier absent du catalogue"]+=1
            continue
        iii, qqq=r.get("ingredientIds"),r.get("quantities")
        if (not isinstance(iii,(tuple,list)) or not isinstance(qqq,(tuple,list)) or not iii
                or len(iii)!=len(qqq) or len(iii)!=len(set(iii)) or result in iii
                or any(not integer(i) or i not in items or not integer(n) for i,n in zip(iii,qqq))):
            rejected["ingrédients non recoupés"]+=1
            continue
        name=names.get(str(items[result].get("nameId")))
        if not name or name!=names.get(str(r.get("resultNameId"))) or r.get("resultTypeId")!=items[result].get("typeId"):
            rejected["objet de sortie ambigu"]+=1
            continue
        ingredients=[dict(objet=i,quantité=n,nom=names.get(str(items[i].get("nameId"))))
                     for i,n in zip(iii,qqq)]
        if any(not a["nom"] for a in ingredients):
            rejected["nom d’ingrédient absent"]+=1
            continue
        record=dict(objet=result,nom=name,métier=job,compétence=skill,
                    niveau_de_l_objet=r.get("resultLevel"),ingrédients=ingredients)
        if record not in selected[result]:
            selected[result].append(record)
    return dict(recettes=dict(sorted(selected.items())),totaux=dict(
        lignes=len(rows),recettes=sum(map(len,selected.values())),objets_fabricables=len(selected),
        variantes=sum(len(r)>1 for r in selected.values()),raisons_de_rejet=dict(rejected)))


def prepare(item, recipes, *, stock=None, skills=()):
    if stock is not None and stock.get(item,0)>0:
        return dict(état="en_stock_déclaré",objet=item)
    ways=recipes.get(item,[])
    if not ways:
        return dict(état="aucune_recette_recoupée",objet=item)
    if len(ways)!=1:
        return dict(état="recette_à_choisir",objet=item,variantes=ways)
    r=ways[0]
    if stock is None:
        return dict(état="inventaire_et_métier_non_vérifiés",recette=r)
    missing=[{**a,"manque":a["quantité"]-stock.get(a["objet"],0)} for a in r["ingrédients"]
             if stock.get(a["objet"],0)<a["quantité"]]
    return dict(état="fabricable_dans_le_modèle" if not missing and r["compétence"] in skills
                else "préparation_requise",recette=r,ingrédients_manquants=missing,
                compétence_non_confirmée=r["compétence"] not in skills)
