"""Generate bounded, route-bound visit checklists from the existing preparations."""
import argparse
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

PROFILES = ("succes", "dofus")
PREFIXES = {
    "À préparer : ": "objets",
    "À préparer selon tes étapes : ": "selon",
    "Entrée · si tu fais ce donjon sans trousseau : ": "entree",
    "Ocre, si l’âme te manque ": "capture",
}
INVENTORY = "Inventaire au départ : "
UNKNOWN = "Lieu à confirmer"
LIMIT = 512 * 1024


# Verified area-level fallbacks for cards without a unique native start:
# pinned maps support the area and the current Atlas quest gives the entry.
# These group preparation only, never create coordinates or new waypoints.
FALLBACK_AREAS = {
    2179: "Île de Pandala",         # Village [22,-29]
    623: "Île de Frigost",          # Cavernes Givrefoux [-76,-75]
    1863: "Landes de Sidimote",     # Caverne des Fungus [-14,31]
    2472: "Archipel de Valonia",    # Nouvelle Albuera [36,-76]
    2473: "Archipel de Valonia",    # Bastion des Marteaux-Aigris [32,-64]
    2200: "Île de Pandala",         # Entry to Éther via the cascade [21,-33]
    2411: "Île de Pandala",         # Native alternatives in Aerdala [21,-33]
    1309: "Île de Frigost",         # All four native starts are Frigost III
    1745: "Baie de Sufokia",        # First quest action, library [20,25]
    1945: "Île de Frigost",         # Épaves Silencieuses, ship hold [-48,-78]
    2041: "Bonta",                  # Route's documented Mériana at [-25,-52]
    2421: "Île de Pandala",         # Native alternatives in Aerdala [21,-33]
    2119: "Dimensions des Cavaliers",  # Native choices both in Désert de Misère
    2423: "Île de Pandala",         # Native alternatives in Aerdala [21,-33]
    2083: "Archipel des Écailles",  # Route's documented Tylezia at [-80,-12]
}


def area(card):
    native = card.get("depart_canon", {}).get("zone")
    text = native or card.get("zone")
    return text.split(" - ", 1)[0].strip() if text else FALLBACK_AREAS.get(card["quete"], "")


def records(step, evidence):
    actions = step["actions_locales"]
    index = 1 if step["quete"] == 439 else 0
    special_count = evidence["preparatifs_speciaux"]
    while index < len(actions):
        match = next(((p, k) for p, k in PREFIXES.items()
                      if actions[index].startswith(p) and k in {"objets", "selon"}), None)
        if match is None:
            break
        prefix, kind = match
        for line in actions[index][len(prefix):].removesuffix(".").split(" · "):
            yield kind, line
        index += 1
    for line in actions[index:index+special_count]:
        yield "special", line
    index += special_count
    while index < len(actions):
        line = actions[index]
        if line.startswith("Entrée · si tu fais ce donjon sans trousseau : "):
            yield "entree", line.split(" : ", 1)[1]
        elif line.startswith("Ocre, si l’âme te manque "):
            yield "capture", line
        else:
            break
        index += 1
    for line in step.get("prealables_affichables", []):
        if line.startswith(INVENTORY):
            for item in line[len(INVENTORY):].removesuffix(".").split(" · "):
                yield "inventaire", item


def project(plan, audit, digest):
    cards = plan["etapes"]
    seen = {e["quete"]: e for e in audit["fiches_verifiees"]}
    zones = [area(c) for c in cards]
    # One unspecified waypoint bracketed by the same area is an organizational
    # continuation only. It never grants a map, coordinates or an access claim.
    for i in range(1, len(zones)-1):
        if (not zones[i] and zones[i-1] and zones[i-1] == zones[i+1]
                and cards[i]["quete"] not in seen):
            zones[i] = zones[i-1]
    visits = []
    for label, indices in groupby(range(len(cards)), key=zones.__getitem__):
        indices = list(indices)
        rows = []
        for i in indices:
            if e := seen.get(cards[i]["quete"]):
                rr = list(records(cards[i], e))
                if (sum(k in {"objets", "selon"} for k, _ in rr) != len(e["objets"])
                        or sum(k == "special" for k, _ in rr) != e["preparatifs_speciaux"]
                        or sum(k == "inventaire" for k, _ in rr) != len(e["inventaire_depart"])
                        or bool(e["boss_ocre"]) != any(k == "capture" for k, _ in rr)
                        or bool(e["cles_trousseau"]) != any(k == "entree" for k, _ in rr)):
                    raise ValueError(f"Préparation déplacée ou audit périmé : {cards[i]['quete']}")
                rows.extend([i, k, v] for k, v in rr)
        if rows:
            visits.append({"zone": label or UNKNOWN, "debut": indices[0], "fin": indices[-1]+1,
                           "preparatifs": rows})
    return {"profil": plan["profil"], "version": 1, "sha256_parcours": digest, "visites": visits}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("apercu", "audit", "sortie"):
        parser.add_argument("--"+name, type=Path, required=True)
    opt = parser.parse_args()
    audit = json.loads(opt.audit.read_bytes())
    output = {}
    for key in PROFILES:
        raw = (opt.apercu/f"{key}.json").read_bytes()
        plan = json.loads(raw)
        if plan["profil"] != key or len(plan["etapes"]) != audit[key]["fiches"] or len(raw) != audit[key]["octets"]:
            raise ValueError(f"Profil ou audit incohérent pour {key}")
        data = project(plan, audit[key], sha256(raw).hexdigest())
        got = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if len(got) > LIMIT:
            raise ValueError(f"Checklist hors limite : {key}: {len(got)} octets")
        output[key] = (got, data["visites"])
    opt.sortie.mkdir(parents=True, exist_ok=True)
    for key, (raw, visits) in output.items():
        (opt.sortie/f"{key}-preparatifs.json").write_bytes(raw)
        print(key, len(visits), "passages", len({v["zone"] for v in visits}), "zones",
              sum(len(v["preparatifs"]) for v in visits), "repères", len(raw), "octets")


if __name__ == "__main__":
    main()
