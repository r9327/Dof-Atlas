"""Reorder bounded quest slices by known map handoffs, then proven walking gain."""
from copy import deepcopy
from functools import lru_cache
from itertools import permutations


def optimize(profile, native, fr, links, legacy, traverse, *, maximum=5, verified_returns=None):
    """Prefer fewer return-to-pickup map changes, not a shorter walk.

    Only compare fully known boundaries. At equal map-change counts, the new
    documented walking length must beat the old lower bound. Internal quest
    actions, doors, zaaps and server access are not measured here.
    """
    if not 2 <= maximum <= 6:
        raise ValueError("Fenêtre de comparaison hors limite")
    evidence={"verified_returns":verified_returns} if verified_returns else {}
    stops,bands,deps,holds,issues=legacy["constraints"](profile,native,fr,**evidence)
    original=[card["quete"] for card in profile["etapes"]]
    result=original[:]
    pinned=lambda q:q in holds or q not in bands

    @lru_cache(maxsize=None)
    def from_map(mid):
        parents=traverse(links,mid)
        distances={mid:0}
        for target,parent in parents.items():
            if parent is not None:
                distances[target]=1+distances[parent]  # parents discovered before children
        return distances

    @lru_cache(maxsize=None)
    def leg(a,b):
        pre,next_=stops.get(a),stops.get(b)
        if not pre or not next_ or not (s:=pre.turn_in) or not (t:=next_.take):
            return None
        if s.world<=0 or s.world!=t.world:
            return None
        bound=legacy["cost"](s,t)
        if s.map_id==t.map_id:
            return 0,0,0
        dist=from_map(s.map_id).get(t.map_id)
        if dist is None or dist<bound:
            return None
        return 1,bound,dist

    def segment(seq):
        checked=[leg(a,b) for a,b in zip(seq,seq[1:])]
        if None in checked:
            return None
        return tuple(sum(pair[i] for pair in checked) for i in range(3))

    changed=[]
    # Later permutations can unlock a better earlier window. Repeat a bounded
    # number of sweeps, stopping at the first one without a strict improvement.
    # Each accepted move reduces known map changes, or strictly improves
    # documented walking at equal map changes. Bound the offline search cost.
    for _ in range(4):
        previous_count = len(changed)
        for i in range(1,len(result)-2):
            if pinned(result[i]):
                continue
            band=bands[result[i]]
            end=i+1
            while end<min(i+maximum,len(result)-1) and not pinned(result[end]) and bands[result[end]]==band:
                end+=1
            for j in range(end,i+1,-1):
                old=result[i:j]
                enter,exit_=result[i-1],result[j]
                prev=segment([enter,*old,exit_])
                if prev is None:
                    continue
                old_changes,old_bound,old_known=prev
                if old_changes==0:
                    continue
                candidates=[]
                for new in permutations(old):
                    if list(new)==old:
                        continue
                    rank={q:n for n,q in enumerate(new)}
                    if any(rank[p]>=rank[q] for q in new for p in deps[q] if p in rank):
                        continue
                    cost=segment([enter,*new,exit_])
                    if cost is not None and (cost[0]<old_changes
                            or (cost[0]==old_changes and cost[2]<old_bound)):
                        drift=sum(abs(n-old.index(q)) for n,q in enumerate(new))
                        candidates.append((cost[0],cost[2],drift,new))
                if candidates:
                    changes,count,_,new=min(candidates)
                    result[i:j]=new
                    changed.append(dict(avant=old,après=list(new),entrée=enter,sortie=exit_,
                                        changements_carte_avant=old_changes,changements_carte_après=changes,
                                        ancien_minimum_cardinal=old_bound,ancien_chemin_documenté=old_known,
                                        nouveau_chemin_documenté=count))
                    break
        if len(changed) == previous_count:
            break

    if legacy["violations"](result,deps)!=issues:
        raise ValueError("La permutation des cartes a cassé un prérequis")
    if len(result)!=len(set(result)) or set(result)!=set(original):
        raise ValueError("La permutation des cartes ne doit ni ajouter ni retirer de quête")
    if not changed:
        return profile,changed
    new=deepcopy(profile)
    by_id={r["quete"]:r for r in new["etapes"]}
    new["etapes"]=[by_id[q] for q in result]
    legacy["reindex"](new)
    return new,changed
