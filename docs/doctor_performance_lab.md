# Atlas Doctor — Performance Lab approfondi

## Un seul pilote, aucune duplication de certification

**Entrée publique unique : `python -m tools.atlas_doctor perf`.**

Le mode standard conserve le benchmark Doctor existant. Le mode `--deep`
confie à Doctor la campagne exhaustive des guides ; il **ne relance pas**
simultanément le benchmark standard et **ne remplace pas** les certifications
Phase 8 RAM et Preload, qui restent les références de budget et comparabilité.

Le moteur `tools/benchmark_atlas_exhaustive.py` est un module interne
uniquement piloté par `tools.atlas_doctor_lib.exhaustive_performance`.
Il réutilise les échantillonneurs RAM/process-tree et les fonctions de
navigation Qt du benchmark Phase 8 : pas de deuxième implémentation de
collecte RSS, de réveil des preloads ou de lancement Qt.

## Commandes Doctor

```powershell
python -m tools.atlas_doctor perf
python -m tools.atlas_doctor perf --files-only
python -m tools.atlas_doctor perf --deep --cycles 2 --checkpoints 3
python -m tools.atlas_doctor perf --deep --cycles 5 --checkpoints 3 --diagnose-slow-ms 750
python -m tools.atlas_doctor perf --deep --cycles 2 --diagnose-guide guide_complet
python -m tools.atlas_doctor perf --deep --cycles 2 --profile-startup --diagnose-guide dofus_sylvestre
python -m tools.atlas_doctor perf --deep --cycles 2 --profile-startup --profile-imports
```

Le CI lance exactement `doctor perf --deep` dans un job séparé et ciblé
quand les fichiers du laboratoire changent, ou manuellement. L'exhaustif
ne devient jamais une nouvelle FULL automatique à chaque petite PR.

## Preuves générées sous artifacts/atlas_exhaustive/

- `guides.json` : mesures par guide, ouverture Home, P95/P99 de la boucle
  événementielle Qt, temps méthodes inclusif/exclusif, CPU/processus, RAM,
  I/O logiques, piles d'appels durant les blocages et checkpoints de parcours.
- `guides.csv` : synthèse triable.
- `guides.html` : rapport de lecture, sans ressources externes.
- `guides.doctor.json` : **verdict de Doctor**, vérification SHA exact,
  couverture du manifeste, statut et raisons de blocage.

Les 95 références de catalogue Ganymède sont distinguées des guides Atlas
réellement exécutables. Aucune référence non jouable n'est présentée comme
un parcours certifié. Un parcours échoué ou incomplet vaut `BLOCKED`.

L'option `--profile-startup` capture le CPU du premier chargement Qt, du preload et du catalogue ; elle **n'inclut pas les imports Python antérieurs à l'entrée du moteur** et ne doit pas servir de référence de temps non instrumenté.

L'option `--profile-imports` active le profilage CPython `-X importtime` dès l'entrée de l'interpréteur ; elle conserve `guides.imports.txt` et le TOP des imports dans le verdict Doctor. Ces durées sont instrumentées et non comparables aux temps standards.

Les mesures `cProfile`/`tracemalloc` sont volontairement plus intrusives ;
Doctor les déclenche sur les guides lents, en passage ultérieur, et leur
durée est **exclue des percentiles normaux**.

## Outils open source additionnels

- `py-spy` : profiler Python externe, option `--py-spy` via Doctor
  (installation séparée). Trace Speedscope, charge additionnelle à déclarer.
- `VizTracer` : trace Python/changement de threads pour reproduction ciblée,
  étude d'intégration optionnelle ; pas installé dans le runtime Atlas.
- `Scalene` 2.x : analyse CPU et allocations Python y compris sur Windows,
  option à étudier, ne pas imposer à toutes les PR.
- `Windows Performance Recorder/Analyzer` : traces Windows ETW natives,
  indispensable pour diagnostiquer les blocages GPU/Win32 et le vrai EXE.
- `Memray` : Linux/macOS seulement, ne doit pas être imposé sur Windows.

Aucun de ces outils optionnels n'est nécessaire à la certification actuelle.
Ne pas ajouter de dépendances d'instrumentation à l'application distribuée.

## Limites et suite nécessaire

