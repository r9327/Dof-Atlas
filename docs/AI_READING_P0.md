# P0 — Lecture IA compacte et fiable
Date : 02/12/2026 · Statut : SPEC_ONLY · Risque : HIGH (règles et validation, pas de permission nouvelle).

## Résultat visé et limites
Réduire le temps entre le premier ordre et le premier acte de développement pertinent, ainsi que les tokens et appels de lecture, sans réduire la qualité, les exigences, le niveau de preuve ou les contrôles existants. Priorité indépendante d'Opti V3, sans attendre la fin des autres PR. Une seule autorité par obligation, pas de deuxième routeur, moteur de validation, mémoire, registre ou workflow CI. Ne pas traiter le symptôme iOS comme cause démontrée; mesurer séparément latence réseau, fournisseur, outils et contexte. Aucune migration Doctor, refonte runtime, nouvelle dépendance obligatoire, dépense, permission ou modification de ruleset dans ce lot.

## Architecture minimale
1. Point d'entrée unique : AGENTS.md court, avec autorité, interdits essentiels, procédure avant mutation et renvoi vers le routeur canonique. Les entrées fournisseurs pointent dessus/vers AI_ENTRYPOINT.md selon les contraintes existantes; pas de copie de politique.
2. Routage déterministe par type de tâche, projet, lot, chemins, risque, dépendances et contrats transitifs. Règles permanentes toujours présentes; sections spécialisées complètes avant l'action concernée (structure, UI, données, sécurité, outils, CI…). Pas de sélection par simple similarité LLM ni de résumé destructeur. Inconnu, conflit, indice périmé ou extension de scope => élargir la lecture ou bloquer uniquement la mutation concernée. La découverte read-only reste possible.
3. Une obligation = un propriétaire canonique, ID stable ou ancre précise; inventaire de correspondance avant/après, y compris exceptions, priorités, commandes, tests et preuves. Historique conservé via Git; pas de suppression sans équivalence démontrée.
4. Handoff existant : projet, branche, HEAD/base, lot et critères, dernier résultat prouvé, prochaine action, chemins/contrats/digests, bloqueurs. Ne pas dupliquer les logs; liens vers preuves exactes. Réutiliser la lecture si contenu/version et scope inchangés; un SHA nouveau exige requalification des preuves, jamais de PASS transféré. Changements de règles, de dépendances, de projet, de scope ou de contexte d'autorisation invalident les lectures concernées.
5. Reçu compact de préflight : références exactes, règle/section/digest, scope, risque, statut et raisons de dépassement; vérification par propriétaire existant avant écriture lorsque possible. Un reçu de récupération prouve la récupération, pas la compréhension ni l'exécution d'une règle; tests et contrôles existants prouvent le comportement. Ne jamais laisser un texte IA auto-déclaré délivrer un PASS. Les agents GitHub-only ne peuvent pas être forcés par un Markdown à lire ou à agir : appliquer le circuit de preuve existant, sinon NOT_RUN/BLOCKED sur les mutations qui en dépendent; pas de contournement.

## Budget et métriques
Bootstrap cible 3 000 caractères Unicode (environ 1 000 fondamentaux + 500 routage + 1 000 lot/critères + 500 checkpoint). Alerte à 5 000, pas de plafond dur. Inclure toutes les instructions effectivement injectées initialement : entrées fournisseur, doublons, lot, checkpoint et contenu initial obligatoire; rapporter aussi JSON/enveloppes de tools et lectures spécialisées séparément, ainsi que le total avant première modification. Mesurer chars (espaces compris), octets UTF-8, tokens réels lorsque disponibles (sinon estimation identifiée, tokenizer et version), appels, p50/p95 si échantillon suffisant, temps jusqu'au plan utile et au premier patch valide, retries, temps tests/CI, qualité du résultat. Ne pas déplacer artificiellement du volume vers les outils ou masquer une lecture obligatoire. Dépassement justifié par obligation/risque, jamais de troncature automatique.
Objectifs de qualification : viser ≤3 000 en cas nominal, alerte motivée >5 000; réduction d'au moins 60 % des caractères initiaux par rapport à la baseline comparable si possible sans affaiblissement (sinon écart justifié, aucun gain déclaré); 100 % exigences obligatoires couvertes; 0 mutation hors scope, 0 faux PASS, 0 relance nécessaire pour corriger le parcours dans les scénarios qualifiés. Mesurer le temps et la qualité avant/après sans promesse de gain universel. Une absence de télémétrie GPT ne vaut pas zéro token ni réussite.

## Lots ordonnés, petits et autonomes
| Lot | Travail | Sortie / critères |
|---|---|---|
| A — AIR-001 | Inventaire et baseline sur HEAD exact, consommateurs, règles, commandes, docs et duplications; relever mesures sans changer le code | Matrice obligation→owner→scope→test; scénarios et mesures de départ versionnés; aucun déplacement sans preuve |
| B — AIR-002/003 | Compacter les entrées, découper les règles par responsabilité si nécessaire, réutiliser le routeur et tester tous les scopes | Correspondance exhaustive, mêmes règles applicables; routes positives et cas inconnus, glob, multi-scope et priorité |
| C — AIR-004/005 | Rendu bootstrap borné, métriques et vérification au premier ordre; chemin GitHub-only documenté | Budget mesuré, raisons d'alerte, refus des mutations non préparées dans les exécuteurs contrôlables; aucune lecture fictive |
| D — AIR-006 | Réutiliser handoff/index et invalider proprement; segmenter les lots actifs et retirer du bootstrap les journaux historiques | Reprise après interruption, dérive HEAD et changement de scope testés; pas de relecture répétée ni critère perdu |
| E — AIR-007/008 | Matrice A/B, audit des règles et PR, tests ciblés puis certification finale | Résultats bruts et comparables, conservation de tous les garde-fous, intégration aux PR dépendantes |

