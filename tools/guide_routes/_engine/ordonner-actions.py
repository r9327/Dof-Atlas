#!/usr/bin/env python3
"""Replay and order one block of quest actions, without reading any game data.

Pure decisions shared by the action optimizer: sequence, stock and map-visit
audits, shared combats, then the exact or beam search. No file, no output.
"""
from collections import Counter
from functools import lru_cache
import re


def audit_sequence(seq,reference,profile,completed,expected_active=()):
    if Counter(x.action_id for x in seq)!=Counter(x.action_id for x in reference):
        raise ValueError("Le moteur n’a pas placé exactement les mêmes actions")
    known=set(completed); active=set(); done=set()
    for a in seq:
        if (not a.condition.matches(profile) or not a.prerequisites_quests<=known
                or not a.prerequisites_actions<=done):
            raise ValueError(f"Condition ou ordre empêchant l’action {a.action_id}")
        if a.is_start:
            if a.quest_id in known or a.quest_id in active:
                raise ValueError(f"Seconde prise de {a.quest_id}")
            active.add(a.quest_id)
        elif a.quest_id not in active:
            raise ValueError(f"Quête non active pour {a.action_id}")
        if a.completes_quest:
            if a.kind!="turn_in":
                raise ValueError("Une action non-rendu ne termine pas le bloc validé")
            active.remove(a.quest_id)
            known.add(a.quest_id)
        done.add(a.action_id)
    if active!=set(expected_active):
        raise ValueError("Statut actif ou terminé différent de la portion prévue")


def map_visits(seq, origin, exit_point):
    """Count stops on exact action maps, including the fixed entry and exit.

    Consecutive actions on the same map are one visit. A return after leaving
    that map is another visit; equal coordinates never identify two maps.
    Intermediate walking maps are not action stops and are not counted.
    """
    from itertools import groupby

    points = [origin.map_id, *(a.location.map_id for a in seq), exit_point.map_id]
    if any(type(mid) is not int or mid <= 0 for mid in points):
        raise ValueError("Visite sur une carte non identifiée")
    counts = Counter(mid for mid, _ in groupby(points))
    return dict(total=sum(counts.values()), distinctes=len(counts),
                revisites=sum(n-1 for n in counts.values()), par_carte=dict(sorted(counts.items())))


class StockInsuffisant(ValueError):
    def __init__(self,point):
        self.point=point
        super().__init__(f"Stock insuffisant pour {point['nom_objet']} : {point['stock_avant']} sur {point['quantite']}")


def stock_scenario(entries):
    out={}
    for entry in entries:
        match=re.fullmatch(r"([1-9]\d*)=([1-9]\d*)",entry)
        if not match or int(match[1]) in out:
            raise ValueError("Stock attendu sous forme ID=quantité, sans répétition")
        out[int(match[1])]=int(match[2])
    return out