La boucle Qt mesurée dans GitHub Actions tourne **offscreen**, et n'est pas
un indicateur FPS d'un bureau Windows. `tracemalloc` ne mesure pas les
allocations natives Qt, et les stacks échantillonnées suggèrent une cause
sans constituer une preuve de causalité. Les profils doivent être comparés
sur un même matériel, après plusieurs répétitions.

Pour enquêter sur le **démarrage > 1 min** vécu par l'utilisateur, ajouter
une campagne Windows desktop sur EXE/launcher : mise à jour, cache,
première image et première navigation réellement utilisable. Cette preuve
reste distincte de la mesure Qt offscreen.

Le lab reste volontairement un **outil de diagnostic**, pas un mécanisme
qui modifie les budgets existants ou déclare artificiellement les lenteurs
acceptables. Toute optimisation doit être associée au commit avant/après,
aux traces, et à une vérification de non-régression.

## Suite complète automatisée (volontaire, pas de nouvelle FULL)

Le workflow `.github/workflows/atlas-doctor-complete-benchmark.yml` orchestre **une seule fois**
les moteurs existants et leurs propres preuves, sans recréer de second benchmark :

- Doctor `perf --app` : 20 entrées × 10 cycles, preload Quêtes/Encyclopédie/Craft,
  CPU/RSS/process-tree/latences Qt, retour Home et 60 secondes de repos mesuré.
- Doctor `perf --app --one-core` : scénario séparé avec affinité CPU Windows
  **appliquée puis vérifiée**, 3 cycles et 60 secondes de repos. **Ce n'est
  pas un vrai ordinateur bas de gamme** et ne limite ni RAM ni disque.
- Doctor `perf --app --parallel-instances 8 --cycles 1` : huit
  **processus Atlas distincts** lancés en parallèle, profils APPDATA et TEMP
  isolés, préchargements et 20 routes contrôlés pour chaque processus.
  Preuves et logs par PID ; échec bloquant si un seul processus ou parcours
  manque. **Ce ne sont pas huit comptes DOFUS.**
- Doctor `perf --deep` : chaque guide Atlas exécutable, 2 passages, gardien
  de couverture du manifeste et attribution des coûts. Les sources Ganymède
  non exécutables restent distinctes.
- Phase 8 mémoire et préchargement : workflows canoniques réutilisés,
  budgets RAM historiques inchangés, comparaison cold/warm.
- Tests de contrats métiers internes représentatifs : navigation détaillée,
  identité, progression, succès, équipement, Craft, cartes, launcher,
  rollback et preload. Ils ne remplacent pas un essai humain de l'EXE.

La suite produit `artifacts/doctor_complete/suite.json` avec le SHA exact et
un état par étape. Une étape `skipped`, `cancelled` ou `failure` est
**bloquante** ; aucune réussite de navigation ne remplace une réussite de
preload ou de budget mémoire. La suite complète est opt-in et n'allonge pas
les certifications des PR ordinaires. Les campagnes de banc peuvent être
lancées sur la PR de développement, puis sur `main` via workflow_dispatch.

Limites bloquantes pour une vraie certification exhaustive de release :
8 clients **DOFUS** simultanés (distincts de huit personnages Atlas),
matériel faible réel, FPS Windows/DPI/GPU, véritable EXE/launcher et scénario
d'installation/MAJ/rollback réseau bout en bout. GitHub Hosted Windows en
Qt `offscreen` ne peut pas attester ces essais. Ils restent **NOT RUN**
dans le rapport, et nécessitent une station de test Windows graphique avec
un opérateur et des données de validation isolées. Les 5 placeholders du
menu ne deviennent pas des fonctionnalités certifiées.

## Doctor — cerveau central et attribution en pourcentage

La commande canonique `python -m tools.atlas_doctor evidence-hub --sha <SHA> --jobs-json artifacts/doctor_complete/jobs.json --source app_navigation=artifacts/quick_app/report.json`
réconcilie des preuves indépendantes de Doctor, UI, Graphify, CI, Memory,
Preload et Distribution **uniquement sur le même SHA complet**. Doctor ne
refait pas ces benchmarks. Chaque spécialiste conserve son rapport d'origine.

La campagne complète GitHub orchestre, en mode explicite et **sans publier** :
- 20 écrans Atlas × 10 cycles, préchargements Quêtes/Encyclopédie/Craft et RAM
  après retour Home, plus 60 s d'observation au repos ;