A puis B; C/D peuvent avancer sur fichiers indépendants après contrat de B; E après intégration. Micro-lots cohérents, un writer par worktree, pas de GO intermédiaire. Préflight base/HEAD et chevauchement avant chaque reprise; travail indépendant pendant blocage. Ne jamais déployer un changement de règle non vérifié, ne pas lancer de FULL à chaque micro-lot. Garder les PR Draft jusqu'au candidat complet.

## Matrice de recette minimale
- Bug ciblé simple; fonctionnalité multi-fichiers; refactor structurel (outil graphe réel requis); changement de contrat/sécurité/CI; reprise avec checkpoint; mission inconnue/multi-scope. Même objectif, modèle/niveau si possible, base et conditions contrôlées, ≥3 exécutions indépendantes par scénario et par variante si disponibles; ordre alterné, modèle/latence/données consignés. Pour environnement externe sans instrumentation, journaux observables et limites, pas d'invention.
- Vérifier la première action et le premier patch utile, exactitude fonctionnelle par tests préexistants et nouveaux tests, critères de sortie complets, erreurs/relances. Comparer A/B : médiane, étendue et nombre de cas; p95 uniquement si effectif pertinent. Aucune régression fonctionnelle, ni règle obligatoire perdue.
- Cas négatifs : règle absente, périmètre ambigu, branche divergente, digest obsolète, instruction contradictoire ou injection dans contenu outil, dépassement budget, tentative d'écriture avant préflight, cache cross-projet, fichier inaccessible, changement de scope. Aucun faux PASS, aucun élargissement de droits; blocage précis ou repli conservateur.
- Vérifier fournisseurs et chemins d'entrée réellement utilisés, shell et GitHub-only; tester uniquement sur tâches autorisées, sans données privées dans logs. Distinguer test automatisé, session GPT observée et preuve native. Une session GPT ne peut être déclarée garantie par un test de fixture.
- Les tests existants, obligations manuelles éventuelles et gates exact-SHA ne changent pas de statut. Réserver certification finale au HEAD complet, revue par commit puis intégrée, tests et preuves ciblés, aucun SKIPPED/NOT_RUN assimilé à PASS.

## Livraison
Contrat source AIR-001…008; chaque ID reçoit preuve de fichiers et tests selon le dépôt. Mise à jour du seul suivi canonique, liens depuis les PR concernées, réconciliation de leurs branches avant reprise dépendante. Les exigences d'Opti V3 restent intactes; cette PR livre le socle lecture, Opti V3 mesure les optimisations globales et ne redéveloppe pas ce socle. Aucune suppression d'outils Atlas ni migration Dof-Atlas-App ici. Retour arrière via revert du lot cohérent, avec anciens contrats et index synchronisés; aucune désactivation de protections.

## Adaptation Dof-Atlas — issue #446
Base auditée : b83eeb8144311d35d88c78122bd27c7e3b4b1462.
Constat initial (volume documentaire, pas prompt mesuré) : AGENTS.md 21 631, AI_ENTRYPOINT.md 6 831, ZERO_TRUST_RULES.md 2 430, AI_CONTEXT.md 7 466, DEVELOPMENT_GUARDRAILS.md 25 655, GRAPHIFY.md 6 627 = 70 640 caractères. Relever la baseline effective au lot A.
- Réutiliser tools/ai_context.py (recommended_context, handoff, index), .ai/context-map.yaml (rule_defaults et scopes), manifests .ai/scopes, tools.atlas_doctor agent plan/check/validate, ai_tool_workflow, outils/skills canoniques et politique de certification; distinguer sélection de route et preuve d'exécution.
- Point critique observé : rule_defaults et recommended_context incluent des contrats volumineux systématiquement; remplacer seulement après audit de couverture et tests. Ne pas rendre Graphify optionnel pour structure ni affaiblir Atlas Integrity, Delivery Guard, Phase Certification, préflight divergence, CI cadence ou gates métier.
- Protéger les entrées AGENTS/CLAUDE/Codex/Cursor/Copilot selon inventaire réel; régénérer .ai/context_index.json avec le générateur canonique sur arbre final (GitHub-only : équivalent exact depuis objets Git, puis vérification canonique au checkout). Tests à inspecter : tests/test_ai_context.py, tests/test_meta_integrity.py, tests/test_repository_git_hooks.py, tests/test_ci_delivery_guard.py et consommateurs Doctor. Audit borné des changements IA selon AGENTS.md.
- Pour GitHub-only suivre docs/doctor-on-demand-pr.md et docs/atlas-tools-on-demand.md au SHA exact; pas d'exécution déclarée à partir de lecture de code. Pas de FULL avant finalisation.
- ROAD_IA.md : P0 NEXT; anciens IA-1/IA-3 conservés, réordonner selon dépendances. #363, #431, #367 restent propriétaires de leur périmètre; intégrer ce socle en priorité, notamment C03/OPTV-037/039/040/043 de #367, sans renuméroter historiques ni annuler leurs obligations. Doctor Atlas reste actif jusqu'à migration ultérieure certifiée vers Holding.

