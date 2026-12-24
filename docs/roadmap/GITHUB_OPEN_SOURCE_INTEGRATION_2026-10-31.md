# Outils open source étudiés

Lu par `tools/atlas_doctor_lib/oss_router.py` : garder les ID et le format des tableaux.
Règle : ne rien ajouter de ce qu'Atlas fait déjà. Une décision n'est pas une installation
ni une exécution. Aucun de ces outils n'entre dans l'app installée.

## Candidats

| ID | Projet | Avis initial | Suite |
|---|---|---|---|
| ATOSS-01 | [pytest-qt](https://github.com/pytest-dev/pytest-qt) | **ASSESS P0** | voir décision |
| ATOSS-02 | [Hypothesis](https://github.com/HypothesisWorks/hypothesis) | **ASSESS P0** | voir décision |
| ATOSS-03 | [pywinauto](https://github.com/pywinauto/pywinauto) | **ASSESS P0** | voir décision |
| ATOSS-04 | [pytest-benchmark](https://github.com/ionelmc/pytest-benchmark) | **OPTION P2** | voir décision |
| ATOSS-05 | [pytest-xdist](https://github.com/pytest-dev/pytest-xdist) | **OPTION P2** | voir décision |
| ATOSS-06 | [py-spy](https://github.com/benfred/py-spy) | **ADAPT_EXISTING P0** | voir décision |
| ATOSS-07 | [VizTracer](https://github.com/gaogaotiantian/viztracer) | **OPTION P1** | voir décision |
| ATOSS-08 | [Scalene](https://github.com/plasma-umass/scalene) | **OPTION P1** | voir décision |
| ATOSS-09 | [pyinstrument](https://github.com/joerick/pyinstrument) | **OPTION P2** | voir décision |
| ATOSS-10 | [psutil](https://github.com/giampaolo/psutil) | **ADAPT_EXISTING P1** | voir décision |
| ATOSS-11 | [msgspec](https://github.com/msgspec/msgspec) | **ASSESS P0** | voir décision |
| ATOSS-12 | [orjson](https://github.com/ijl/orjson) | **OPTION P1** | voir décision |
| ATOSS-13 | [ijson](https://github.com/ICRAR/ijson) | **OPTION P1** | voir décision |
| ATOSS-14 | [python-zstandard](https://github.com/indygreg/python-zstandard) | **OPTION P1** | voir décision |
| ATOSS-15 | [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | **ASSESS P1** | voir décision |
| ATOSS-16 | [ImageHash](https://github.com/JohannesBuchner/imagehash) | **ASSESS P1** | voir décision |
| ATOSS-17 | [fontTools](https://github.com/fonttools/fonttools) | **OPTION P2** | voir décision |
| ATOSS-18 | [ast-grep](https://github.com/ast-grep/ast-grep) | **ASSESS P1** | voir décision |
| ATOSS-19 | [Semgrep](https://github.com/semgrep/semgrep) | **ASSESS P1** | voir décision |
| ATOSS-20 | [Ruff](https://github.com/astral-sh/ruff) | **ASSESS P1** | voir décision |
| ATOSS-21 | [zizmor](https://github.com/zizmorcore/zizmor) | **ASSESS P1** | voir décision |
| ATOSS-22 | [Gitleaks](https://github.com/gitleaks/gitleaks) | **ASSESS P1** | voir décision |
| ATOSS-23 | [OSV-Scanner](https://github.com/google/osv-scanner) | **OPTION P1** | voir décision |
| ATOSS-24 | [Pydantic Evals](https://github.com/pydantic/pydantic-ai) | **OPTION P2** | voir décision |
| ATOSS-25 | [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python) | **OPTION P2** | voir décision |
| ATOSS-26 | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | **OPTION P2** | voir décision |
| ATOSS-27 | [MCP Inspector](https://github.com/modelcontextprotocol/inspector) | **OPTION P2** | voir décision |
| ATOSS-28 | [QtAwesome](https://github.com/spyder-ide/qtawesome) | **REJECT défaut** | voir décision |
| ATOSS-29 | [PyQtDarkTheme](https://github.com/5yutan5/PyQtDarkTheme) | **REJECT défaut** | voir décision |
| AT-SUP-01 | [jsonschema](https://github.com/python-jsonschema/jsonschema) | **TRIAL** | voir décision |
| AT-SUP-02 | [PyInstaller](https://github.com/pyinstaller/pyinstaller) | **ASSESS_EXISTING** | voir décision |
| AT-SUP-03 | [Nuitka](https://github.com/Nuitka/Nuitka) | **REFERENCE_ONLY** | voir décision |
| AT-SUP-04 | [pip-audit](https://github.com/pypa/pip-audit) | **CHOOSE_ONE** | voir décision |
| AT-SUP-05 | [Pydantic](https://github.com/pydantic/pydantic) | **DEFER** | voir décision |

### Décision de maintenance pour chacun des 34 candidats

| Référence | Décision | Raison | Preuve |
|---|---|---|---|
| **AT-SUP-01** | KEEP_EXISTING | Contrats JSON et fixtures invalides existants conservés  | – |
| **AT-SUP-02** | KEEP_EXISTING | Packager Windows propriétaire conservé (PyInstaller)  | – |
| **AT-SUP-03** | REJECTED | Nuitka serait un remplacement lourd du packager sans A/B Windows, coût et licences établis | – |
| **AT-SUP-04** | DEFERRED_WITH_REASON | pip-audit éventuel uniquement en diagnostic manuel de la lock, à comparer à OSV  | – |
| **AT-SUP-05** | REJECTED | Validation native des actions JSON couvre le besoin  | – |
| **ATOSS-01** | KEEP_EXISTING | Conserver les QSignalSpy/helpers PySide6 propriétaires : pytest-qt non nécessaire tant qu'un test de signal manquant n'est pas démontré | – |
| **ATOSS-02** | DEFERRED_WITH_REASON | Tests de propriétés Hypothesis opt-in branchés dans Doctor  | – |
| **ATOSS-03** | DEFERRED_WITH_REASON | pywinauto réservé à l'acceptation réelle Windows du Launcher #285 et d'Organizer #325  | – |
| **ATOSS-04** | REJECTED | Microbenchmark concurrent redondant avec Doctor Perf Lab  | – |
| **ATOSS-05** | REJECTED | Paralléliser les tests Qt/persistance avant isolation crée des interférences  | – |
| **ATOSS-06** | KEEP_EXISTING | Réutiliser l'option py-spy de Doctor Perf Lab  | – |
| **ATOSS-07** | REJECTED | VizTracer instrumente l'application et double py-spy/cProfile sans gel supplémentaire caractérisé | – |
| **ATOSS-08** | REJECTED | Scalene non qualifié sur Windows CPython 3.13 et surcharge non mesurée  | – |
| **ATOSS-09** | REJECTED | pyinstrument ferait doublon avec cProfile et py-spy  | – |
| **ATOSS-10** | KEEP_EXISTING | Collecteur RSS process-tree existant conservé  | – |
| **ATOSS-11** | KEEP_EXISTING | Conserver QuestSources et ses offsets : msgspec ne remplace rien sans parité charge réelle et gain RSS démontré | – |
| **ATOSS-12** | KEEP_EXISTING | stdlib JSON reste moteur runtime  | – |
| **ATOSS-13** | KEEP_EXISTING | Conserver l'index canonique  | – |
| **ATOSS-14** | KEEP_EXISTING | Conserver zlib et format Launcher  | – |
| **ATOSS-15** | DEFERRED_WITH_REASON | RapidFuzz serait consultatif dans le rapprochement des guides  | – |
| **ATOSS-16** | DEFERRED_WITH_REASON | ImageHash possède un essai borné sans suppression  | – |
| **ATOSS-17** | DEFERRED_WITH_REASON | fontTools possède un essai de métadonnées borné  | – |
| **ATOSS-18** | KEEP_EXISTING | Graphify AST existant fournit déjà les consommateurs  | – |
| **ATOSS-19** | REJECTED | Semgrep ferait doublon avec Ruff/zizmor/contrôles CI sans nouvelle règle démontrée | – |
| **ATOSS-20** | ADOPTED | Adaptateur Ruff approuvé, pin 0.17.3 et exécution Ubuntu réelle sur #42519891344, 86 findings sans auto-correction | – |
| **ATOSS-21** | KEEP_EXISTING | Adaptateur zizmor offline déjà approuvé, pin 1.30.1  | – |
| **ATOSS-22** | REJECTED | Gitleaks non activé automatiquement : aucun test contradictoire de valeur supplémentaire face aux contrôles secrets | – |
| **ATOSS-23** | DEFERRED_WITH_REASON | OSV-Scanner non sélectionné : arbitrage unique et probe sur lock nécessaires face à pip-audit | – |
| **ATOSS-24** | REJECTED | Pydantic Evals créerait un second évaluateur IA sans scénarios hors Doctor établis | – |
| **ATOSS-25** | REJECTED | OpenTelemetry introduirait une télémétrie et une charge au repos non justifiées  | – |
| **ATOSS-26** | HOLDING_ONLY | MCP Python SDK appartient au pont Holding, pas au runtime ou à Doctor local | – |
| **ATOSS-27** | HOLDING_ONLY | MCP Inspector sert à qualifier le pont Holding uniquement  | – |
| **ATOSS-28** | REJECTED | Icônes Unity existantes : QtAwesome créerait un deuxième thème | – |
| **ATOSS-29** | REJECTED | PyQtDarkTheme remplace la charte Unity et créerait des régressions UI | – |