- 8 processus Atlas distincts avec stores temporaires isolés et affinité CPU
  à un cœur dans un autre scénario ; 26 guides × 2 passages ;
- les cinq scénarios Doctor UI réels (Qt offscreen, images capturées,
  contrôles de géométrie, interaction et exceptions) ;
- le **vrai paquet Windows candidat** : compilation AtlasApp.exe, launcher,
  installateur et installation automatique sur le runner, démarrage du binaire
  gelé, prérequis, données Craft, quêtes, guides/succès et SHA-256 de chaque
  fichier dans le ZIP et manifeste ;
- les contrats de mise à jour et de rollback, les tests métiers, la carte
  Graphify complète et la recherche AST de doublons du code par Doctor.

Le `doctor_evidence.json` contient l'inventaire de couverture des outils :
`PASS / FAIL / STALE / UNVERIFIED / NOT_RUN`. Un job absent, sauté ou échoué
ne peut pas devenir PASS. Les anomalies de versions, la provenance, les
suspects de travail répété et les sources d'origine sont conservés dans
`audit.html` et `suite.json`. Doctor `audit` et `report` joignent le
dernier dossier de preuves **seulement si le SHA correspond** ; sinon ils
signalent une preuve périmée ou absente.

**Comprendre les pourcentages :**

- Temps : durée chronométrée d'un constructeur, du preload, de l'ouverture
  de chaque écran et du retour Home divisée par la durée totale de la sonde.
  La partie non instrumentée est publiée, jamais masquée.
- CPU : différence de temps CPU du **processus Atlas** dans les mêmes phases,
  divisée par le temps CPU de ce processus durant la sonde. Les workers enfants
  ne sont pas attribuables de cette manière ; la proportion n'est pas un
  `% d'un cœur` ni une mesure de CPU physique par fonctionnalité.
- CI : pour chaque job GitHub, secondes réelles par étape divisées par la
  somme des étapes mesurées de **ce même job**. Les étapes de jobs parallèles
  ne sont pas additionnées. Utile pour distinguer dépendances, préparation
  des données, compilation, installation, tests et vérifications.
- RAM : le pic total du process-tree et sa phase, les snapshots Home,
  les deltas et les allocations Python ciblées sont affichés, **mais aucun
  faux pourcentage RAM par module** n'est calculé : les objets Qt, pages
  partagées, workers enfants et libérations rendent ces pics non additifs.
- « Doublons » : les coûts d'ouverture répétés à chaud signalent un
  **suspect**, pas une preuve de double exécution du code. Seules les
  conclusions de l'analyse AST Doctor/Graphify et des profils de fonctions
  ciblés peuvent étayer une suppression de source.

**Limites sans preuve automatique :** vrais huit clients DOFUS (distincts de
huit instances Atlas), rendu GPU/FPS sur poste Windows interactif, machine
bas de gamme physique, téléchargement et rollback d'une release publique
avec réseau réel, chaque modification métier de chaque panneau, placeholders
non développés. Ces éléments restent explicitement **NOT RUN**. Aucune
certification finale ne doit être accordée sur le seul fait qu'un bouton ou
une page s'ouvre.


## Rapport d'optimisation Doctor — issu des mesures du benchmark

Le workflow Doctor complet produit maintenant deux preuves supplémentaires,
**`optimization.json`** (machine) et **`optimization.md`**
(rapport lisible), dans les artefacts du **même SHA**. Elles réutilisent les
mesures déjà collectées, sans nouveau parcours Qt, ni deuxième benchmark.

Commande canonique, après le benchmark :

```powershell
python -m tools.atlas_doctor optimization-report --sha <SHA-COMPLET> --app-report artifacts/quick_app/report.json --hub-report artifacts/doctor_complete/doctor_evidence.json --ci-costs artifacts/doctor_complete/ci_step_costs.json
```

Pour comparer un candidat avec un rapport antérieur, ajouter
`--baseline artifacts/baselines/atlas_before.json`. Si le scénario,
le nombre de cycles, les options CPU/repos ou les routes ne correspondent
pas, Doctor refuse la comparaison. Même sur des scénarios compatibles,
le pourcentage de variation reste **directionnel** : il faut répéter
sur un matériel et un jeu de données comparables avant de promettre un
gain mesuré.

