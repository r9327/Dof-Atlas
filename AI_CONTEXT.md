# Dofus Atlas — AI Context Router

Ce fichier est une **carte de navigation** à consulter selon le besoin, pas une deuxième lecture intégrale obligatoire au démarrage. Il ne remplace jamais `AGENTS.md`, `ZERO_TRUST_RULES.md`, `DEVELOPMENT_GUARDRAILS.md`, `PERFORMANCE_GUARDRAILS.md` ni `PHASE_CERTIFICATION.md`.

## Préflight standard

Pour toute tâche non triviale, déterminer les chemins puis utiliser le plan
Doctor groupé ci-dessous (--startup). Il vérifie l'état Git et l'index, et
sélectionne le work card indépendant; ne pas relancer systématiquement
ai_context status ou task_profiles. Vérifier séparément la divergence de PR
distante selon AI_ENTRYPOINT.md. Lire ensuite les sources, appels/consommateurs
et vérité canonique avant modification. Si le périmètre est inconnu, utiliser
les commandes de navigation plus bas avant de planifier.

## Analyse structurelle avec Graphify

Pour tout refactor non trivial, suppression ou déplacement de code, analyse de dépendances/cycles, recherche de consommateurs, nettoyage d'architecture ou estimation de blast radius, Graphify fait partie du préflight obligatoire.

- Lire `GRAPHIFY.md`.
- Utiliser un graphe correspondant au SHA candidat exact quand il existe.
- En local, consulter `tools.atlas_doctor graph --json`, puis générer/rafraîchir explicitement avec `tools.atlas_doctor graph --rebuild` avant la modification structurelle.
- Utiliser `tools.agent plan --structural --json` pour les refactors, suppressions/déplacements, recherches de consommateurs, dépendances/cycles et consolidations ; le plan courant sans ce flag ne force pas de scan coûteux.
- Sur GitHub sans shell local, utiliser l'artifact `Graphify Code Map` du SHA exact si disponible.
- Inspecter le sous-graphe pertinent, les hubs, cycles et liaisons inter-domaines avant d'éditer.
- Vérifier ensuite les relations importantes dans le code courant et les tests : Graphify guide l'analyse, il ne remplace pas la preuve runtime.
- Une simple recherche texte ne suffit pas pour conclure qu'un composant structurel est sans consommateurs.

Si aucun graphe du SHA exact ne peut être exécuté ou consulté, ne pas prétendre avoir utilisé Graphify et ne pas lancer un refactor structurel risqué sans signaler explicitement cette limite.

## Doctor IA — boucle qui doit être réellement utilisée

