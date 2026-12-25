# V4-36 — Certification globale V3

Contrat source : #502. Base d'observation : `988cec6abeec934039dec26b5c9da327d590e14c`. Dépendances : V4-08 #510, V4-23 #526, V4-29 #532, V4-30 #533, V4-31 #534, V4-32 #535, V4-33 #536, V4-34 #537, V4-35 #538. État : préparée, **non certifiée**. À relire et à fusionner par le propriétaire.

## Points d'entrée candidats
- `PHASE_CERTIFICATION.md`
- `PERFORMANCE_GUARDRAILS.md`
- `docs/doctor_performance_lab.md`
- `tools/doctor_certification.py`
- `tools/atlas_doctor_lib/evidence_hub.py`

## Stratégie de réalisation
Réconcilier la totalité des 43 IDs OPTV de #366 avec leurs propriétaires, preuves et types originaux; conserver 31 règles web, 36 OPT, 50 RAM et 20 constats dans le plan canonique, sans registre concurrent. Vérifier les 25 critères à 4/4 séparément par axe, tous budgets P95/RAM/CPU, les régressions et preuves natives sur le SHA final. Invalider les preuves touchées; réutiliser seulement les preuves non affectées conformément au contrat. Effectuer l'audit par commit puis global et les validations officielles exact-SHA. Ne fermer #367 qu'après transfert exhaustif vérifié, décision de livraison explicite et preuve de non-perte des travaux. Si aucune modification de code n'est requise, limiter le diff de certification aux preuves/documentation utiles; aucun faux gain ni nouveau gate.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan PHASE_CERTIFICATION.md PERFORMANCE_GUARDRAILS.md docs/doctor_performance_lab.md --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_doctor_certification tests.test_doctor_certification_evidence tests.test_atlas_doctor_gate_reliability tests.test_doctor_optimization_report
```
OPTV-032/043 et synthèse des 43 exigences : cinq axes à 20/20 chacun seulement sur preuves, vrai Windows/DOFUS, états manuels explicites, certification requise et aucun PASS implicite.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #502 demeure l'autorité ; pas de registre d'état parallèle.

## Verdict
**Atlas V4 n'est pas certifié par ce document.** Le code des lots L25 à L39 est livré dans `main`, avec ses tests : 7 610 passés dans un seul processus sous Linux sur le contenu de L39 (4 sautés). Il manque les preuves Windows et DOFUS, qui demandent une vraie machine : voir la [recette Windows](recette-windows-v4.md). Aucune note sur 20 n'est donnée.

Reste ouvert avant de pouvoir certifier :
1. la recette Windows, NOT_RUN ;
2. V4-08 (#473) : son premier lot (#510) est livré, mais ses critères d'origine ne sont pas clos ;
3. les budgets, à mesurer avec le vrai exécutable ;
4. la mesure mémoire de la page Équipements, instable en CI (#675) : son seuil n'a pas été relevé ;
5. 12 fichiers de tests écrits pour pytest, jamais lancés par la CI (#674).

## Les 43 exigences OPTV
Contrat source : #366, inchangé. Le détail et les preuves sont dans le plan de chaque lot, `docs/plans/atlas-v4-NN-*.md`, ou dans son issue. « Documenté » veut dire que l'audit est écrit, pas que Windows est certifié.

| ID | Sujet | Lot | État |
|---|---|---|---|
| OPTV-001 | Écrans de chargement en squelette | V4-33 (#499) | sans objet |
| OPTV-002 | Images WebP/AVIF adaptées | V4-29 (#495) | en place pour les images de quêtes ; icônes PNG : #668 |
| OPTV-003 | Dédoublonnage des appels API | V4-11 (#476) | documenté |
| OPTV-004 | Debounce recherche/autocomplétion | V4-15 (#480) | sans objet au Bestiaire |
| OPTV-005 | Pagination des données | V4-15 (#480) | sans objet au Bestiaire |
| OPTV-006 | CDN des fichiers statiques | V4-35 (#501) | en place |
| OPTV-007 | Jobs non bloquants | V4-04 (#469) | documenté |
| OPTV-008 | Élimination N+1 | V4-19 (#485) | mesuré |
| OPTV-009 | Compression HTTP | V4-35 (#501) | équivalent en place |
| OPTV-010 | Cache Redis | V4-19 (#485) | sans objet |
| OPTV-011 | Dépendances superflues | V4-31 (#497) | audité ; retrait possible : #670 |
| OPTV-012 | Timeouts des API externes | V4-10 (#475) | en place |
| OPTV-013 | Streaming IA | V4-02 (#467) | documenté |
| OPTV-014 | Interface optimiste | V4-20 (#486) | sans objet sous sa forme web |
| OPTV-015 | Images différées selon visibilité | V4-13 (#478) | en place pour la carte : chargée à l'ouverture de la page |
| OPTV-016 | Parallélisme indépendant | V4-09 (#474) | documenté |
| OPTV-017 | Index de base | V4-19 (#485) | un index ajouté |
| OPTV-018 | Traces OpenTelemetry | V4-01 (#466) | documenté |
| OPTV-019 | Localisation app/base | V4-05 (#470) | documenté |
| OPTV-020 | Rendu serveur/build | V4-33 (#499) | équivalent en place |
| OPTV-021 | Scripts tiers différés | V4-33 (#499) | en place |
| OPTV-022 | Découpage JS par page | V4-03 (#468) | documenté |
| OPTV-023 | Virtualisation grandes listes | V4-16 (#481) | sans objet au Bestiaire |
| OPTV-024 | Colonnes SQL strictement utiles | V4-19 (#485) | documenté |
| OPTV-025 | Pool de connexions | V4-19 (#485) | documenté |
| OPTV-026 | Éviter rerenders/recalculs | V4-23 (#489) | documenté |
| OPTV-027 | Cache-Control HTTP | V4-35 (#501) | sans objet |
| OPTV-028 | Load balancing | V4-35 (#501) | sans objet |
| OPTV-029 | Polices auto-hébergées/WOFF2 | V4-26 (#492) | documenté |
| OPTV-030 | Monitoring performance réelle | V4-01 (#466) | documenté |
| OPTV-031 | Tests appareils/réseaux lents | V4-01 (#466) | documenté ; vrai matériel NOT_RUN |
| OPTV-032 | Optimisations Qt, Python et SQLite | V4-36 (#502) | réalisé par lot ; budgets Windows NOT_RUN |
| OPTV-033 | Démarrage et caches | V4-33 (#499) | réalisé ; cible EXE NOT_RUN |
| OPTV-034 | Images et caches d'images | V4-32 (#498) | réalisé ; conversion d'images : #668 |
| OPTV-035 | SQL et accès aux données | V4-19 (#485) | mesuré, un accès corrigé |
| OPTV-036 | Fluidité et fuites | V4-32 (#498) | fuite des Guides corrigée ; durée longue NOT_RUN |
| OPTV-037 | Règles pour le code futur | V4-08 (#473) | **ouvert** : #473 |
| OPTV-038 | Mesures Doctor | V4-01 (#466) | outillage en place |
| OPTV-039 | Couverture des nouveautés | V4-02 (#467) | documenté |
| OPTV-040 | Contrôle des régressions | V4-08 (#473) | **ouvert** : #473 |
| OPTV-041 | PC modeste et DOFUS | V4-34 (#500) | NOT_RUN |
| OPTV-042 | Installation et mise à jour | V4-35 (#501) | NOT_RUN |
| OPTV-043 | Traçabilité | V4-36 (#502) | ce document |

## Historique : 36 OPT, 50 RAM, 20 constats
Le registre complet reste dans `docs/performance/opti-v3-global-2026-11-04.md`, au commit `318473b9aee43b006c05c368155fd768a5a126aa` de la branche de #367, fermée sans fusion. **Cette branche doit être gardée** : c'est la seule copie. Il n'est pas recopié ici, pour ne pas créer un second registre.

| Groupe | Où il a été traité | Ce qui manque |
|---|---|---|
| Préchargement, Quêtes, Succès (OPT-P0-02 et 04 à 06, P2-15 à 20 ; RAM-26 à 29, 35) | V4-21 à V4-23, V4-32, V4-33 | mesure sur l'exécutable |
| Guides (OPT-P0-03, P1-07, 10, 12, P2-18 ; RAM-20, 21, 23, 25, 38) | V4-24 à V4-29 ; les anciens parcours visés ont été remplacés | recette Windows |
| Accueil, cycles et fuites (OPT-P1-08, 11, 13 ; RAM-01 à 16, 40, 42, 47) | V4-04, V4-32 : 50 allers-retours sur 13 écrans | mémoire native Qt, sessions longues |
| Carte, Craft, Stuffs, Bestiaire (RAM-17 à 19, 22, 24, 30 à 33, 48) | V4-07, V4-11 à V4-17 | mesure Windows |
| Installation (OPT-P0-01, P2-21 à 24, P3-25 ; RAM-36, 50) | #285, V4-35 | vraie installation |
| Outils et CI (OPT-P1-09, 14, P3-30 à 36 ; RAM-37, 39, 41, 43 à 46) | V4-01, V4-08, V4-31, V4-34 | #473 |
| Natif et DOFUS (OPT-P3-26, 27, 29) | aucune preuve automatique possible | recette Windows |
| Pages non livrées (OPT-P3-28) | Chasse au trésor et Ocre restent « en préparation » | décision produit |
| Style et polices (RAM-34, 49) | audit V4-26 | lot UI |

Constats D367 :
- D367-02, gel possible au retour à l'Accueil : corrigé avant ce lot par `0ca66038e` ; la page est libérée sans attendre ses chargements.
- D367-09, cycles 20 et 50 : faits hors écran en V4-32, pas sur Windows.
- D367-11, WebEngine et Pdf : prouvés jamais chargés en V4-31 ; retrait dans #670.
- D367-12, `SELECT *` : aucun ralentissement trouvé en V4-19 ; un seul accès corrigé.
- D367-07, 08, 13 et 14 (vraie machine, gels, comparaison Windows, vrais comptes) : NOT_RUN, recette.
- D367-03, 04 et 06 (limites des outils de mesure) : toujours vrais ; la recette mesure le vrai exécutable.
- D367-01, 05, 10, 15 à 20 : propres à la PR #367, fermée. Sans objet pour le code V4.

## Les 25 critères
| Axe | Preuves disponibles | Pourquoi il n'est pas noté |
|---|---|---|
| Fiabilité F1–F5 | tests à chaque lot, incidents V4-34 | focus et comptes DOFUS réels NOT_RUN |
| Performance P1–P5 | mesures Linux avant/après, CI Windows | budgets sur l'exécutable NOT_RUN |
| Architecture A1–A5 | découpages V4, cliquet de dette, retrait de code mort | `main.py`, `theme.py` et d'autres restent longs (#582, #584) |
| Données D1–D5 | migration, sauvegarde, disque plein, arrêt brutal testés | vraie mise à jour NOT_RUN |
| Développement IA I1–I5 | Doctor, contexte IA, CI ciblée | V4-08 (#473) non clos |

## Budgets
| Budget | Cible | État |
|---|---|---|
| Démarrage de l'exécutable jusqu'à l'Accueil | 3 s (P95) | NOT_RUN ; le tout premier lancement la dépassera |
| Mémoire à l'Accueil | 70 Mio | non atteinte sous Linux depuis les sources : 108,5 Mio |
| Pic de mémoire, tous processus | 180 Mio | non prouvé ; la CI Windows accepte jusqu'à 231 Mo |
| Processeur au repos | < 0,5 % | NOT_RUN sur l'exécutable |
| Clic, onglet, fiche, gel de 100 ms | 50 / 100 / 300 ms | NOT_RUN sur l'exécutable |

Si une cible est irréaliste, la décision revient au propriétaire. Aucun seuil n'a été changé.