La table de recommandations P0/P1/P2 fournit les temps et pourcentages
mesurés, pics RSS et phase responsable, suspects de chargements répétés,
absence éventuelle de données de fonctions CPU et trous de couverture
UI/installation/mise à jour. Le profil détaillé des fonctions Python
n'apparaît que si un résultat Doctor `--deep --profile-startup` du
même commit est explicitement fourni avec `--guides`.

**Aucun faux pourcentage RAM par module** : Qt, workers et caches partagés
rendent les mesures RSS non additives. Doctor conserve une valeur
`null` plutôt que d'inventer une répartition. Un delta mémoire positif
au retour Home n'est pas une preuve de fuite et un coût répétitif n'est
pas une preuve de fonction dupliquée. Les actions internes de chaque
module, les FPS desktop réels et la mise à jour publique sur réseau réel
restent explicitement `NOT_RUN` jusqu'à vérification dédiée.

Ce rapport sert à prioriser des optimisations à partir de faits, il ne
modifie pas les seuils Phase 8 ni les verdicts Doctor/Graphify/CI.


## Atlas V4 — référence initiale de métrologie (V4-01, #466)

Cette section fixe un point de départ documentaire, **pas une nouvelle
certification ni une mesure P95**. Contrat maître #366, travaux historiques
#367 (C01/C04). Aucun changement de seuil Phase 8 ni de contrôle de fusion.
Le registre des exigences et les preuves restent chez leurs propriétaires.

### Observations existantes, 16 décembre 2026