def audit_inventory(seq,evidence,stock):
    """Replay exact shown/consumed stock checkpoints without granting items."""
    if any(type(i) is not int or i<=0 or type(n) is not int or n<0 for i,n in (stock or {}).items()):
        raise ValueError("Stock initial invalide")
    remaining=Counter(stock or {})
    log=[]
    for a in seq:
        origin=evidence[a.action_id]
        if a.kind == "craft":
            ingredients=origin.get("ingrédients", ())
            produced=origin.get("production")
            expected=tuple((x["objet"],x["quantite"]) for x in ingredients)
            if (not ingredients or not isinstance(produced,dict) or not a.requires_active_quest
                    or a.completes_quest or origin.get("carte")!=a.location.map_id
                    or len({i for i,_ in expected})!=len(expected)
                    or tuple((x.item_id,x.quantity) for x in a.item_requirements)!=expected):
                raise ValueError("Fabrication ou consommation non recoupée")
            if (any(type(i) is not int or i<=0 or type(n) is not int or n<=0 for i,n in expected)
                    or type(produced.get("objet")) is not int or produced["objet"]<=0
                    or type(produced.get("quantite")) is not int or produced["quantite"]!=1
                    or produced["objet"] in {i for i,_ in expected}):
                raise ValueError("Ressource ou résultat de fabrication ambigu")
            # Atomically check every ingredient before consuming any of them.
            for item in ingredients:
                i,n=item["objet"],item["quantite"]
                if remaining[i]<n:
                    raise StockInsuffisant(item|dict(action=a.action_id,carte=origin["carte"],
                                                     usage_objet="fabriquer",stock_avant=remaining[i]))
            for item in ingredients:
                i,n=item["objet"],item["quantite"]
                before=remaining[i]
                remaining[i]-=n
                log.append(item|dict(action=a.action_id,carte=origin["carte"],
                                     usage_objet="fabriquer",stock_avant=before,stock_après=remaining[i]))
            i=produced["objet"]
            before=remaining[i]
            remaining[i]+=produced["quantite"]
            log.append(produced|dict(action=a.action_id,carte=origin["carte"],
                                     usage_objet="produire",stock_avant=before,stock_après=remaining[i]))
            continue
        if "objet" not in origin:
            if a.item_requirements:
                raise ValueError("Objet sans ancre exacte")
            continue
        identity,qty,mode=(origin[k] for k in ("objet","quantite","usage_objet"))
        if mode not in {"montrer","donner"} or type(qty) is not int or qty<=0:
            raise ValueError("Usage d’objet non simulé")
        if len(a.item_requirements)!=1 or (a.item_requirements[0].item_id,a.item_requirements[0].quantity)!=(identity,qty):
            raise ValueError("Objet natif différent de l’action")
        point={k:origin[k] for k in ("objet","nom_objet","quantite","usage_objet","carte")}
        point.update(action=a.action_id,stock_avant=remaining[identity])
        if remaining[identity]<qty:
            raise StockInsuffisant(point)
        if mode=="donner":
            remaining[identity]-=qty
        log.append(point|{"stock_après":remaining[identity]})
    return log,dict(sorted(remaining.items()))


def minimum_initial_stock(actions, evidence):
    """Stock required at entry; showing is reusable, giving consumes."""
    spent, needed = Counter(), Counter()
    for action in actions:
        row = evidence[action.action_id]
        if 'objet' not in row:
            if action.item_requirements:
                raise ValueError('Objet sans preuve native')
            continue
        item, qty, mode = (row[k] for k in ('objet', 'quantite', 'usage_objet'))
        if type(item) is not int or item <= 0 or type(qty) is not int or qty <= 0 or mode not in ('montrer', 'donner'):
            raise ValueError('Stock automatique non simulable')
        needed[item] = max(needed[item], spent[item] + qty)
        if mode == 'donner':
            spent[item] += qty
    return dict(sorted(needed.items()))


def combat_key(action, evidence):
    row = evidence[action.action_id]
    if action.kind == 'combat' and row.get('type') == 6 and all(
            type(row.get(k)) is int and row[k] > 0 for k in ('monstre', 'carte', 'quantite')):
        return row['carte'], row['monstre']
    return None


def shared_combat_groups(actions, evidence):
    """Group contiguous, already active goals only; never grant a combat result."""
    groups = []
    i = 0
    while i < len(actions):
        first = actions[i]
        key = combat_key(first, evidence)
        group, seen = [first], {first.quest_id}
        j = i + 1
        while key and j < len(actions) and combat_key(actions[j], evidence) == key and actions[j].quest_id not in seen:
            group.append(actions[j])
            seen.add(actions[j].quest_id)
            j += 1
        if len(group) > 1:
            groups.append(dict(carte=key[0], monstre=key[1], actions=[a.action_id for a in group],
                               quêtes=[a.quest_id for a in group],
                               quantité=max(evidence[a.action_id]['quantite'] for a in group),
                               validation_en_jeu_requise=True))
        i = j
    return groups


