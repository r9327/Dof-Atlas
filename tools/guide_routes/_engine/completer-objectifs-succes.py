"""Recover only exact, single objectives stated in the official client text."""
from collections import defaultdict
import re
import unicodedata


def form(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().replace("’","'").split())


def unaccented(text):
    return "".join(c for c in unicodedata.normalize("NFKD",text)
                   if not unicodedata.combining(c))


def make_resolver(tables):
    by_name=defaultdict(list)
    by_unaccented=defaultdict(list)
    for category in ("quests","areas","subareas","items","monsters"):
        for i,row in tables.get(category,{}).items():
            if isinstance(label:=row.get("nom"),str) and label.strip():
                label=form(label)
                by_name[category,label].append((category,i))
                by_unaccented[category,unaccented(label)].append((category,i))
    def entity(text,tables):
        norm=form(text.strip().strip('"«»“”'))
        matches=[e for kind in tables for e in by_name[kind,norm]]
        if not matches:
            matches=[e for kind in tables for e in by_unaccented[kind,unaccented(norm)]]
        return matches[0] if len(matches)==1 else None
    def resolve(row, objective_id):
        # A description is a reliable substitute only for a single missing
        # objective. It cannot say which part of a composite record is absent.
        if list(row.get("objectiveIds",())) != [objective_id]:
            return None
        text=row.get("description")
        if not isinstance(text,str) or not text.strip():
            return None
        s=form(text.strip().removesuffix("."))
        result=None
        if m:=re.fullmatch(r"atteindre le niveau ([1-9]\d{0,2})",s):
            if (level:=int(m[1]))<=200:
                result=dict(type="niveau_personnage",niveau_minimum=level)
        elif m:=re.fullmatch(r"atteindre le niveau om[ée]ga ([1-9]\d{0,3})",s):
            result=dict(type="niveau_oméga",niveau_minimum=int(m[1]))
        elif m:=re.fullmatch(r"atteindre le niveau ([1-9]\d{0,2}) dans (un|[1-9]\d{0,1}) métier(?:s)?",s):
            if (level:=int(m[1]))<=200:
                result=dict(type="niveau_métier",niveau_minimum=level,nombre_de_métiers=1 if m[2]=="un" else int(m[2]))
        elif m:=re.fullmatch(r"découvrir la zone (.+)",s):
            if e:=entity(m[1],("subareas","areas")):
                result=dict(type="découvrir_zone",cible=e)
        elif m:=re.fullmatch(r"terminer(?: ([1-9]\d{0,2}) fois)? la quête\s*:\s*(.+)",s):
            if e:=entity(m[2],("quests",)):
                result=dict(type="terminer_quête",cible=e,nombre=int(m[1] or "1"))
        elif m:=re.fullmatch(r"vaincre (?:le |la |l')(.+)",s):
            if e:=entity(m[1],("monsters",)):
                result=dict(type="vaincre_monstre",cible=e)
        elif m:=re.fullmatch(r"(posséder|ouvrir|fabriquer) ([1-9]\d{0,5}) (.+)",s):
            if e:=entity(m[3],("items",)):
                result=dict(type=m[1]+"_objet",nombre=int(m[2]),cible=e)
        elif m:=re.fullmatch(r"confectionner ([1-9]\d{0,5}) objet(?:s)?",s):
            result=dict(type="fabriquer_objet_quelconque",nombre=int(m[1]))
        elif m:=re.fullmatch(r"faire naître ([1-9]\d{0,5}) monture(?:s)?",s):
            result=dict(type="naissance_monture",nombre=int(m[1]))
        elif s=="confectionner un objet en mode coopératif":
            result=dict(type="fabrication_coopérative",nombre=1)
        elif s=="briser un équipement dans un concasseur":
            result=dict(type="briser_équipement",nombre=1)
        elif s=="réussir 1 challenge contre un groupe de niveau supérieur au sien":
            result=dict(type="challenge",nombre=1,groupe_de_niveau_supérieur=True)
        if result is None:
            return None
        return dict(**result,objectif=objective_id,source="description_officielle_du_client",
                    description_id=row.get("descriptionId"),critère_natif_présent=False)
    return resolve


def recover(tables, missing):
    resolve=make_resolver(tables)
    proven, unresolved = {},[]
    for a,o in sorted(missing):
        if (row:=tables.get("achievements",{}).get(a)) and (found:=resolve(row,o)):
            proven[a]=found
        else:
            unresolved.append((a,o))
    return proven,unresolved