Avant une tâche non triviale, appeler le protocole machine existant et lire
ses champs de décision, pas seulement les noms des outils :

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/atlas_doctor.py --base-ref HEAD --json --compact --startup
# Modifier exclusivement le périmètre planifié
py -3.13 -X utf8 -m tools.atlas_doctor agent check tools/atlas_doctor.py --run-tests --json
py -3.13 -X utf8 -m tools.atlas_doctor agent validate tools/atlas_doctor.py --json
```

Les fichiers ci-dessus sont des exemples à remplacer par les véritables
chemins du lot. Le cycle canonique est `agent plan` →
`agent check --run-tests` → `agent validate`. Choisir les outils spécialisés
via le catalogue canonique, pas par une liste parallèle de scripts :

```powershell
py -3.13 -m tools.tool_catalog --preferred-only --safe-only --ready-only --json
```

Lire `tools/skills/dofus-atlas-tools/SKILL.md` et les `TOOL_SPEC` des outils
réellement retenus. `automation_ready` autorise leur candidature, pas une
attestation d'exécution ; seules les preuves de l'owner comptent.
Le champ `ai_tool_workflow` indique le circuit obligatoire, les spécialistes
natifs pertinents, les résultats OSS prouvés et les lacunes.
`oss_selection` reste une recommandation : elle ne prouve aucune exécution.
Ne jamais confondre `ai_tool_workflow` et un certificat de Phase.
Lire `AI_ENTRYPOINT.md` pour les règles d'autorité et
`docs/doctor-oss-routing.md` pour qualifier Ruff/zizmor sur Windows.

## Carte rapide

- `main.py`, `launch.py`, `app/preload.py`, `app/background_work.py` : démarrage, orchestration et cycle de vie.
- `app/core/` : primitives et contrats métier centraux.
- `app/services/` : services applicatifs partagés ; préférer les services canoniques aux écritures directes depuis l'UI.
- `app/ui/`, `app/pages/` : shell et UI globale ; réutiliser thème et composants existants.
- `app/modules/encyclopedia/` : Quêtes, Succès, Guides, Bestiaire et logique Encyclopédie, séparée en modèles/providers/services/views/widgets.
- `local_dofus_data/` : accès local aux données Dofus utilisées par le runtime.
- `data/`, `config/` : données applicatives, métier et configuration ; distinguer source canonique, données utilisateur persistantes et runtime généré.
- `tools/`, `scripts/` : audits, gates, budgets, certification et maintenance du dépôt.
- `tests/` : contrats de non-régression ; ne jamais les affaiblir pour rendre un lot vert.
- `.github/workflows/`, `.githooks/` : exécution CI et contrôles locaux.

## Règles à ne pas perdre de vue

- Cause racine avant patch de symptôme.
- Une seule source de vérité par donnée ou responsabilité métier.
- Progression/persistence partagée : `lock -> reload current -> mutate -> atomic write -> publish/invalidate -> unlock`.
- UI : cohérence globale, pas de deuxième interface légère/placeholder reconstruite en parallèle de l'UI finale.
- Performance : éviter le travail lourd inutile sur le thread Qt et les chargements globaux quand seul le contenu visible est nécessaire.
- Données Dofus : ne rien inventer ; vérifier les données actuelles et les identifiants.
- Guide Ultime manuel : respecter le manifeste et les chapitres canoniques définis par les guardrails.
- Une PR verte n'est pas une certification de phase ; le SHA exact doit passer le workflow de certification prévu.

## Index automatique

`.ai/context_index.json` contient des empreintes Git compactes de **tout le niveau racine du dépôt**, fichiers et répertoires compris. Chaque sous-arbre est représenté par son SHA Git : créer, modifier, supprimer ou renommer un fichier n'importe où sous ce sous-arbre change donc automatiquement l'empreinte correspondante.

Seul `.ai/` est exclu de l'empreinte pour éviter que `context_index.json` se référence lui-même. L'index ne contient pas une liste de dizaines de milliers de fichiers.

Le hook `pre-commit` le régénère automatiquement à partir de l'arbre réellement staged. Ne pas l'éditer manuellement.

## Routage et impact

Utiliser :

```powershell
py -3.13 -m tools.ai_context route app/modules/encyclopedia/views/guides_view.py
```

ou plusieurs chemins à la fois. La commande indique :

- le domaine concerné ;
- les documents de contexte utiles ;
- les ancres canoniques existantes à relire ;
- les tests ciblés existants les plus pertinents.

Les recommandations sont une aide au ciblage. Elles ne remplacent pas la recherche réelle des imports, appels, consommateurs et contrats.

Pour repérer un nouveau chemin que le routeur ne sait pas encore classer :

```powershell
py -3.13 -m tools.ai_context drift
```

Un chemin non classé produit un warning à examiner. Il ne bloque pas automatiquement une évolution légitime. Un index manquant ou périmé reste en revanche une erreur de cohérence.

## Handoff entre agents

Pour passer un chantier à ChatGPT, Codex ou un autre agent sans énorme prompt, générer un état court depuis une base connue :

```powershell
py -3.13 -m tools.ai_context handoff `
  --base-ref audit/phase1-7d-cumulative `
  --objective "Objectif du lot" `
  --verified "État réellement vérifié" `
  --test "tests.test_exemple" `
  --blocker "Blocage éventuel" `
  --next "Prochaine action"
```

Le handoff contient uniquement la branche, le SHA, la base, l'objectif, les fichiers réellement modifiés depuis la base, l'état vérifié, les tests déclarés, les blocages, la prochaine action et les tests ciblés suggérés. Il ne copie pas les logs massifs.