def cardinal_measure(actions, origin, border, leg):
    maps = [origin.map_id, *(a.location.map_id for a in actions), border.map_id]
    edges = [(0,0) if a==b else leg(a, b) for a, b in zip(maps, maps[1:])]
    if any(v is None for v in edges):
        return None
    return tuple(sum(v[i] for v in edges) for i in range(2))


EXACT_ACTION_CHAINS = 4
EXACT_CURSOR_BUDGET = 7**4
MAX_ACTION_CHAINS = 24
MAX_CHAIN_ACTIONS = 12
MAX_BLOCK_ACTIONS = 144
WIDE_BEAM_WIDTH = 32
MAX_WIDE_WINDOWS = 64


def exact_action_search(lengths):
    """Use the exact search only within the historical cursor-state budget."""
    from math import prod

    lengths = tuple(lengths)
    return len(lengths) <= EXACT_ACTION_CHAINS and prod(n+1 for n in lengths) <= EXACT_CURSOR_BUDGET


def best_cardinal_sequence(actions, evidence, stock, completed, leg):
    """Bounded interleaving: visits first, walking evidence second.

    Small cursor spaces use the exact search. Larger windows use a deterministic
    beam and keep a feasible reference incumbent; no optimality claim there.

    An unindexed connection may only be reused in its original direction
    from the complete reference itinerary. It is not a new walking proof.
    The historical function name is retained for existing developer callers.
    """
    chains_by_quest = {}
    for i, action in enumerate(actions):
        chains_by_quest.setdefault(action.quest_id, []).append(i)
    chains = list(chains_by_quest.values())
    if (not 2 <= len(chains) <= MAX_ACTION_CHAINS or len(actions)>MAX_BLOCK_ACTIONS
            or any(not 2 <= len(c) <= MAX_CHAIN_ACTIONS for c in chains)):
        raise ValueError('Bloc d’actions hors limites')
    exact = exact_action_search(map(len,chains))
    for chain in chains:
        if (not actions[chain[0]].is_start or not actions[chain[-1]].completes_quest
                or any(actions[i].is_start for i in chain[1:])
                or any(actions[i].completes_quest for i in chain[:-1])
                or any(actions[i].completion_group or actions[i].prerequisite_quest_alternatives for i in chain)):
            raise ValueError('Chaîne d’actions non prise en charge')
    ends = tuple(map(len, chains))
    completed = frozenset(completed)
    origin, border = actions[0].location.map_id, actions[-1].location.map_id
    reference_maps = [origin, *(a.location.map_id for a in actions), border]
    if any(type(mid) is not int or mid <= 0 for mid in reference_maps):
        raise ValueError("Carte d’action non identifiée")
    reference_legs = set(zip(reference_maps, reference_maps[1:]))

    @lru_cache(maxsize=None)
    def transition(a, b):
        if a == b:
            return 0, 0, 0
        edge = leg(a, b)
        if edge is not None:
            return 1, 0, edge[1]
        if (a, b) in reference_legs:
            return 1, 1, 0
        return None

    by_index = [evidence[a.action_id] for a in actions]
    keys = [combat_key(a, evidence) for a in actions]
    # The cursor vector completely determines completed actions and consumed stock.
    @lru_cache(maxsize=4096 if exact else 512)
    def state(cursors):
        done, known, spent = set(), set(completed), Counter()
        for chain, n in zip(chains, cursors):
            for i in chain[:n]:
                done.add(actions[i].action_id)
                if by_index[i].get('usage_objet') == 'donner':
                    spent[by_index[i]['objet']] += by_index[i]['quantite']
            if n == len(chain):
                known.add(actions[chain[0]].quest_id)
        return done, known, spent

    def extensions(cursors, last):
        current = origin if last < 0 else actions[last].location.map_id
        done, known, spent = state(cursors)
        for k, (chain, n) in enumerate(zip(chains, cursors)):
            if n == len(chain):
                continue
            i = chain[n]
            action, row = actions[i], by_index[i]
            if not action.prerequisites_actions <= done or not action.prerequisites_quests <= known:
                continue
            if 'objet' in row and stock.get(row['objet'], 0) < spent[row['objet']] + row['quantite']:
                continue
            edge = transition(current, action.location.map_id)
            if edge is None:
                continue
            nxt = cursors[:k] + (n + 1,) + cursors[k + 1:]
            shared = int(last >= 0 and keys[i] is not None and keys[i] == keys[last]
                         and action.quest_id != actions[last].quest_id)
            yield nxt, i, (*edge, -shared)

    def cost_add(a, b):
        return tuple(x+y for x,y in zip(a,b,strict=True))

    def finish(last):
        edge = transition(actions[last].location.map_id, border)
        return (*edge, 0) if edge is not None else None

    zero = (0,) * len(chains)
    if not exact:
        # Keep a complete, replayed reference as incumbent. A truncated
        # frontier cannot make a partial sequence look like a valid solution.
        current, last, cost = zero, -1, (0,0,0,0)
        incumbent = None
        for expected in range(len(actions)):
            step = next((v for v in extensions(current,last) if v[1]==expected),None)
            if step is None:
                break
            current,last,delta = step
            cost = cost_add(cost,delta)
        else:
            if current == ends and (edge := finish(last)) is not None:
                incumbent = cost_add(cost,edge),tuple(range(len(actions)))

        # A lower bound on future visits is the count of distinct pending
        # action maps (plus the fixed exit), excluding the current map.
        # This is not a distance estimate and never merges equal coordinates.
        bits = {mid:1<<n for n,mid in enumerate(sorted(set(reference_maps)))}
        suffixes = []
        for chain in chains:
            suffix = [0]*(len(chain)+1)
            for n in range(len(chain)-1,-1,-1):
                suffix[n] = suffix[n+1] | bits[actions[chain[n]].location.map_id]
            suffixes.append(suffix)

        @lru_cache(maxsize=512)
        def pending_maps(cursors):
            mask = bits[border]
            for suffix,n in zip(suffixes,cursors,strict=True):
                mask |= suffix[n]
            return mask

        def lower_bound(cursors,last,cost):
            current = origin if last < 0 else actions[last].location.map_id
            return cost[0]+(pending_maps(cursors) & ~bits[current]).bit_count()

        from heapq import nsmallest

        frontier = {(zero,-1):((0,0,0,0),())}
        for _ in range(len(actions)):
            following = {}
            for (cursors,last),(cost,path) in frontier.items():
                for nxt,i,delta in extensions(cursors,last):
                    combined = cost_add(cost,delta)
                    if incumbent is not None and lower_bound(nxt,i,combined)>incumbent[0][0]:
                        continue
                    key = nxt,i
                    proposal = combined,(*path,i)
                    if key not in following or proposal<following[key]:
                        following[key] = proposal
            if not following:
                break
            def rank(entry):
                (cursors,last),(cost,path)=entry
                return lower_bound(cursors,last,cost),cost,path
            frontier = dict(nsmallest(WIDE_BEAM_WIDTH,following.items(),key=rank))
        else:
            for (cursors,last),(cost,path) in frontier.items():
                if cursors == ends and (edge := finish(last)) is not None:
                    proposal = cost_add(cost,edge),path
                    if incumbent is None or proposal<incumbent:
                        incumbent = proposal
        return [actions[i] for i in incumbent[1]] if incumbent is not None else None

    @lru_cache(maxsize=None)
    def visit(cursors,last):
        if cursors == ends:
            edge = finish(last)
            return (edge,()) if edge is not None else None
        best = None
        for nxt,i,delta in extensions(cursors,last):
            tail = visit(nxt,i)
            if tail is None:
                continue
            candidate = cost_add(delta,tail[0]),(i,*tail[1])
            if best is None or candidate<best:
                best = candidate
        return best

    best = visit(zero,-1)
    return [actions[i] for i in best[1]] if best is not None else None