État d'ouverture : plan documentaire uniquement; tests, Doctor, Graphify et certification NOT_RUN.

## Lot A — baseline locale

Mesure sur `ac8861a8883de793f404cbcc128efb660010e554`, un commit devant
`b83eeb8144311d35d88c78122bd27c7e3b4b1462` et sans retard sur cette base.
Les tailles proviennent des blobs UTF-8 de ce HEAD. Les caractères incluent les
espaces et fins de ligne stockés dans Git. Une recommandation de document
représente une lecture potentielle. L'injection par le fournisseur, les
enveloppes d'outils, les tokens réels et le délai jusqu'au premier patch utile
restent à mesurer sur des sessions comparables.

| Entrée | Caractères | Octets UTF-8 |
|---|---:|---:|
| AGENTS.md | 21 631 | 21 638 |
| AI_ENTRYPOINT.md | 6 831 | 6 834 |
| AI_CONTEXT.md | 7 466 | 7 618 |
| ZERO_TRUST_RULES.md | 2 430 | 2 434 |
| DEVELOPMENT_GUARDRAILS.md | 25 655 | 26 369 |
| GRAPHIFY.md | 6 627 | 6 641 |
| CLAUDE.md | 936 | 940 |
| .github/copilot-instructions.md | 1 287 | 1 291 |
| .cursor/rules/atlas-doctor.mdc | 1 030 | 1 034 |
| Règles imbriquées app / data / tests / tools | 5 470 | 5 470 |

`tools.ai_context.recommended_context` recommande au minimum AGENTS.md,
AI_CONTEXT.md et DEVELOPMENT_GUARDRAILS.md, soit 54 752 caractères et
55 625 octets. L'échantillon initial sert à comparer les mêmes chemins avant
et après évolution du routeur.

| Scénario | Chemins | Caractères recommandés | Octets |
|---|---|---:|---:|
| Correctif ciblé | `app/services/character_order_service.py` | 54 752 | 55 625 |
| Chantier multi-scope | un fichier Guide sous `app/modules/encyclopedia/views/` et `tests/test_ai_context.py` | 88 552 | 90 261 |
| Outillage / reprise | `tools/ai_context.py` | 82 189 | 83 718 |
| Certification | un workflow sous `.github/workflows/` | 82 189 | 83 718 |
| Feuille de route | `ROAD_IA.md` | 82 189 | 83 718 |
| Chemin inconnu | `unmapped/example.txt` | 54 752 | 55 625 |

| Obligation | Propriétaire et déclencheur | Consommateur ou preuve à préserver |
|---|---|---|
| Autorité, préflight, cadence Draft, revue | AGENTS.md et AI_ENTRYPOINT.md pour le travail non trivial et la reprise de PR | Entrées Claude, Copilot et Cursor. Le protocole Doctor distingue le plan de l'exécution. |
| Règles permanentes et spécialisées | ZERO_TRUST_RULES.md, DEVELOPMENT_GUARDRAILS.md, AGENTS imbriqués selon le périmètre | `.ai/context-map.yaml` et manifests de scope. `tests.test_ai_context` couvre les chemins de règles référencés. |
| Structure et preuve exacte | GRAPHIFY.md et AI_ENTRYPOINT.md pour un changement structurel | `agent plan --structural`. `tests.test_atlas_doctor_agent_protocol` et `tests.test_atlas_doctor_graphify`. |
| Livraison et certification | AGENTS.md, PHASE_CERTIFICATION.md et docs/delivery/DELIVERY_GUARD.md à la fermeture du candidat | `tests.test_ci_delivery_guard`, `tests.test_ci_domain_certification` et preuve CI exacte. |
| Reprise et métadonnées | `tools.ai_context` pour le handoff et l'index Git | `tests.test_ai_context` et `tests.test_repository_git_hooks`. |

Les trois entrées fournisseurs répètent la lecture de `ai_tool_workflow` et
les étapes Doctor. Copilot répète en plus la cadence Draft. Ces répétitions
figurent dans l'inventaire avant tout déplacement. Les preuves de session
GitHub-only et les mesures A/B restent ouvertes.

## Reçu local de préflight

Le JSON de `atlas_doctor agent plan` expose `rule_receipt` sur le périmètre
retenu par Doctor. Les chemins sont dédupliqués. Chaque fichier disponible
fournit son empreinte SHA-256, sa taille en octets UTF-8 et son nombre de
caractères. Les règles indisponibles bloquent un plan qui serait prêt à
autoriser l'édition.

`local_entrypoint_budget` mesure uniquement `AGENTS.md`. Il conserve la
cible de 3 000 caractères et signale un dépassement de 5 000. Doctor
conserve la liste exhaustive des fichiers de règles dans les deux cas.
Le total des contrats sélectionnés est mesuré séparément.

`LOCATED` atteste seulement que Doctor a localisé et mesuré les fichiers
locaux. Le reçu s'interprète avec `exact_sha`, l'état du worktree et le contrat
d'édition du même rapport. La réception par le fournisseur et la lecture ou
l'application des règles par l'agent restent à vérifier.