SHA mesuré `65462e5e163a132003e0dee0772be39caac8a836`, [run Windows 49616719831](https://github.com/r9327/Dof-Atlas/actions/runs/49616719831),
Python 3.13.17, Qt offscreen. Artefacts `phase8-preload-benchmark-49616719831-1`
(`after.json`, `before.json`, `comparison.json`) et
`phase8-memory-49616719831-1` (`memory.json`, warmup froid/chaud).
Les deux sondes ont des protocoles distincts : ne pas agréger leurs RSS
ou temps comme s'ils étaient une seule série.

| Mesure (preload, après) | Observation ms |
|---|---:|
| Première peinture | 175,07 |
| Fin du preload depuis constructeur | 26 499,57 |
| Ouverture Quêtes après preload | 105,97 |
| Ouverture Succès après preload | 46,75 |
| Ouverture Guide après preload | 109,11 |
| Ouverture Craft après preload | 31,65 |
| Ouverture Équipement après preload | 5,22 |
| Premier détail Quête (ID 18) | 4 930,12 |
| Premier détail Succès (ID 20) | 5 392,88 |
| Premier détail Guide (alignement_bonta) | 118,25 |

La comparaison du run a pour base `a8f83334f34b98c2e381aa3a98e28c3e58fa5b70`.
Détail Quête : 4 251,87 → 4 930,12 ms ; détail Succès : 5 336,93 →
5 392,88 ms. Une observation ne prouve ni régression durable ni cause unique.
La compilation rich_quest_steps (2 913,22 ms) et le sous-processus de détail
Succès (5 206,823 ms) sont des pistes à confirmer par A/B V4-23.
La peinture à 175 ms ne prouve pas une première action utile ni le démarrage
du vrai EXE sous charge DOFUS.

### Protocole candidat à figer avant les optimisations

- Baseline et candidat : mêmes OS, CPU, RAM, stockage, DPI, versions
  Python/Qt/EXE, fixtures et empreintes des données, nombre de processus
  Atlas, charge DOFUS, énergie/affinité, scénario, options et stabilisation.
  Capturer les métadonnées effectivement disponibles ; ne pas inventer le
  matériel du runner. Séparer EXE natif, source et offscreen.
- Froid = processus neuf et état de cache explicitement préparé ; chaud =
  réutilisation déclarée du cache. Ne jamais purger les profils utilisateur.
  Séparer peinture, action acceptée, premier résultat utile et fin preload.
- Réutiliser `atlas_doctor perf --app`, `perf --deep`, Phase 8 et
  `optimization-report`; pas de deuxième sampler. Conserver effectifs,
  échantillons, P50/P95/P99/max, convention CPU (% capacité totale),
  I/O, RSS arbre et snapshots, high-water et phase des pics. P99 non
  probant si effectif trop faible ; les profils instrumentés restent séparés.
- Comparer chaque module intégré/isolé sur parcours identiques, puis 10/20/50
  cycles Home et stress prolongé. Vérifier annulation et libération réelle ;
  un delta RSS positif seul ne prouve pas une fuite. Mesurer aussi taille
  installée, caches/logs/temp/versions, espace temporaire et update NTFS/ReFS
  via les propriétaires de distribution ; ne pas compter DOFUS dans l'arbre Atlas.
- Cibles normatives de #366 : clic 50 ms, onglet 100 ms, Home 150 ms,
  recherche 200 ms, chaud 300 ms, froid 1 s (lourd justifié 2 s), EXE
  froid → Home utilisable 3 s (P95), Home ≤70 Mio, pic arbre ≤180 Mio,
  CPU repos <0,5 %, zéro gel >100 ms ou fuite confirmée. Ne pas modifier
  les seuils existants pour rendre un candidat vert. Les budgets spécifiques
  disque/I/O et la machine modeste de référence restent à fixer avant A/B.

### Réconciliation C04 : pic mémoire publié

Le delta #367 ne publiait le maximum des checkpoints qu'en diagnostic.
V4-01 conserve cette observation et consolide le pic utilisé par le contrôle
existant : maximum du sampler arbre, des checkpoints arbre et des observations
du processus parent (RSS courant et high-water natif). Le high-water du parent
est une borne inférieure, jamais additionnée aux enfants ou au warmup d'un
autre instant. La provenance du maximum et les valeurs intermédiaires sont
conservées ; aucun nouveau sampler, seuil ou contrôle de fusion.
Le contrat synthétique couvre les trois sources du maximum, les observations
invalides et le raccordement au rapport existant. Graphify non requis pour
ce changement borné de calcul.

Le banc exhaustif Guides réutilise la même consolidation pour ses champs
historiques `peak_process_tree_mb` et `peak_atlas_process_mb` ; le détail
`memory_peaks` conserve le maximum, ses sources et sa phase. Les quatre
points de capture existants (avant navigation, checkpoint, détail, Home)
conservent leurs observations scalaires. Aucun nouvel échantillonnage.
Les limites de la campagne exhaustive restent inchangées.

### Diagnostic Windows de développement, 16 décembre 2026

[Run 49850727461](https://github.com/r9327/Dof-Atlas/actions/runs/49850727461),
SHA mesuré `5f86e4883b66585519221abae5a953f443448e20`, Python 3.13.17,
Qt offscreen, diagnostic mémoire candidat seul, deux cycles de navigation.
Le job Windows et freshness ont réussi ; l'artefact memory.json indique :

| Observation | Mio |
| --- | ---: |
| Après preload (arbre) | 81,85 |
| Pic parent (high-water) | 131,62 |
| Pic arbre consolidé (sampler, phase preload) | 213,27 |
| Pic des checkpoints arbre | 128,31 |
| Dernier retour Home Guide (arbre) | 128,31 |

Au maximum arbre : parent 80,81 Mio et enfants 132,46 Mio. Dérive Home
Quêtes/Succès/Guide sur deux cycles : +1,80/+1,91/+2,23 Mio ; ce faible
effectif ne prouve ni fuite ni absence de fuite. Le pic dépasse la cible V3
180 Mio, le retour Home dépasse 70 Mio. Pas d'A/B sur environnement apparié,
ni preuve native EXE/DOFUS, ni mesure sur le SHA suivant.
Le Doctor-lot 49850579111 est BLOCKED sur le propriétaire exécutable
`tools/benchmark_phase8_memory.py` non autorisé dans le sélecteur main ;
les tests distants de ce lot sont NOT_RUN. Ne pas contourner le registre.

### Intégrité de la preuve et qualification OPTV (#466)

Le validateur existant `tools/phase8_memory_tolerance.py` refuse désormais
un pic arbre inférieur à l'une des observations publiées (sampler, maximum
parent, maximum checkpoint ou RSS/high-water de chaque étape disponible).
Le détail des échantillons de pic est également vérifié quand il est
publié ; son absence dans un ancien rapport n'ajoute pas de mesure.
Les observations invalides ne peuvent pas rendre le contrôle vert.
L'API du validateur, le workflow, la marge historique de 5 % et les
budgets Phase 8 restent inchangés.

Sources vérifiées sur `3c14298f04cd36cb1b00bb87ee3d331b65d94c1b` :

- **OPTV-018** : `tools/atlas_perf_attribution.py`, SpanAttributor,
  QtStallStackSampler et compteurs I/O ; traces locales de développement
  activées par les sondes existantes. OpenTelemetry backend non applicable
  au runtime desktop offline ; la sélection OSS Doctor le rejette.
  Pas de SDK ou de collecte distante ajoutés. Coût d'instrumentation à
  distinguer des mesures normales, surcoût natif non mesuré.
- **OPTV-030** : `tools/atlas_doctor_lib/runtime_benchmark.py` et
  `optimization_report.py` conservent effectifs, quantiles descriptifs et
  refus des environnements incompatibles. Les sondes Windows offscreen
  prouvent des parcours mesurés, pas le rendu desktop ni l'EXE utilisable.
  Pas de télémétrie continue distribuée ; preuve native NOT_RUN.
- **OPTV-031** : `tools/doctor_quick_app_probe.py` vérifie l'affinité
  à un cœur ; `tools/atlas_doctor_lib/parallel_app.py` isole huit
  processus Atlas. Ni ces simulations ni le runner CI ne constituent un
  PC modeste réel ou huit comptes DOFUS. Les essais réseau lent du
  launcher relèvent du propriétaire distribution (#285 / V4-35).
  Aucun essai natif ou coût utilisateur certifié.
- **OPTV-038** : consolidation et contrôle des preuves RAM implémentés ;
  quantiles runtime, normalisation CPU parent et synthèse I/O logiques
  Guides implémentés. A/B reproductible, profil matériel réel, CPU arbre,
  disque physique, EXE et charge DOFUS restent à établir avant certification.

### Inventaire maître et continuité

Le [plan #367 figé pour la revue](https://github.com/r9327/Dof-Atlas/blob/318473b9aee43b006c05c368155fd768a5a126aa/docs/performance/opti-v3-global-2026-11-04.md)
contient les 31 règles web, 36 OPT, 50 RAM et 20 constats D367.
Les quatre inventaires ont été retrouvés et leurs effectifs vérifiés ;
leurs statuts historiques ne sont pas transférés comme des PASS.
La comparaison des 36 issues V4 ouvertes avec les exigences machine de
#366 retrouve 43/43 IDs, chacun une fois comme propriétaire principal,
avec type et description identiques. Les 25 critères à 4/4 sont maintenus
par V4-36 (#502 / #539). Les dépendances V4 des contrats forment un graphe
sans cycle. La réévaluation de chaque preuve reste chez son propriétaire ;
aucun registre parallèle ni fermeture de #367.

### Comparabilité des preuves A/B

Le rapport d'optimisation Doctor existant refuse désormais les couples
aux paramètres communs absents, invalides, ou aux SHA identiques/invalides :
plateforme Qt, cycles, affinité demandée, repos, stabilisation et routes.
Les rapports Phase 8 exigent les trois métadonnées d'environnement
émises par la sonde (plateforme, Python, plateforme Qt explicite) et les
identifiants de détail Quest/Guide/Success ; une plateforme Qt vide
explicitement enregistrée reste valide (configuration par défaut).
Les séries répétées refusent également de mélanger des fixtures ou des
identifiants de machine d'une paire à l'autre. Un identifiant commun
reste déclaratif et ne prouve pas l'équivalence matérielle. Le calcul
du parcours complet reste délégué à
`phase8_deep_comparison`. Pas de nouveau benchmark ni de nouveaux seuils ;
les comparaisons restent directionnelles, jamais une preuve de matériel,
charge DOFUS ou gain certifié.

### Distributions des mesures runtime existantes

Le benchmark runtime Doctor publie désormais, pour chaque coût numérique
observé (démarrage, navigation Quêtes/Succès/Guide, détail, blocages Qt,
RSS parent, CPU parent et résumés des retours chauds), min, P50, P95,
P99 et max au rang supérieur, avec effectifs valides/prévus. Les valeurs
absentes, booléennes, négatives ou non finies ne deviennent jamais zéro ;
une distribution sans observation valide est omise. Une série lacunaire
porte `INCOMPLETE` ; en série complète, P95 avant 20 observations et P99
avant 100 restent `DESCRIPTIVE_ONLY`. `SAMPLED` signifie seulement que cet
effectif minimal est atteint, pas que le quantile est stable ou certifié.
Les médianes et l'alias historique `after` restent compatibles ; le rang
P50 peut différer de la médiane pour un effectif pair. Les strates de
chargement Succès restent limitées aux six coûts Succès historiques.
Une série refuse maintenant l'identité de révision/environnement manquante,
inconnue ou mixte, même quand tous les échantillons sont identiquement
incomplets.

Les clés imbriquées représentent les moyennes/maxima de chaque processus,
pas les observations individuelles de tous ses retours. Le suffixe JSON
`_mb`/unité historique MB désigne ici des Mio ; `% one core` désigne la
consommation du parent rapportée à un cœur pendant le repos échantillonné.
Le même échantillon indique maintenant la durée murale réellement observée
(`idle_cpu_observed_seconds`), le temps CPU parent (`idle_cpu_process_seconds`)
et le nombre de processeurs logiques déclaré par Python (`logical_cpu_count`).
`idle_parent_cpu_machine_capacity_percent` divise la consommation du parent
par ce nombre nominal, sans deuxième mesure. Ce n'est ni le CPU de l'arbre,
ni une mesure de capacité physique, d'affinité, de quotas ou de charge DOFUS.
Une valeur inconnue reste nulle ; une série refuse les dénominateurs mixtes
ou invalides. Une comparaison avec un ancien rapport sans dénominateur
conserve les coûts historiques communs, mais exclut le nouveau pourcentage.
La première peinture offscreen,
la sélection Guide suivie d'un court pump Qt et la disponibilité d'un
onglet ne sont pas la preuve du premier résultat utile natif. Aucun
nouveau capteur ni gain runtime ; CPU arbre, disque physique, EXE, profils
froid/chaud contrôlés et charge DOFUS restent à mesurer par leurs routes
canoniques. La comparaison A/B Succès reste limitée aux métriques de
première ouverture de sémantique inchangée.

### I/O logiques des parcours Guides

Le résumé JSON du banc exhaustif Guides publie `parent_logical_io` à
partir des compteurs `open_io` et `home_io` déjà collectés : lectures et
écritures logiques du processus parent, par ouverture et retour Home,
pompes Qt comprises. Seuls les parcours jouables réussis non profilés
alimentent ces distributions ; les aperçus, échecs et replays profilés
restent séparés dans leurs données brutes. Chaque compteur expose
l'effectif éligible, l'effectif valide, le total **observé** en octets,
P50/P95/P99/max au rang supérieur et un statut :
`NOT_RUN` (aucun parcours éligible), `UNAVAILABLE` (aucune mesure valide),
`INCOMPLETE` (couverture partielle), `OBSERVED` (couverture complète).
Zéro mesuré est distinct d'une absence ; les petits effectifs ne donnent
que des quantiles descriptifs. Aucun nouveau capteur ni changement de
seuil. Ces compteurs ne couvrent ni les workers, ni le débit du disque
physique (cache, I/O réseau, etc.), ni le volume installé, caches/logs
au repos, téléchargement ou rollback : ces mesures et leurs budgets
restent à qualifier avec les propriétaires correspondants.

### Prochaine action, sans refonte

Qualifier la machine Windows de référence et le jeu de données apparié,
les budgets ouverts par module/disque/I/O et la recette du vrai EXE ;
exécuter les contrats ciblés sur le candidat, puis les campagnes et la
certification requises. V4-02 et V4-03 restent dépendants de V4-01.

**État :** diagnostics Windows de développement exécutés sur les SHA
historiques indiqués ci-dessus. Le [run 49864637590](https://github.com/r9327/Dof-Atlas/actions/runs/49864637590)
sur `ab1c06179e7cd183d64fdedd25d84fe297e0a9fe` a publié trois échantillons
runtime et 31 distributions exploitables ; leurs P95/P99 restent descriptifs.
La comparaison Succès sur runner apparié est directionnelle, pas une
certification. Le suivi des tests du nouveau candidat et des artefacts
exact-SHA reste dans la PR #503. La campagne exhaustive Qt Guides,
la recette native Windows/DOFUS et la certification complète ne sont
pas attestées par ces diagnostics. Aucun gain runtime ni exigence
déclarée DONE.
