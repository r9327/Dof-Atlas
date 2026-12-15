"""Read cardinal map exits and explicit neighbor IDs from pinned PC assets."""
from collections import Counter, defaultdict, deque
from hashlib import sha1,sha256
from pathlib import Path
import argparse
import gzip
import json

MANIFEST="5f9820a52677123f815439ba9c2d274141fb77f25f000e5124090f7a9eb0cc2b"
RULES={
    "top":("bottom",64,lambda i:i<28,(0,-1)),
    "bottom":("top",4,lambda i:i>=532,(0,1)),
    "left":("right",16,lambda i:i%14==0,(-1,0)),
    "right":("left",1,lambda i:i%14==13,(1,0)),
}


def cell_component(walkable):
    """Use only the closest diagonal neighbors of the staggered grid."""
    coords = {(2*(i%14)+(i//14)%2,i//14) for i in walkable}
    if not coords:
        return False
    stack=[next(iter(coords))]
    done=set(stack)
    while stack:
        x,y=stack.pop()
        for dx in (-1,1):
            for dy in (-1,1):
                node=x+dx,y+dy
                if node in coords and node not in done:
                    done.add(node)
                    stack.append(node)
    return len(done)==len(coords)


def local_exits(row):
    cells=row.get("cellsData",[])
    ids={c.get("cellNumber") for c in cells}
    if len(cells)!=560 or ids!=set(range(560)):
        return None
    walkable={c["cellNumber"] for c in cells if c.get("mov")==1}
    if not cell_component(walkable):
        return None
    exits={}
    for side,(_,bit,edge,_) in RULES.items():
        dest=row.get(side+"NeighbourId")
        ok=sorted(c["cellNumber"] for c in cells
                  if c["cellNumber"] in walkable and edge(c["cellNumber"])
                  and type(c.get("mapChangeData")) is int and c["mapChangeData"]&bit)
        if ok and type(dest) is int and dest>0 and dest!=row.get("id"):
            exits[side]=(dest,ok)
    return exits


def build_links(exits,maps):
    """No connection invented by proximity or equal coordinates."""
    linked = defaultdict(list)
    for origin, sides in sorted(exits.items()):
        r=maps.get(origin)
        if not sides or not r or type(r.get("worldMap")) is not int or r["worldMap"]<=0:
            continue
        for direction,(dest,edge_cells) in sorted(sides.items()):
            v=maps.get(dest)
            if not v or v.get("worldMap")!=r["worldMap"]:
                continue
            reverse,_,_,delta=RULES[direction]
            inbound=(exits.get(dest) or {}).get(reverse)
            if not inbound or inbound[0]!=origin:
                continue
            if not all(type(w.get(k)) is int for w in (r,v) for k in ("posX","posY")):
                continue
            if (v["posX"]-r["posX"],v["posY"]-r["posY"])!=delta:
                continue
            linked[origin].append(dict(destination=dest,sortie=direction,cellules=edge_cells,
                                      cellules_réciproques=inbound[1],monde=r["worldMap"]))
    return dict(linked)


def validate_links(links,maps):
    """Check the archived reciprocal cardinal graph without decoding bundles again."""
    indexed={}
    def cells(values,side):
        return (isinstance(values,list) and bool(values)
                and all(type(i) is int and 0<=i<560 and RULES[side][2](i) for i in values)
                and len(set(values))==len(values))
    for origin,edges in links.items():
        if type(origin) is not int or origin<=0 or origin not in maps or not isinstance(edges,list):
            raise ValueError(f"Origine cardinale invalide : {origin}")
        a=maps[origin]
        for edge in edges:
            if not isinstance(edge,dict):
                raise ValueError(f"Sortie cardinale invalide : {origin}")
            dest,side=edge.get("destination"),edge.get("sortie")
            if (type(dest) is not int or dest<=0 or dest==origin or dest not in maps
                    or not isinstance(side,str) or side not in RULES or (origin,side) in indexed):
                raise ValueError(f"Destination ou direction cardinale invalide : {origin}")
            b=maps[dest]
            reverse,_,_,delta=RULES[side]
            world=a.get("worldMap")
            if (type(world) is not int or world<=0 or type(b.get("worldMap")) is not int
                    or b["worldMap"]!=world or type(edge.get("monde")) is not int or edge["monde"]!=world
                    or not all(type(row.get(k)) is int for row in (a,b) for k in ("posX","posY"))
                    or (b["posX"]-a["posX"],b["posY"]-a["posY"])!=delta
                    or not cells(edge.get("cellules"),side)
                    or not cells(edge.get("cellules_réciproques"),reverse)):
                raise ValueError(f"Preuve de sortie cardinale incohérente : {origin} → {dest}")
            indexed[origin,side]=edge
    for (origin,side),edge in indexed.items():
        back=indexed.get((edge["destination"],RULES[side][0]),{})
        if (back.get("destination")!=origin or back.get("cellules")!=edge["cellules_réciproques"]
                or back.get("cellules_réciproques")!=edge["cellules"]):
            raise ValueError(f"Sortie cardinale non réciproque : {origin}")


def paths(links,start):
    parents={start:None}
    todo=deque([start])
    while todo:
        here=todo.popleft()
        for edge in links.get(here, ()):
            if (d:=edge["destination"]) not in parents:
                parents[d]=here
                todo.append(d)
    return parents


def route(links,start,finish):
    parents=paths(links,start)
    if finish not in parents:
        return None
    steps=[finish]
    while parents[steps[-1]] is not None:
        steps.append(parents[steps[-1]])
    return steps[::-1]



def profile_trips(links, profiles, native, endpoints):
    from functools import lru_cache

    @lru_cache(maxsize=None)
    def anchors(q):
        return endpoints(native,q)

    result={}
    pending=defaultdict(list)
    field="transferts_candidats_dans_le_sous_graphe"
    for mode,plan in profiles.items():
        order=[card["quete"] for card in plan["etapes"]]
        legs=[]
        local=0
        for a,b in zip(order,order[1:]):
            frm,to=anchors(a)[1],anchors(b)[0]
            if not frm or not to:
                continue
            if frm[0]==to[0]:
                local+=1
                continue
            pending[frm[0]].append((legs,len(legs),a,b,to[0]))
            legs.append(None)
        result[mode]=dict(transferts_total=max(0,len(order)-1),même_carte=local)
        result[mode][field]=legs
    # One traversal per distinct origin across both profiles, but do not
    # retain all origin trees: only the requested paths survive each traversal.
    for start,requests in pending.items():
        seen=paths(links,start)
        for legs,i,a,b,finish in requests:
            if finish not in seen:
                continue
            path=[finish]
            while seen[path[-1]] is not None:
                path.append(seen[path[-1]])
            legs[i]=dict(quête_précédente=a,quête_suivante=b,cartes=path[::-1],changements=len(path)-1)
    for profile in result.values():
        profile[field]=[leg for leg in profile[field] if leg is not None]
    return result


def import_index(folder, native, source):
    global_index=folder/"passages-cartes-combinés.json"
    inputs=[global_index] if global_index.is_file() else sorted(folder.glob("passages-cartes-*.json"))
    if not inputs:
        return None
    stamps={}
    for line in (folder/"SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest,name=line.split("  ",1)
        if name in stamps:
            raise ValueError("Empreinte de carte dupliquée")
        stamps[name]=digest
    if source.get("sha256_manifeste")!=MANIFEST:
        raise ValueError("Cartes de déplacement hors version")
    links={}
    stats={}
    bundles={}
    for p in inputs:
        data=p.read_bytes()
        if sha256(data).hexdigest()!=stamps.get(p.name):
            raise ValueError("Sorties locales modifiées")
        r=json.loads(data)
        if r.get("manifest")!=MANIFEST:
            raise ValueError("Carte issue d’une autre version")
        for file,h in r["bundles"].items():
            if sha1((folder/file).read_bytes()).hexdigest()!=h or file in bundles:
                raise ValueError("Bundle de carte absent, modifié ou dupliqué")
            bundles[file]=h
        stats[p.stem]=r["cartes_examinées"]
        for mid,edges in r["sorties_par_données_cartes"].items():
            mid=int(mid)
            if mid in links or mid not in native["mapsinformation"]:
                raise ValueError("Carte absente ou répétée")
            links[mid]=edges
    validate_links(links,native["mapsinformation"])
    return dict(extraits_de_cartes=stats,bundles=bundles,cartes_avec_sorties=len(links),transitions=sum(map(len,links.values())),
                statut="sous-graphe des sorties cardinales PC ; ne décrit ni les portes ni les conditions du serveur",
                sorties=links)

def main():
    c=argparse.ArgumentParser(description=__doc__)
    for n in ("manifeste","assets","catalogue","sortie"):
        c.add_argument("--"+n,type=Path,required=True)
    arg=c.parse_args()
    if sha256(arg.manifeste.read_bytes()).hexdigest()!=MANIFEST:
        raise ValueError("Bundle d’une autre version")
    listing=json.loads((arg.assets/"manifest-maps.json").read_bytes())
    raw=gzip.decompress(arg.catalogue.read_bytes())
    doc=json.loads(raw)
    if doc["source"]["sha256_manifeste"]!=MANIFEST:
        raise ValueError("Données de cartes et catalogue hors version")
    maps={int(i):r for i,r in doc["tables"]["mapsinformation"].items()}
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION="6000.3.16f1"
    exits={}
    proof={}
    for item in listing:
        name=item["path"].rsplit("/",1)[1]
        if not name.startswith("mapdata_assets_world_"):
            continue
        assert item["path"]=="Dofus_Data/StreamingAssets/Content/Map/Data/"+name
        binary=(arg.assets/name).read_bytes()
        if sha1(binary).hexdigest()!=item["sha"]:
            raise ValueError(f"{name} ne correspond pas au manifeste")
        proof[name]=item["sha"]
        u=UnityPy.load(binary)
        for obj in u.objects:
            if obj.type.name!="MonoBehaviour":
                continue
            row=obj.read_typetree()
            mid=row.get("id")
            if type(mid) is not int or row.get("m_Name")!=f"map_{mid}":
                continue
            if mid in exits:
                raise ValueError(f"Carte native dupliquée : {mid}")
            exits[mid]=local_exits(row)
    links=build_links(exits,maps)
    r=dict(client="3.8.2.5",manifest=MANIFEST,bundles=proof,
           statut="sorties cardinales du client, sous-graphe partiel, pas de validation serveur",
           cartes_examinées=len(exits),cartes_reconnues_du_catalogue=len(maps.keys()&exits.keys()),
           cartes_avec_passage_candidat=len(links),transitions=sum(map(len,links.values())),
           sorties_par_données_cartes=links)
    arg.sortie.write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    print({k:v for k,v in r.items() if k!="sorties_par_données_cartes"})


if __name__=="__main__":
    main()