Pour reprendre un lot local, enregistrer le handoff JSON de
`tools.ai_context handoff --base-ref origin/main --objective "<lot>" --json`.
À la reprise, utiliser la même commande avec `--against <handoff.json>`.
Une divergence de SHA, base, branche, objectif, changements de fichiers,
index ou propreté du worktree exige de replanifier. Un Git identique autorise
la comparaison des références du lot. Les résultats déclarés dans le fichier
précédent gardent leur provenance et leur portée.

## Comparaison locale A/B

Base commune `b83eeb8144311d35d88c78122bd27c7e3b4b1462`.
Variante A `ac8861a8883de793f404cbcc128efb660010e554`.
Variante B `a7d8eeb0332fec8b4d95eb770d93c630a4f54243`.
Mesures Windows sous Python 3.13 à partir de deux worktrees propres, avec
trois exécutions par variante dans l'ordre AB, BA, AB. La durée inclut le
démarrage du processus et la production du JSON. Le checkout A contient
tous les assets et le checkout B utilise le mode sparse. Le graphe d'A se
construisait pendant les premières mesures. Ces durées sont descriptives.

| Scénario | A | B | Durées A en ms | Durées B en ms | Octets JSON du premier échantillon A → B |
|---|---|---|---|---|---:|
| Correctif | REVIEW | READY | 30 799 / 2 313 / 2 363 | 26 450 / 3 397 / 3 421 | 17 371 → 37 503 |
| Multi-scope | REVIEW | READY | 2 384 / 2 290 / 2 363 | 4 322 / 4 303 / 4 229 | 36 346 → 48 256 |
| Structure | REVIEW | READY | 3 411 / 3 398 / 3 391 | 3 300 / 3 296 / 3 459 | 17 417 → 30 806 |
| Politique | REVIEW | READY | 2 826 / 3 198 / 3 179 | 3 287 / 3 152 / 3 130 | 18 166 → 34 967 |
| Chemin inconnu | REVIEW | REVIEW | 3 150 / 3 158 / 3 170 | 3 171 / 3 200 / 3 179 | 21 454 → 39 862 |
| Reprise | Handoff seul | Même contexte Git propre | 457 / 456 / 451 | 793 / 783 / 797 | 476 → 1 233 |

Utiliser `py -3.13 -X utf8 -m tools.atlas_doctor agent plan <chemins>
--base-ref origin/main --json` sur les deux worktrees. Les chemins, dans
l'ordre des cinq premières lignes, sont
`app/services/character_order_service.py`,
`app/services/maps/map_manifest.py` avec `app/ui/components.py`,
`tools/ai_context.py` avec `--structural`,
`tools/ci_domain_certification.py`, puis
`app/services/maps/map_manifest.py` avec `unmapped/example.txt`.
Pour la reprise, générer le handoff dans A et comparer le handoff enregistré
dans B avec `--against`, en gardant `--objective AIR-006` et la même base.

Les chemins initiaux `ROAD_IA.md` et `docs/AI_READING_P0.md` étaient sans
propriétaire local dans A, d'où les REVIEW sur la base de la PR. B affecte
ces fichiers au périmètre qualité et garde REVIEW pour le chemin inconnu.
Les six plans structurels ont utilisé un Graphify exact au SHA testé.
Les règles sélectionnées par les plans d'A figurent toujours dans B.

Le blob Git `AGENTS.md` passe de 21 631 à 1 562 caractères. Son ancienne
version est conservée à l'identique dans `docs/AI_AGENT_RULES.md` et reste
obligatoire avant mutation. Les trois entrées fournisseurs passent de
3 253 à 1 098 caractères au total. Le JSON des plans grandit sur cet
échantillon. La mesure bout en bout du premier ordre, le cumul réel avant
premier patch et les tokens des sessions fournisseur restent `NOT_RUN`.

## Reprise corrective — transport du premier plan (03/12/2026)

Le plan complet demeure le contrat machine compatible. La vue de lecture
locale `agent plan <paths> --base-ref HEAD --json --compact` ne relance aucun
moteur et ne change ni l'état, ni les permissions, ni les règles/tests, ni
`ai_tool_workflow`. Sur READY seulement, elle omet l'inventaire de définitions
AST sans diagnostic et déduplique deux champs OSS si leur égalité exacte
est établie; la liste des omissions indique comment retrouver le détail.
REVIEW/BLOCKED/FAIL et schémas inconnus conservent leur contenu. Le JSON
complet reste accessible avec la même commande sans `--compact`, en
revérifiant le SHA et le worktree si une nouvelle exécution est nécessaire.
Les caractères/octets du payload avant métadonnées sont mesurés séparément;
aucune télémétrie de lecture fournisseur n'est inventée. L'essai unitaire
isolé (fixture de 80 ancres, pas un vrai plan) donne 14 201 → 1 655
caractères de transport, métadonnées comprises. Ce n'est pas une réduction
prouvée du cumul avant patch. Les tests intégrés et la recette fournisseur
restent à exécuter. Ne pas clôturer AIR-004/005/007/008 sur ce seul lot.

## Reprise corrective — mécanisme de plages exactes

