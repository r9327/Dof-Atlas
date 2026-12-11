"""Execute the offline route generator or verify an existing local snapshot."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
from pathlib import Path
from runpy import run_path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
import subprocess
import sys

ENGINE = Path(__file__).with_name("_engine")
ATLAS = ENGINE.parents[2]
# Game bundles and guide snapshots are local inputs and are not distributed
# by this tool. Only these data-only locations are mounted for the replay.
LOCAL_INPUTS = (
    "source-aventure-cartes.json",
    "criteres-quest.json",
    "preuves-mecanismes-atlas.json",
    "preuves-passage-atlas.json",
    ".assets-3.7.10.10",
    "connaissance-conditions-3.8.2.5",
    "connaissance-cartes-3.8.2.5",
    "connaissance-acces-serveur-3.8.2.5",
    "connaissance-transports-3.8.2.5",
    "preuves-ordre-fabrications",
    "preuves-debut-aventure/releve-stable-3.8.2.5.json",
    "rejeu-atlas-hors-ligne/atlas-code-base.tar.gz",
)

REGRESSION_INPUTS = (
    "validation-atlas-20261210",
    "preuves-raccourcis-sans-generation/audit.json",
    "preuves-raccourcis-sans-generation/SHA256SUMS",
    "preuves-relais-interieurs/audit.json",
    "preuves-remises-sans-carte/audit.json",
    "preuves-reperes-donjons/audit.json",
)


@contextmanager
def staging(inputs, *, regressions=False):
    with TemporaryDirectory(prefix="atlas-guide-routes-") as raw:
        temp = Path(raw)
        for script in ENGINE.glob("*.py"):
            copyfile(script,temp/script.name)
        for path in LOCAL_INPUTS + (REGRESSION_INPUTS if regressions else ()):
            source = inputs/path
            if not source.exists():
                continue
            target = temp/path
            target.parent.mkdir(parents=True,exist_ok=True)
            # Copy the ordinary JSON inputs: no symlink privilege is needed
            # on Windows. The native dump folders can be large.
            if source.is_file() and source.suffix == ".json":
                copyfile(source,target)
            else:
                try:
                    target.symlink_to(source.resolve(),target_is_directory=source.is_dir())
                except OSError:
                    if source.is_dir():
                        copytree(source,target)
                    else:
                        copyfile(source,target)
        yield temp


def main():
    parser = ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for name in ("bilan","generer","regressions"):
        sub=commands.add_parser(name)
        sub.add_argument("--inputs",type=Path,required=True,help="Sources locales obtenues et utilisables avec autorisation")
        if name!="regressions":
            sub.add_argument("--sortie",type=Path,required=True,help="Nouveau fichier ou dossier, hors dépôt et hors sources")
        if name=="bilan":
            sub.add_argument("--snapshot",type=Path,required=True,help="Instantané local (rapport, catalogue et deux aperçus)")
        elif name=="generer":
            sub.add_argument("--atlas",type=Path,default=ATLAS)
            sub.add_argument("--stable",type=Path,required=True,help="Client PC 3.8.2.5 : manifeste, bundles, localisation")
            sub.add_argument("--niveau",type=int,default=1)
    args=parser.parse_args()
    inputs=args.inputs.resolve()
    if not inputs.is_dir():
        parser.error("--inputs doit être un dossier existant")
    if args.command=="regressions":
        missing=[p for p in REGRESSION_INPUTS if not (inputs/p).exists()]
        if missing:
            parser.error("Références locales manquantes : "+", ".join(missing))
        with staging(inputs,regressions=True) as temp:
            cmd=[sys.executable,"-B","-m","unittest","discover","-s",str(temp),"-p","test_*.py","-v"]
            return subprocess.run(cmd,cwd=ATLAS,check=False).returncode
    out=args.sortie.resolve()
    blocked=(inputs,ATLAS)
    blocked+=((args.snapshot if args.command=="bilan" else args.atlas).resolve(),)
    if args.command=="generer":
        blocked+=(args.stable.resolve(),)
    if out.exists() or any(out.is_relative_to(p) for p in blocked):
        parser.error("--sortie doit être nouvelle et hors dépôt, sources et client")
    with staging(inputs) as temp:
        if args.command=="bilan":
            runner=run_path(str(temp/"verifier-bilan-parcours.py"))
            result=runner["verify"](args.snapshot.resolve())
            out.parent.mkdir(parents=True,exist_ok=True)
            with out.open("x",encoding="utf-8") as handle:
                json.dump({"schema_version":1,**result},handle,ensure_ascii=False,indent=2)
                handle.write("\n")
        else:
            runner=run_path(str(temp/"generer-guides-atlas.py"))
            plans,receipt,knowledge=runner["build"](args.atlas.resolve(),args.stable.resolve(),args.niveau)
            runner["publish"](out,plans,receipt,knowledge=knowledge)
            result=receipt
    print(json.dumps({"schema_version":1,"sortie":str(out),"certifié_en_jeu":False,
                      "profils":{mode:r["fiches"] for mode,r in result["profils"].items()}},ensure_ascii=False))

if __name__=="__main__":
    raise SystemExit(main())
