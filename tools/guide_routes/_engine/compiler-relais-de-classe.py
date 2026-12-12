"""Discover route branches gated by a class; never pick a class or update progress."""
from collections import Counter
import re

POS = r"([1-9][0-9]*)"
CLASS = re.compile("PG=" + POS)
FINISHED = re.compile("Qf=" + POS)
MAP = re.compile("Pm=" + POS)


def _atoms(branch, *regexes):
    """Match exact simple shapes, with each atom used once."""
    if len(branch) != len(regexes):
        return None
    values = []
    for pattern in regexes:
        candidates = [m for atom in branch if (m := pattern.fullmatch(atom))]
        if len(candidates) != 1:
            return None
        values.append(int(candidates[0][1]))
    return tuple(values)


def compile_bridges(index, parse):
    """A same-map or same-PNJ match is a cue, not proof of completion/availability."""
    quests = index["quêtes"]
    options, rejected = {}, Counter()
    for target, row in sorted(quests.items()):
        rule = row["critère_de_prise"]
        if "PG=" not in rule or "Qf=" not in rule or "Pm=" not in rule or row["événement"] or row["répétable"]:
            continue
        if not row["départs_tous_localisés"]:
            rejected["prises_de_la_suite_non_localisées"] += 1
            continue
        try:
            branches = parse(rule)
        except ValueError:
            rejected["syntaxe_non_modélisée"] += 1
            continue
        per_class = Counter()
        for branch in branches:
            cls = [int(m[1]) for atom in branch if (m := CLASS.fullmatch(atom))]
            if len(cls) != 1:
                break  # Other routes to the target may render this cue optional.
            per_class[cls[0]] += 1
        else:
            for branch in branches:
                facts = _atoms(branch, CLASS, FINISHED, MAP)
                if not facts:
                    rejected["critère_de_classe_supplémentaire_ou_inconnu"] += 1
                    continue
                cls, bridge, mid = facts
                if per_class[cls] != 1 or target == bridge:
                    rejected["choix_ambigu_pour_cette_classe"] += 1
                    continue
                special = quests.get(bridge)
                if (not special or special["événement"] or special["répétable"] or not special["départ_unique"]
                        or not special["journal_relié"]):
                    rejected["quête_intercalaire_sans_prise_exacte"] += 1
                    continue
                try:
                    prereq = parse(special["critère_de_prise"])
                except ValueError:
                    prereq = ()
                entry = _atoms(prereq[0], CLASS, FINISHED) if len(prereq) == 1 else None
                if not entry or entry[0] != cls or entry[1] in (bridge, target):
                    rejected["préalable_de_classe_non_simple"] += 1
                    continue
                previous = quests.get(entry[1])
                if not previous or previous["événement"] or not previous["journal_relié"]:
                    rejected["journal_du_préalable_non_disponible"] += 1
                    continue

                take = special["départs"][0]
                final = special["dernier_repère_du_journal"]
                anchor = take["carte"], take["pnj"]
                before = [a["objectif"] for a in previous["phases"][-1]["actions"]
                          if a["lieu"] and (a["lieu"]["carte"], a.get("pnj")) == anchor
                          and a["genre"] == "dialogue"]
                offers = [place for place in row["départs"] if place["carte"] == mid]
                # Astrub can use the same physical room for two classes.
                same_actor_end = (final["genre"] == "dialogue" and final["lieu"]
                                  and final["lieu"]["carte"] == mid and final.get("pnj") == take["pnj"])
                if len(offers) != 1 and same_actor_end:
                    offers = [place for place in offers if place["pnj"] == final["pnj"]]
                if len(offers) != 1:
                    rejected["pnj_suivant_indéterminé"] += 1
                    continue
                same_stop = bool(same_actor_end and offers[0]["pnj"] == final["pnj"])
                options.setdefault(target, {})[cls] = {
                    "classe": cls, "après": entry[1], "prendre": bridge, "puis": target,
                    "départ": take, "prise_suivante": offers[0],
                    "dialogue_final_du_préalable": before[0] if len(before) == 1 else None,
                    "dernier_dialogue_avant_relais": final["objectif"] if same_stop else None,
                    "relais_au_même_pnj_possible": same_stop,
                    "conditions_de_prise": sorted(prereq[0]),
                    "conditions_de_prise_suivante": sorted(branch),
                }
            continue
        rejected["alternative_sans_classe_unique"] += 1
    return dict(variantes=options, refus=dict(rejected))


def project_plan(index, plan):
    """Keep side branches adjacent to their unlock, not independent linear cards."""
    rank = {r["quete"]: i for i, r in enumerate(plan["etapes"], 1)}
    by_target, out_of_order = {}, []
    for target, variants in index["variantes"].items():
        if target not in rank:
            continue
        for cls, v in variants.items():
            previous, bridge = v["après"], v["prendre"]
            if previous not in rank or rank[previous] >= rank[target]:
                out_of_order.append(dict(classe=cls, quête=target, prérequis=previous))
                continue
            if bridge in rank and not rank[previous] < rank[bridge] < rank[target]:
                out_of_order.append(dict(classe=cls, quête=target, intermédiaire=bridge))
                continue
            by_target.setdefault(target, {})[cls] = v | {
                "fiche_ancre": rank[previous], "fiche_suite": rank[target],
                "fiche_intercalaire": rank.get(bridge),
            }
    return dict(variantes=by_target, ordre_à_vérifier=out_of_order)


def prepare_profiles(geographic, plans, parse):
    index = compile_bridges(geographic, parse)
    # Copy profile metadata; the linear guide contents stay identical.
    return index, {mode: plan | {"relais_de_classe": project_plan(index, plan)}
                   for mode, plan in plans.items()}


def evaluate(projection, target, state=None):
    """Suggest what to check now; never execute or assume a quest offer."""
    if not isinstance(state, dict) or type(state.get("classe")) is not int:
        return dict(statut="classe_non_renseignée")
    variants = projection["variantes"]
    options = variants.get(target) or variants.get(str(target), {})
    branch = options.get(state["classe"]) or options.get(str(state["classe"]))
    if branch is None:
        return dict(statut="pas_de_relais_prouvé")
    finished = state.get("quêtes_terminées")
    active = state.get("quêtes_actives")
    available = state.get("prises_disponibles")
    def contains(values, q):
        return (isinstance(values, (tuple, list, set, frozenset))
                and any(type(v) is int and v == q for v in values))
    def here(anchor):
        return (state.get("accès_confirmé") is True
                and type(state.get("carte")) is int and state["carte"] == anchor["carte"]
                and type(state.get("pnj")) is int and state["pnj"] == anchor["pnj"])
    journey = dict(relais=branch)
    if contains(finished, target) or contains(active, target):
        return journey | dict(statut="suite_déjà_prise")
    bridge = branch["prendre"]
    if contains(finished, bridge):
        if here(branch["prise_suivante"]) and contains(available, target):
            return journey | dict(statut="suite_proposée_ici", prochaine_quête=target)
        return journey | dict(statut="prise_suivante_à_vérifier", prochaine_quête=target)
    if contains(active, bridge):
        return journey | dict(statut="continuer_la_quête_de_classe", prochaine_quête=bridge)
    if not contains(finished, branch["après"]):
        return journey | dict(statut="préalable_à_confirmer", prochaine_quête=branch["après"])
    if here(branch["départ"]) and contains(available, bridge):
        return journey | dict(statut="quête_de_classe_proposée_ici", prochaine_quête=bridge)
    return journey | dict(statut="prise_de_classe_à_vérifier", prochaine_quête=bridge)