Le routeur canonique propage ses scopes transitifs au reçu Doctor sans
étendre les permissions d'édition. AI_ENTRYPOINT devient une règle
explicitement sélectionnée. Les 43 titres de niveau 2 des trois sources
volumineuses sont mappés dans le propriétaire du reçu à des déclencheurs
(avant édition, avant commit, avant Ready ou extension du comportement).
Les plages intégrales couvrent chaque ligne et sont regroupées par phase.
Chaque version de document est épinglée à son blob Git audité, avec
normalisation LF pour Windows et SHA-256 des octets dans le reçu existant.
Une version différente, une règle indisponible, un périmètre inconnu,
une analyse source incomplète ou un plan structurel/HIGH/HARD revient à
FULL. Aucun changement de verdict ni d'autorisation d'écriture. Les règles
produit restent intégrales pour un outil hors liste étroite de contexte.

Ce commit prépare le mécanisme sans relâcher les règles de lecture des
points d'entrée actuels. Le lot suivant raccorde les entrées et réépingle
les deux documents dont les renvois changent. Les quatre tests isolés de
partition/repli/transitivité/CRLF passent; les tests intégrés et la recette
réelle restent NOT_RUN. Le reçu mesure le texte distinct requis, pas les
lectures réellement injectées chez le fournisseur.

## Reprise corrective — activation du bootstrap compact

Les entrées fournisseur commencent sur AGENTS; AI_CONTEXT est une navigation,
AI_ENTRYPOINT est explicitement sélectionné par Doctor et reste le protocole
détaillé. Les renvois dans les deux textes normatifs ont été réconciliés puis
réépinglés; les titres et les clauses normatives existantes sont conservés.
La partition par phase ne reporte jamais une obligation au-delà de son action.
Un périmètre mixte contenant un outil non qualifié contexte conserve aussi
les clauses produit; une extension de comportement impose un replan.

AGENTS + un adaptateur éventuel sont des mesures de fichiers, pas une
télémétrie du prompt entier: lot, checkpoint, instructions fournisseur et
enveloppes doivent être comptés séparément. GitHub-only sans reçu exact de
sections: fallback complet, pas de fausse optimisation. La production de
ce reçu sur la voie distante existante, les mesures cumulées au premier patch
et la recette GPT High restent ouvertes. Tests intégrés NOT_RUN.

## Reprise corrective — reçu GitHub-only

Le mode doctor-plan du workflow Doctor/Graphify existant accepte un SHA HEAD
obligatoire et 1–16 chemins explicites; le résolveur de confiance refuse les
options arbitraires, traversées, doublons, forks et acteurs non autorisés.
Le runner sans jeton exécute le plan canonique une fois et publie le rapport
complet et sa projection compacte, avec vérification HEAD, base, chemins,
worktree, verdict et freshness. Aucun test, FULL ou certification n'est lancé
par ce mode. Les contrats et tests ciblés sont ajoutés; le workflow de la
branche par défaut n'expose ce mode qu'après intégration. La recette distante
et la mesure réelle fournisseur restent NOT_RUN, repli complet jusque-là.

## Reprise corrective — mesure observable jusqu'au premier patch

Le propriétaire existant `tools.ai_context` accepte désormais une trace locale
explicitement capturée : `py -3.13 -m tools.ai_context reading-budget --trace <fichier.json>`.
Ce n'est pas une nouvelle autorité, un intercepteur de prompt ni une télémétrie
fournisseur. Conserver la trace brute localement (ne pas commiter de données
privées); le rapport ne réémet aucun payload. Schéma de trace :

```json
{"schema_version":1,"candidate_sha":"<40 caractères hex>","scenario":"bug","variant":"B","environment":"GPT High/GitHub","events":[{"kind":"bootstrap","text":"<texte effectivement reçu>","elapsed_ms":0},{"kind":"document","text":"<plage réellement lue>","elapsed_ms":12},{"kind":"tool_call","text":"<arguments transmis>","elapsed_ms":15},{"kind":"tool_result","text":"<réponse réellement reçue>","elapsed_ms":20},{"kind":"first_patch","elapsed_ms":45}]}
```

Les catégories user et assistant permettent aussi de compter le texte observable
hors documents/outils. Une capture partielle est explicitement partielle;
chaque répétition compte, la mesure s'arrête au premier patch, et une capture
sans patch n'invente pas de délai. Caractères Unicode, octets UTF-8 et appels
observés sont séparés. Les tokens et injections cachées restent NOT_MEASURED.
Pour une comparaison A/B, capturer les mêmes scénarios et environnements, sans
précharger les documents artificiellement; vérifier les protections et preuves
sur chaque candidat. Ce format ne prétend pas prouver l'application des règles.

## Revue corrective et mesure statique du candidat

