# CI : campagne lourde selon l'impact réel (#590)

Depuis #624, une PR ne construit plus l'EXE : la campagne n'en vérifie que les
contrats de packaging. L'EXE se fait à la synchronisation vers l'app, voir
`docs/distribution/SETUP.md`. Les mesures plus bas datent d'avant ce changement.

Avant, la campagne lourde partait dès 8 fichiers produit modifiés, ou 12
fichiers dont 4 produit. Une PR de progression reconstruisait donc l'EXE, alors
qu'une montée de version de Qt ne le faisait pas.

## Règle

| Impact | Exemples | Campagne |
|---|---|---|
| Packaging | `app/distribution/`, `scripts/windows/`, `DOFUS.bat` | oui |
| Démarrage | `main.py`, `launch.py`, `app/startup*.py`, préchargements | oui |
| Dépendances | `requirements-pyside.txt` | oui |
| Données livrées | images, bases SQLite et autres fichiers de `data/` | oui |
| Contenu JSON de `data/` (#623) | quêtes, guides, routes | non |
| Tout le reste, quelle que soit la taille | services, vues, tests, docs | non |

Une suppression compte comme une modification. Une PR limitée à la CI ou aux
docs garde ses contrôles ciblés : si elle modifie le workflow de l'EXE, seuls
les contrats de packaging tournent.

L'exception JSON vaut pour les fichiers que la publication réemballe sans
recompiler ; un test vérifie que les deux règles acceptent les mêmes chemins. Un
JSON mêlé à une image ou à du code de démarrage n'enlève rien à la campagne.
**Ce qui n'est plus mesuré** : l'effet d'un gros ajout de JSON sur la RAM et le
préchargement. Pour le mesurer, lancer la campagne à la demande.

À la demande : GitHub, Actions, « Atlas Doctor Complete Benchmark » (campagne et
EXE) ou « Atlas Windows Distribution », sur la branche voulue. Les benchmarks
bornés restent disponibles par commentaire, voir `docs/atlas-tools-on-demand.md`.

## Rejeu sur des PR passées

Ancien et nouveau plan calculés sur les SHA exacts de base et de tête.

| PR | Contenu | EXE et campagne avant | Après | Attente | Calcul cumulé |
|---|---|---|---|---|---|
| #523 (L24) | progression | oui | non | 41,9 → 23,1 min | 81,8 → 34,9 min |
| #562 | Doctor lot 3 | oui | non | 56,4 → 39,5 min | 94,0 → 49,6 min |
| #521 (L23) | SQLite | non, mais 3 benchmarks | aucun benchmark | 21,9 → 21,9 min | 42,0 → 32,8 min |
| #550 | Qt/PySide 6.12.1 | non | oui (dépendances) | plus longue, voulu | plus long, voulu |
| #570 | données de guides | oui | oui à l'époque ; non depuis #623 (97 JSON dans `data/`, rien d'autre) | inchangée | inchangé |

Les durées « avant » viennent des jobs GitHub des runs 50847908714, 50829542477
et 50843248608. Les durées « après » sont une projection : mêmes durées de jobs
mesurées, sans les jobs qui ne sont plus sélectionnés. Elles ne remplacent pas
une mesure sur de prochaines PR.

Entre le 30/11 et le 22/12/2026, les PR certifiées avec succès ont une durée
médiane de 56,2 min avec la campagne (7 runs) et de 13,7 min sans (54 runs).

## Défauts attrapés

Sur les 10 campagnes terminées de cette période, aucun job de la campagne n'a
échoué. Les 3 runs rouges ont échoué dans `Domain or Release Validation`, qui
reste exécuté. Dix runs ne prouvent pas que la campagne ne trouvera jamais rien :
elle reste donc obligatoire pour les quatre impacts ci-dessus.

## Passages dépassés

Tout workflow déclenché par une PR annule son passage précédent sur la même PR.
Neuf workflows ne le faisaient pas. Un test refuse un nouveau workflow de PR
sans annulation ; seuls sont exemptés ceux qui ne tournent que lorsqu'on modifie
leur propre fichier.

# CI : tests et jobs choisis par le moteur d'impact (#595)

Avant, une PR lançait tous les tests des domaines qu'elle déclarait, choisis par
des motifs de noms. Désormais le moteur d'impact de Doctor
(`atlas_doctor.py explain --view tests`) lit le code de la base et de la tête et
retire les tests dont il prouve qu'ils ne peuvent pas atteindre le changement.

## Règle

Le certificat d'une PR lance toujours :

1. les groupes critiques de la politique **de la base**, le registre CI
   (`ci_tooling_scope.TESTS`) et chaque test modifié. Le moteur n'y touche jamais ;
2. les tests des domaines touchés, sauf ceux classés `NOT_REACHED`.

Un test est gardé s'il appelle une fonction, une classe ou une constante
modifiée, s'il lit le texte d'un fichier modifié, s'il nomme ce fichier ou son
dossier, ou si le moteur ne sait pas conclure (`UNDECIDABLE` : parcours du dépôt,
import calculé). Un commentaire ne réveille que les tests qui lisent ce fichier.

Les jobs Doctor UI, import des providers et contrats JSON suivent la même règle :
un job n'est retiré que si **aucun** de ses points d'entrée n'atteint le
changement. Un job dont le workflow est modifié tourne toujours.

La sélection large d'avant est conservée en entier si :

- un fichier est supprimé, renommé ou change de type ;
- le moteur, la politique de sélection ou l'environnement commun des tests change ;
- un fichier est hors carte (dépendances, lanceur, extension inconnue) ;
- un fichier Python est illisible, Git échoue, ou le rapport vise un autre SHA.

Le certificat recalcule la sélection depuis Git ; il ne relit pas celle du plan.
`domain_test_evidence.json` liste dans `selection` les tests laissés de côté.
La FULL à la fusion, les contrôles de sécurité et les certifications ne changent pas.

## Rejeu sur 17 PR passées

Modules de tests du certificat, et leur durée mesurée module par module sur la
même machine Linux. Sur GitHub (Windows), #523 a mis 772 s là où cette mesure
donne 554 s, soit environ 1,4 fois plus. Les durées « après » sont une projection.

| PR | Contenu | Mode | Modules | Durée des tests |
|---|---|---|---|---|
| #523 | L24, progression | impact | 316 → 186 | 554 → 484 s |
| #562 | Doctor lot 3 | large : suppression | 367 → 367 | 599 → 599 s |
| #576 | données de guides et outils Ganymède | impact | 301 → 301 | 564 → 564 s |
| #575 | nettoyage, 12 suppressions | large : suppression | 269 → 269 | 530 → 530 s |
| #521 | L23, SQLite | impact | 297 → 140 | 543 → 421 s |
| #524 | L25, page quêtes | impact | 315 → 156 | 576 → 454 s |
| #520 | page guides | impact | 268 → 230 | 530 → 523 s |
| #512 | outils | impact | 333 → 161 | 584 → 459 s |
| #513 | outils | impact | 331 → 159 | 580 → 455 s |
| #516 | navigation des outils | impact | 332 → 160 | 580 → 456 s |
| #509 | interface | impact | 80 → 71 | 209 → 190 s |
| #514 | interface et démarrage | impact | 101 → 83 | 215 → 208 s |
| #515 | interface | impact | 79 → 67 | 205 → 201 s |
| #519 | CI seule | impact | 41 → 41 | 111 → 111 s |
| #550 | Qt/PySide 6.12.1 | large : fichier hors carte | 331 → 331 | 580 → 580 s |
| #511 | moteur de sélection modifié | large : moteur modifié | 332 → 332 | 582 → 582 s |
| #572 | fusion Doctor, suppressions | large : fichier hors carte | 50 → 50 | 133 → 133 s |

Sur les 11 PR produit où le moteur a conclu, la médiane passe de 301 à 159
modules et de 554 à 455 s de tests. L'analyse ajoute environ 18 s au certificat,
et 11 s au plan quand un de ces jobs est candidat. Le gain en attente est donc
modéré : six modules lourds, surtout des audits de guides et de succès, font la
moitié de la durée, et ils atteignent vraiment la plupart des changements. #576
ne gagne rien : presque tous les tests de guides nomment les dossiers modifiés.

Le seul job retiré dans ce rejeu est l'import des providers (27 s, en parallèle) :
Doctor UI et les contrats JSON atteignaient réellement chacun de ces changements.

## Ce qui prouve qu'on ne rate rien

- **Exécution réelle.** Les 730 modules de tests ont été tracés : fonctions
  exécutées et fichiers ouverts. Pour les modules que le moteur juge décidables,
  les 33 080 fonctions exécutées et les 47 532 fichiers lus étaient tous prévus.
- **Vraies pannes connues.** #431 a été rejouée en plus pour sa panne.

| Panne réelle | Couverture après ce changement |
|---|---|
| #431, `test_pyside_shell` (2 échecs) | module sélectionné |
| #575 et #572, latence du preflight développeur | job Graphify inchangé |
| #572, test manquant dans Graphify | job Graphify inchangé |
| #572 et #550, contexte IA périmé | plan CI inchangé |
| `doctor-preflight-deleted-files`, `test_atlas_doctor_dev_events` | job Graphify inchangé |
| #576, contrat de livraison | garde de livraison inchangée |

#520, #521, #523, #524 et #562 n'ont aucun passage de PR en échec sur GitHub.

## Limites

L'analyse est statique, par nom. Elle choisit des tests et ne prouve jamais un
PASS. Un effet qui ne passe ni par un nom, ni par un fichier nommé, ne serait vu
que par la FULL à la fusion, qui reste complète.

# CI : ne pas rejouer ce qui est déjà prouvé sur la PR (#603)

Une PR certifiée puis mise à jour depuis `main` relançait tous ses tests.
Désormais le certificat repart du dernier certificat vert de la même branche.

## Règle

Un module de tests n'est pas relancé si les deux conditions sont réunies :

1. il était vert sur un commit précédent de la branche, preuve authentifiée ;
2. le moteur d'impact le classe `NOT_REACHED` pour tout ce qui a changé depuis,
   ou l'arbre Git est strictement identique.

Les groupes critiques de la politique de la base tournent toujours, même à arbre
identique. Doctor UI, l'import des providers et les contrats JSON suivent la même
règle ; Doctor UI tourne aussi dès qu'un scénario nouveau est demandé.

`tools/ci_pr_proof.py` authentifie la preuve. Elle est refusée, et tout est
relancé, dès qu'un point manque :

- run `Phase Certification` de PR, terminé en succès, même dépôt, même branche,
  moins de 7 jours, et job de certification vert sur ce SHA exact ;
- commit prouvé ancêtre du candidat, ou arbre Git identique ;
- empreinte SHA-256 des artefacts conforme à celle donnée par GitHub ;
- même Python, même image Windows, mêmes versions de paquets (modules de tests) ;
- workflow, moteur, sélection et outils de preuve non modifiés, ni par la PR, ni
  depuis la preuve.

`domain_test_evidence.json` sépare `required_modules` (exécutés sur ce SHA) et
`reused_modules` (SHA, run et date d'origine). La date est celle de l'exécution
réelle : réutiliser une preuve ne la rajeunit pas. Le jeton GitHub n'est donné
qu'à l'étape de recherche, jamais à celle qui lance les tests.

Le moteur accepte maintenant la suppression d'un fichier autre que Python et les
documents de `.agents/` : ils se suivent par leur nom, comme un ajout. Une PR qui
supprime un fichier passe toujours par la FULL.

## Rejeu sur 27 repassages réels

Du 1er au 22/12/2026, 70 passages de PR sont verts, dont 27 suivent un passage
vert de la même PR. Les 27 couples ont été rejoués avec ce moteur. Les durées
sont mesurées module par module sur Linux ; « après » est une projection.

| Repassages | Nombre | Effet |
|---|---|---|
| PR produit, preuve utilisable | 2 | 519 → 199 s et 519 → 406 s de tests |
| PR limitée à la CI | 7 | aucun : 107 s, le registre CI est presque toujours atteint |
| Moteur, sélection ou workflow modifié | 12 | aucun, refus voulu |
| Python supprimé ou fichier hors carte depuis la preuve | 3 | aucun, refus voulu |
| Suppression dans la PR | 3 | FULL, inchangée |

Le gain est donc rare sur cette période, où beaucoup de PR modifiaient la CI
elle-même. Parmi les 12 refus, 2 auraient gagné environ 130 s chacun : ces PR
touchaient `ci_domain_certification.py`. Aucun des 27 n'avait un arbre identique,
et aucun n'aurait évité Doctor UI.

Coût : quelques appels à GitHub, et une seconde lecture du diff sur l'index déjà
construit. Rien n'est analysé en plus pour une PR limitée à la CI.

## Limites

Les preuves sont lues sur GitHub : les certificats antérieurs à ce changement
n'indiquent pas leur environnement et sont refusés. La réutilisation ne commence
donc qu'au deuxième passage vert d'une branche. Pour un job spécialisé, l'image
Windows n'est pas comparée. La FULL à la fusion rejoue tout.

# Fichiers générés : plus de conflit à chaque fusion (#613)

L'index IA et les totaux du cliquet changeaient dans presque toutes les PR, donc
chaque fusion mettait les autres en conflit. GitHub n'exécute pas les pilotes de
fusion Git : la seule solution est de ne pas stocker ce qui se calcule.

- L'index vient de `python -m tools.ai_context index`. `ai_context check` échoue
  si `.ai/context_index.json` revient ; `ai_context sync` le retire.
- Les totaux viennent des `findings` de `tools/static_debt_baseline.json`.
- Le cliquet refuse en plus une baseline plus permissive que celle de la base de
  la PR. Avant, une remontée faite à la main, totaux compris, passait.

Rejeu des 95 fusions de `main` vers une branche, depuis le 01/12/2026 :

| Fusion | Avant | Après |
|---|---|---|
| Sans conflit | 10 | 82 |
| En conflit seulement sur ces fichiers | 72 | 0 |
| En conflit aussi sur d'autres fichiers | 13 | 13 |

Les 3 fusions où la baseline était en conflit donnent alors, sans intervention,
exactement les `findings` retenus à la main. Limites : une PR ouverte qui porte
encore l'index a un dernier conflit, réglé par `ai_context sync` ; deux PR qui
changent la dette du même fichier, ou de lignes voisines, restent en conflit.
