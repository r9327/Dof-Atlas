"""Find exactly the relevant native reference tables in the locked manifest."""
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from
import sys

TARGETS={"alignmentranks","alignmentorders","alignmentsides","almanaxcalendars",
         "almanaxcategories","almanaxzodiacs","serverseasons","servergametypes","servercommunities","servers"}
PIN="5f9820a52677123f815439ba9c2d274141fb77f25f000e5124090f7a9eb0cc2b"
def manifest_entries(b, targets=None):
    targets=TARGETS if targets is None else frozenset(targets)
    if not targets or any(not t.isascii() or not t.isalpha() or t!=t.lower() for t in targets):
        raise ValueError("Noms de référentiels non valides")
    if sha256(b).hexdigest()!=PIN:
        raise ValueError("Manifeste client différent")
    u=lambda off:unpack_from("<I",b,off)[0]
    i=lambda off:unpack_from("<i",b,off)[0]
    s=lambda off:unpack_from("<H",b,off)[0]
    q=lambda off:unpack_from("<q",b,off)[0]


    def field(tab,n):
        vt=tab-i(tab)
        pos=vt+4+2*n
        rel=s(pos) if pos<vt+s(vt) else 0
        return tab+rel if rel else None


    def vec(tab,n):
        a=field(tab,n)
        if a is None:
            return 0,0
        a+=u(a)
        return a+4,u(a)


    def tables(tab,n):
        a,num=vec(tab,n)
        return (off+u(off) for off in range(a,a+4*num,4))


    def blob(tab,n):
        a,num=vec(tab,n)
        return b[a:a+num]


    out=[]
    for frag in tables(u(0),0):
        binds={}
        for row in tables(frag,1):
            name=blob(row,0).decode()
            part=name.split("/")[-1].removeprefix("data_assets_").removesuffix("dataroot.asset.bundle")
            if part not in targets or name!=f"Dofus_Data/StreamingAssets/Content/Data/data_assets_{part}dataroot.asset.bundle":
                continue
            chunks={blob(c,0).hex():q(field(c,1)) for c in tables(row,3)}
            if not chunks:
                chunks={blob(row,2).hex():q(field(row,1))}
            binds[row]=(name,chunks)
        if not binds:
            continue
        wanted={x for _,chunks in binds.values() for x in chunks}
        resolved={}
        for piece in tables(frag,2):
            payload=blob(piece,0).hex()
            for ch in tables(piece,1):
                ident=blob(ch,0).hex()
                if ident in wanted:
                    resolved[ident]=(payload,q(field(ch,2)) if field(ch,2) else 0)
        for row,(name,chunks) in binds.items():
            out.append(dict(path=name,sha=blob(row,2).hex(),size=q(field(row,1)),
                            chunks=[[*resolved[ident],length] for ident,length in chunks.items()]))
    if len(out)!=len(targets):
        raise ValueError("Tables référentielles manquantes ou dupliquées")
    return out


if __name__=="__main__":
    print(json.dumps(manifest_entries(Path(sys.argv[1]).read_bytes()),ensure_ascii=False,indent=2))