Au SHA 790e24f845ab00f4febb2088241011b359f5ec7c, inventaire exact des cinq
contrats communs (AGENTS, AI_AGENT_RULES, DEVELOPMENT, AI_ENTRYPOINT,
ZERO_TRUST) : 59 888 caractères. Projection statique par déclencheurs, hors
AGENTS imbriqués, contexte de tâche et sorties d'outils : 43 462 caractères
pour les chemins contexte seuls (qualité), 50 406 pour caractère +
persistance, 59 888 en repli intégral. Les trois empreintes de texte audité
correspondent aux blobs. Ce calcul ne constitue pas un plan Doctor exécuté
ni une mesure d'injection fournisseur. Le bootstrap seul était 2 455
caractères; l'obligation explicite de ne jamais annoncer une phase terminée
sans certification exacte est rétablie après l'échec réel de
`test_agents_requires_certification_before_declaring_phase_finished` dans
[Scoped PR Feedback](https://github.com/r9327/Dof-Atlas/actions/runs/47082164256).
Aucun test ni contrôle n'est allégé. Le bootstrap après cette correction
compte 2531 caractères (hors contexte et adaptateur fournisseur).

## Revue corrective — propriété et tests

Les entrées AI_ENTRYPOINT, AI_CONTEXT et le skill Doctor appartiennent au
scope qualité existant, comme le résolveur distant, ses tests et sa documentation.
Le routeur de navigation classe ces contrats comme qualité; la carte canonique
inclut les tests du résolveur. Le checkout sparse de l'AI Context CI existante
inclut docs afin que les contrats déplacés soient réellement disponibles.
Aucun workflow supplémentaire ni test obligatoire supprimé. Au SHA 790e24f,
Atlas Tools — Targeted Contracts a passé les 17 tests du résolveur on-demand
(positifs, négatifs et contrat du workflow), ainsi que les autres tests du job;
ce résultat ne constitue pas un run end-to-end du nouveau mode.

## Revue corrective — phase de lecture des contrats de certification

PHASE_CERTIFICATION.md (20126 caractères) est un contrat
conditionnel sélectionné par le plan canonique, jamais ajouté à un scope qui
n'en a pas besoin. Ses 13 sections complètes sont épinglées au blob audité.
Principe, orchestration, autorité machine, CI, travail et gate restent avant
édition; les sections spécialisées sont lues avant l'action pertinente.
Un périmètre qualité/CI large (hors contexte seul) conserve le contrat entier
avant édition, comme les plans HIGH/HARD/structurels ou non qualifiés.
Le test couvre l'absence légitime de ce document, sa partition et le repli
large. Aucun changement de règle de certification, aucun test ou preuve
supprimé. Les mesures de la projection restent distinctes de la recette réelle.

## Lot suivant — supprimer les répétitions à la source

Les textes canoniques AI_AGENT_RULES et AI_ENTRYPOINT sont condensés sans changer
leurs titres de niveau 2, déclencheurs, droits, sorties ni obligations. Les
renvois vers les propriétaires existants remplacent les doublons : micro-lot et
architecture (DEVELOPMENT_GUARDRAILS §1/6), nettoyage Git (§11), audit par
commit et audit de règles (AI_AGENT_RULES), exécution Doctor (AI_ENTRYPOINT).
Les clauses uniques de numérotation, cadence Draft, autonomie, préflight,
outils, preuves, sécurité, UI, comportement, validation et certification sont
maintenues explicitement. Les deux blobs audités sont réépinglés dans le reçu.
Mesure des fichiers complets : AI_AGENT_RULES 22110 → 13328 caractères;
AI_ENTRYPOINT 7238 → 4505 caractères. Ces gains
sont permanents, y compris en repli intégral; pas une mesure de tokens ou de
session réelle. Revue intégrée et tests exact-SHA restent requis.

## Lot suivant — garde-fous techniques condensés

DEVELOPMENT_GUARDRAILS : 25655 → 16118 caractères. Les 19 titres et
leurs sous-sections restent disponibles, références/identifiants, exceptions,
protocoles de mutation, contrôles runtime/UI/données, minima de tests, statuts,
checklists, ordre de priorité, baseline et conditions de nettoyage préservés.
La formulation retire les répétitions à l'intérieur du contrat, sans déplacer
la vérité vers un résumé concurrent. Aucun changement de code applicatif, ni
de test, de budget ou de politique machine. Le pin du reçu est recalculé;
ce gain porte sur le fichier complet, y compris FULL. La revue et les tests
intégrés restent nécessaires.

## Lot suivant — lecture par sous-section et phase d'action

Les plages exactes acceptent des sous-titres de niveau 3 audités par chemin
hiérarchique; sans surcharge, une sous-section hérite du parent. Chaque ligne
reste dans une seule plage; pin, ordre, titre inconnu ou inventaire invalide
entraînent FULL. Les introductions, tests généraux et garde-fous d'architecture
restent requis avant édition. Les détails spécialisés du produit ne sont pas
imposés aux tâches de contexte pur; les tests Guide/runtime et références de
zone suivent les scopes transitifs. Les procédures détaillées de certification
sont requises avant Ready pour les tâches étroites. Le document complet reste
obligatoire avant toute modification de CI, sélection de validations ou
certification, y compris dans un chemin de contexte; tout comportement couvert
par une règle différée exige sa lecture AVANT modification. Le repli large,
risque élevé, structurel ou inconnu reste conservateur. Tests de partition,
héritage, pin, couverture et repli ajoutés sans changer les gates existants.

## Lot suivant — transport sans doublon et scénarios réels

La vue compacte conserve ai_tool_workflow intact. Les champs OSS communs sont
retirés de la seconde représentation seulement si toutes les lignes, IDs,
shortlists et valeurs JSON concordent exactement; le reçu décrit la jointure.
Toute contradiction conserve les données originales. Les listes natives et de
tests dupliquées ne sont retirées qu'en cas d'égalité exacte; le rapport
historique complet reste inchangé. Le test vérifie reconstruction, types,
non-mutation et refus des projections ambiguës.

La suite ciblée existante Atlas Tools exécute désormais les contrats du
protocole qu'utilise doctor-plan, avec cinq vrais plans canoniques sur le
checkout courant (personnage, multi-scope, contexte, structure, inconnu).
Aucune baisse de risque forcée ni reconstruction Graphify. Les lignes
READING_SCENARIO distinguent verdict, risque, route, textes sélectionnés,
transport complet et compact. Ce sont des mesures machine de textes et JSON,
non une recette fournisseur ou une preuve de consommation réelle de tokens.

La première exécution réelle sur 4b4bfc2 a produit les cinq mesures de
scénario, mais la fixture de jointure OSS manquait le nom du second candidat
(KeyError). La fixture est complétée; le calcul de la taille du transport
compte exactement un LF terminal. Ne pas transférer le verdict de CI du
candidat précédent au nouveau SHA.

## Lecture différentielle

Le reçu expose le nombre de lignes de chaque document, et reading_delta calcule les plages encore nécessaires à partir des déclarations explicites du contexte actif. SHA256 identique, plages entières valides et contexte toujours disponible sont obligatoires. Aucun PASS ni preuve de réception transféré. Repli conservateur en cas de doute. Test de couverture partielle, hash, contexte et doublons ajouté; raccord CLI au lot suivant.

## Préflight groupé

Doctor agent plan --json --compact --startup compose le contrôle d'index/dérive
ai_context, le work card indépendant de task_profiles et le plan canonique.
Le contexte Git est contrôlé avant/après; index périmé, contexte mouvant ou
profil invalide transforme READY en REVIEW (verdict Doctor sous-jacent
conservé). --quality explicite est honoré, sans effet sur la validation.
Le préflight divergence PR reste séparé. --received-rules <JSON> est optionnel,
même contexte actif uniquement : {"schema_version":1,"same_active_context":true,
"documents":[{"path":"AGENTS.md","sha256":"<empreinte du reçu>","ranges":[[1,10]]}]}.
Ne déclarer aucune plage que le modèle ne peut plus consulter intégralement.
Aucun PASS/autorisation transféré. Tests de préflight réel et erreurs ajoutés.

## Routage métier par responsabilité effective

Les règles de progression/identité du Guide restent requises lorsque la
persistence est une dépendance transitive; les détails de contenu et références
Guide deviennent ciblés sur ses consommateurs directs/connus, ou une mutation
directe de persistence. La capture réseau et le launcher ont leurs déclencheurs
propres; Qt runtime transitif ne signifie pas changement de launcher.
PERFORMANCE_GUARDRAILS est épinglé, partitionné sans suppression : Quêtes,
démarrage, QtWebEngine, images, refresh et mesure; les scopes larges gardent
leurs règles. Numérotation/rangs avant toute création/modification des
métadonnées PR; tout comportement couvert par une section différée impose sa
lecture avant l'édition. Les scopes transitifs, tests, ownership, risque et
verdicts restent identiques. Les tests comparent Personnage, capture,
persistence directe, startup et outillage large.

## Transport de démarrage à colonnes partagées

Le lecteur groupé READY peut encoder les seules listes de recommandations
OSS homogènes sous {columns, rows}, sans retirer de valeurs. Reconstituer les
dictionnaires (zip des colonnes et valeurs) avant les jointures de doublons.
Les décisions, règles, tests et témoins d'exécution restent inchangés. Schéma
hétérogène, absence de gain, REVIEW/BLOCKED/FAIL ou --compact classique :
conserver les listes originales. Le rapport complet reste la référence.
Tests de reconstruction exacte, non-mutation et coût du vrai plan groupé.

## Paquet de lecture exact

Un plan groupé READY peut assembler les plages BEFORE_EDIT encore manquantes
avec le texte intégral, le chemin, SHA256 et limites de ligne, sans multiplier
les retours de fichiers. Le paquet vérifie SHA/worktree, toutes les empreintes
et les changements pendant l'assemblage; il refuse chemins hors dépôt, preuve
périmée et verdict non READY. Aucun texte n'est résumé; CRLF et Unicode sont
préservés. Un paquet ne prouve ni lecture ni application des règles et ne
contient pas de PASS repris. Les plages différées restent dues. Tests ciblés
ajoutés; raccord CLI et artefact distant au lot suivant.

## Dernière condensation des procédures de travail

Le bootstrap passe de 2903 à 2481 caractères; tools/AGENTS de 3278 à 2087. Les obligations et références sont maintenues. Les sous-sections de protocole Check, Validate, spécialistes et qualification sont lues avant leur action ou modification du comportement couvert; le plan et ses protections restent avant édition. La procédure de certification finale est différée, la cadence Draft reste immédiate. Blobs réépinglés et test de phase ajouté. Aucune modification du choix des tests, de la certification ou des permissions.

## Comparaison des captures observables A/B

Le même outil ai_context reading-budget accepte plusieurs --trace (pas de nouveau
moteur). Les captures de comparaison ajoutent un capture_id unique et un
 task_key non privé identifiant le même objectif/les mêmes entrées. Regroupement
par scénario, environnement et tâche; variantes A/B épinglées chacune à un SHA.
Trois captures complètes minimum par variante, aucune capture partielle dans
le groupe : médiane, min/max, observations numériques brutes et différence
B-A, sans réémettre les payloads. Captures non appariées, partielles ou répétées
ne produisent pas de gain déclaré. Les identifiants sont déclaratifs; le
résultat ne prouve ni indépendance, ni couverture, ni validité du patch,
ni qualité équivalente, ni tokens fournisseur. Les traces restent locales.
La recette réelle reste à exécuter. Les deux modules de contrat ai_context
et agent_planner_metadata sont exécutés dans le job Atlas Tools existant
qui valide le préflight groupé; aucun nouveau workflow, aucun test supprimé.

## Mesure groupée sans double exécution

La matrice exécute un vrai plan groupé avec --include-rules par scénario, puis
projette les vues de ce même rapport. Les trois plans READY mesurent le
transport complet/compact, le paquet JSON/texte et la reprise simulée des
plages toutes disponibles. Le texte distant conserve chemin, SHA256, bornes
et texte source exact, sans les échappements JSON. Ne pas lire les deux
formats; aucune autorité parallèle. Les scénarios REVIEW ne livrent pas de
paquet d'édition. La mesure transport n'est pas la consommation GPT.

## Correction du runner de contrats

Sur c05cb71, les 32 tests du protocole et 20 tests ai_context passent; le
module planner_metadata ajouté au runner stdlib échoue à l'import car le
paquet tests initialise PySide6. Les fixtures existantes sont désormais
importées en mode découverte sans charger ce paquet, et en mode package via
import relatif. Aucun test supprimé ni dépendance Qt ajoutée. Le scénario
structurel READY (si Graphify exact disponible) peut produire un paquet FULL;
seul un verdict non READY interdit le paquet. Le test respecte ce contrat.

## Coût à froid — factorisation et présentation

Le transport groupé READY factorise les colonnes OSS identiques dans shared;
chaque ligne se reconstruit par fusion de shared et zip(columns, row), sans
inférence ni changement du type. La forme historique et le complet restent
inchangés; schéma mixte ou absence de gain = repli. La présentation (style,
layout, références UI) est différée pour les lots service/core/cartographie/
données sans ownership UI direct; les invariants de comportement, thread,
identité, persistence et les tests UI restent requis. Toute modification du
comportement couvert par ces règles différées impose leur lecture préalable;
les plans mixtes, larges ou inconnus restent conservateurs. Les tests vérifient
la reconstruction et l'expansion de portée. Aucun test ou gate supprimé.

## Paquet lié au plan et dernières lectures procédurales

Le paquet exact inclut base_ref, planned_paths et SHA256 du reçu canonique
(sérialisation JSON clés triées, UTF-8, sans espaces). Il valide les tailles et
le total de texte requis, en plus des SHA et des lignes. Toute incohérence
refuse le paquet; les caractères/octets retenus sont désormais mesurés
exactement, jamais déduits d'un nombre de lignes. La projection texte expose
la portée et le digest. La procédure Context7 est due avant usage externe;
les règles générales de confidentialité restent immédiates. La liste machine
complète de certification est due avant clôture et intégralement avant tout
changement de CI/validation/certification. Le snapshot historique Phase 8
reste immédiat pour les scopes startup concernés et les travaux larges.
Aucun texte supprimé, aucun risque ni test reclassé. Les tests comparent les
plages, métriques, scope et les refus sur données incohérentes.

## Dernière condensation des contrats communs et recette suivie

Les mêmes titres et sous-sections de docs/AI_AGENT_RULES restent présents;
les clauses communes renvoient à leur propriétaire déjà obligatoire. Preambule,
livraison, cadence, audit des règles, méthode, autonomie, outils, architecture,
validation et fiabilité reformulés sans retirer les conditions de preuve,
limites d'autorisation, exceptions ni obligations. 13421 → 11819 caractères.
Les commandes Check/Validate sont dans leurs sections avant action; le plan
reste immédiat. Les deux blobs sont réépinglés et la partition exhaustive reste
testée. Les modifications ne changent ni tests sélectionnés ni permissions.

Décision du propriétaire 03/12 : recette réelle après intégration, suivie par
#450. Les exigences AIR-004/005/007 restent intégrales, report résiduel explicite
sur #446; mesures machine, garde-fous, tests automatisés, audits et CI restent
obligatoires avant fusion. Pas de PASS fournisseur ni de certification P0.

## Suppression des préflights documentaires en double

AI_CONTEXT, ROAD_IA et les trois skills de navigation/validation/outillage
pointaient encore vers un status, un work card structurel inconditionnel ou
un catalogue intégral avant le plan. Le plan groupé est désormais leur premier
préflight de développement, navigation/catalogue ciblés si besoin seulement.
La divergence PR distante, lecture des règles et source, Graphify exact-SHA,
profil qualité indépendant, sélection sûre et preuves restent obligatoires.
Le test de contrat des skills empêche le retour des commandes redondantes.

Le contrôle existant du skill exige aussi la commande d'inventaire intégral.
Elle reste documentée pour une demande explicite, sans devenir un préflight
systématique. Aucun test modifié pour accepter cette correction.

### Rattachement de certification indépendant (03/12/2026)

Le premier plan officiel Ready (run 47103423339, SHA `778fde4d42fcee0bf6a9a8f5223ec68cfd14af33`) a détecté quatre chemins inconnus du registre indépendant : `DEVELOPMENT_GUARDRAILS.md`, `tools/agent.py`, `tools/agent_planner.py` et `tests/test_agent_planner_metadata.py`. Leur propriété CI est désormais explicite, après revue des contrats documentaires et des imports/outils de développement. Le correctif conserve les obligations du registre de base, l'exécution obligatoire des tests modifiés, le blocage des chemins inconnus et suppressions, et la sélection FULL pour les changements de racine de confiance. Aucun résultat de certification ne découle de ce rattachement. Le nouveau candidat exige ses propres preuves exact-SHA.
