# Guides

Un seul lecteur pour tous les guides, des faits vérifiés, la progression par
personnage. Vision produit : issues #682 à #687. Ordre des travaux : issue #671.

## État

- **Guide Ultime** : route canonique `data/routes/guide_ultime_manual/manifest_v1.json`,
  statut `CERTIFIED`. Un seul fichier par contenu, sans version empilée. Verrou :
  `canonical_lock.json`, même dossier.
- **Dofus Sylvestre** : deuxième guide optimisé.
- **Guides « pas à pas »** : 95 guides, 7 704 étapes, écrits par Atlas depuis les faits
  de Ganymède et du jeu, ouverts dans l'app. Essai Windows avec Dofus : à faire (#569).
- **Parcours générés** Ultime et Rush : aperçus de développement, non branchés.

Un ancien PASS ne vaut pas pour un nouveau commit.

## Règles produit

- **Une fiche source = une fiche Atlas.** Ordre, actions, notes et choix sont gardés.
  Rien n'est résumé, fusionné ni inventé.
- **Un seul lecteur** : `SharedGuideManualView` et ses cartes. Pas de deuxième rendu ni
  de palette propre aux Guides.
- Cliquer une coordonnée copie exactement `/travel x,y`. Aucune commande n'est envoyée
  au jeu. Coordonnée invalide : refusée. Pas de calculateur de Zaap dans les Guides.
- Quête, succès, monstre et boss ouvrent la fiche Atlas; un objet copie son nom.
- L'anneau d'un portrait = sa progression sur le guide. La pastille = fiche affichée
  validée par ce personnage.
- Valider une fiche est un geste du joueur. Une quête citée ne prouve pas que la fiche
  est finie. Une case cochée ne termine ni quête ni succès.
- Préparation : quantités réelles, sans double comptage. Une quantité absente reste
  absente.
- L'accueil des guides ne charge que les métadonnées. Une route est chargée au clic,
  libérée au retour.

## Identités et progression

- Personnage : `character:<id_dofus>`. Jamais le nom, l'ordre ou le PID.
- Guide importé : `source_guide:<guide_id>`; fiche : `source:<guide_id>:<source_step_id>`.
- `GuideProgressService` est le seul à écrire. Guides, Quêtes et Succès partagent la
  même vérité.
- Droits et prérequis sont revérifiés à chaque écriture. Un service libéré ne peut
  plus écrire.
- Un ID retiré du guide n'efface pas la sauvegarde. Sans inventaire exact, la
  progression s'affiche « inconnue », jamais 100 %.

## Contenu Ganymède

- On stocke des **faits** : IDs, ordre, quantités, coordonnées, type d'action. Jamais le
  texte rédigé, les captures ni les astuces. Les libellés viennent des données du jeu.
- Pages brutes en cache local (`.cache/ganymede/`), hors Git.
- Un ID est résolu seulement si une donnée du jeu le désigne seul. Jamais « le plus
  proche ». Sinon `ambiguous` ou `unknown`, avec la raison.
- Des coordonnées seules ne choisissent pas une carte, sauf un zaap unique.
- Si le jeu et le guide se contredisent, le jeu gagne et l'écart est noté avec une
  décision (`_contradictions.json`) ; `review: true` = à revoir par le propriétaire.
- Le numéro de quête Ganymède n'est pas l'ID du jeu.
- PNJ : Ganymède surligne les noms en jaune. Un surlignage égal à un nom de PNJ du jeu
  (anglais, épinglé) donne les IDs de ce nom ; seuls les IDs sont écrits. Ce nom départage
  les candidats du jeu, et refuse un objectif choisi par élimination s'il nomme un autre PNJ.
- Parcours : `path` donne les gestes de chaque ligne dans l'ordre (entrer, monter, cliquer,
  parler, répondre, zaap, cartes à parcourir), avec des codes d'Atlas (`places.py`) et des IDs
  du jeu. `more` signale une ligne qui dit plus que ces faits, `tips` une astuce non reprise.
- Images : on note seulement qu'une action a une image (`image.count`, `relation`), jamais
  l'image ni son adresse.
- Quantités : celle du guide, sinon celle de l'objectif de quête qui nomme l'objet ou le
  monstre. Sinon `quantity_reason`.

Résolu au 24/12 : quêtes 97 %, objets 99,8 %, PNJ 83 %, objectifs 49 %, cartes 11 %
(surtout à cause des déplacements relatifs).

```powershell
py -3.13 -m tools.ganymede_guides.npc_names --download  # noms de PNJ anglais épinglés
py -3.13 -m tools.ganymede_guides                   # rapport, lecture seule
py -3.13 -m tools.ganymede_guides --fetch --write   # récupère ce qui manque
py -3.13 -m tools.ganymede_ids --json               # relie aux IDs du jeu
```

`tools.ganymede_ids` a besoin des données du jeu : voir `docs/donnees.md`. Résultats :
`ganymede_extracted/` et `ganymede_resolved/`, dans `data/encyclopedia/guides/`.

## Base unifiée

`tools.guide_base` croise hors ligne le jeu, les guides Ganymède résolus, les guides Atlas et
la route manuelle : quêtes, prérequis, lieux, donjons, monstres, succès. L'app ne lit pas
encore cette base.

- Le jeu est la référence. Chaque quête du jeu y est, citée ou non par un guide.
- Rien n'est deviné : un code de condition sans sens établi reste `unmapped`, une condition
  illisible reste `unknown`, avec leur valeur brute. Les codes sont sensibles à la casse.
- Un nom de la route manuelle est rattaché seulement s'il égale un seul nom du jeu.
- Aucun conflit n'est tranché : chacun est listé avec sa source dans `_conflicts.json`.
- Une condition s'écrit `{"any_of": [[atome, …], …]}` : une seule des listes suffit, mais en
  entier. Codes reconnus : `tools/guide_base/criteria.py`.

```powershell
py -3.13 -m tools.guide_base           # contrôle, n'écrit rien
py -3.13 -m tools.guide_base --write   # réécrit la base
```

Il faut les données du jeu (`docs/donnees.md`) et les guides résolus. Sortie 1 : deux
constructions différentes; 2 : entrée absente ou non conforme. Résultats et bilan chiffré
(`_report.json`) : `data/encyclopedia/guides/unified/`.

## Mettre un guide importé en service

1. **Comparer** la source et Atlas, avant et après, avec `tools.atlas_guide_conformity`.
   Zéro écart, inventaire complet, référence indépendante de l'export Atlas.
2. **Préparer** un candidat hors de l'app : `tools.atlas_guide_pipeline`. Il ne s'active
   jamais seul.
3. **Installer** en transaction : `tools.atlas_guide_package_publisher`. Version immuable,
   sélection vérifiée, retour arrière sans toucher à la progression.
4. **Ouvrir** par `GuideTrustedSourcePackage` : octets, source et version contrôlés, plus
   un témoin indépendant révocable. Un doute : guide fermé, jamais un autre à la place.
5. **Essayer** sous Windows avec Dofus, fiche par fiche (#362), avant le guide suivant.

Le registre de production et ce témoin n'existent pas encore. Un drapeau dans un JSON,
une empreinte ou un test sur données fictives ne remplacent ni l'un ni l'autre.
Diagnostic manuel du pilote : `tests/test_atlas_guide_live_cawotte_probe.py`.

Ce circuit sert à un export externe. Les 95 guides pas à pas suivent la section suivante.

## Les 95 guides pas à pas

`tools.guide_atlas` écrit un fichier par guide dans `data/encyclopedia/guides/atlas_guides/`
et leur index (empreinte, compteurs). Mêmes étapes et même ordre que la source; phrases et
astuces écrites par Atlas; noms et IDs du jeu; aucun texte, image ni lien d'origine.

```powershell
py -3.13 -m tools.guide_atlas           # contrôle, n'écrit rien
py -3.13 -m tools.guide_atlas --write   # réécrit les 95 guides et l'index
```

- `* à modifier` : un fait manque, se contredit ou n'est montré que par une image. Jamais
  deviné. Le compteur baisse quand le propriétaire valide sa version.
- « Modifier cette étape » : texte, astuce et capture. Tout est gardé hors Git dans
  `data/local/guide_edits/`, à côté des guides : une régénération n'y touche pas. Si la ligne
  d'Atlas a changé depuis, l'astérisque revient et la version du propriétaire reste affichée.
- « Captures à faire » : étape, position à copier, quoi montrer, dans l'ordre de la route.
- En-tête : prérequis cochés par personnage (quêtes et succès par la progression partagée),
  objets, donjons, monstres, pierres d'âme et métiers.
- Un fichier qui ne correspond pas à l'index ne s'ouvre pas. Retour arrière : annuler le
  commit du guide et de l'index; la progression n'est pas touchée.

## Générateur de parcours

`tools.guide_routes` ordonne hors ligne deux profils : **Ultime** (succès) et **Rush**
(Dofus et niveaux). Il ne publie rien et ne lit pas la progression.

- On ordonne des **actions** (prise, objectif, combat, rendu), pas des quêtes.
- Priorité : prérequis et niveaux, puis moins de cartes revisitées, puis moins de marche.
- Une carte inconnue reste inconnue. Deux cartes aux mêmes coordonnées sont différentes.
- L'XP ne départage jamais deux quêtes. Un gain au passage ne justifie pas un détour.
- Combat commun proposé seulement si boss, salle, instance, prises et prérequis
  concordent. Le même boss ne suffit pas.
- Les stocks sont annoncés, jamais supposés acquis. Événements exclus.
- Les guides du web servent à comparer; ils ne créent ni prérequis ni verrou.
- Le parcours d'origine reste disponible si un bloc optimisé ne convient pas.

```powershell
py -3.13 -m tools.guide_routes generer --inputs <sources> --stable <export-client> --sortie <nouveau-dossier>
py -3.13 -m tools.guide_routes bilan --inputs <sources> --snapshot <instantané> --sortie <bilan.json>
py -3.13 -m tools.guide_routes regressions --inputs <sources>
```

Un gain calculé n'est pas un temps gagné en jeu : essai réel dans #460. Premiers cas à
vérifier : Wa Wobot (835 et 1431), Maison Fantôme (897 et 675), Pourpre (1523, 1524,
1526).

## Contrôler les guides

```powershell
py -3.13 -m tools.guide_tools_cli doctor
```

Entrées officielles, sans numéro de version : `tools.guide_gps` (GPS du joueur),
`tools.guide_forensic`, `tools.validate_guide_ultime_manual_transversals` et
`tools.guide_tools` (Guide Integrity). Les anciennes versions restent dans l'historique Git.

`tools.guide_integrity_contracts` fixe la frontière : chaque action devient une `GuideAction`,
et on contrôle ces données, pas le texte affiché. Text heuristics stay compatibility
diagnostics and must not be promoted blindly from REVIEW to HARD.

Après une modification voulue de la route Ultime, réécrire son verrou avec
`tools.audit_guide_ultime_canonical_lock --write`. Il refuse une empreinte ou un nombre de
fiches différent, et tout fichier du dossier que le manifeste ne nomme pas. Une phrase de la
route qui cite une ancienne version renvoie à l'historique Git : ne pas la corriger, car des
identifiants de progression en dépendent.

Les quatre dernières archives restent dans `artifacts/archive/guide_ultime/`.

## Où c'est dans le code

- Page Guides : `app/modules/encyclopedia/views/guides_view.py` (montage, navigation), une
  partie par rôle dans `guides_*_section.py`, éléments réutilisés dans `guide_*_widgets.py`.
- Lecteur : `manual_route_guides_view`, `shared_manual_*`, `guide_catalog_view`, même
  dossier.
- Route Ultime : `services/guide_ultime_manual_route.py` et
  `guide_ultime_manual_runtime_service.py`.
- Import : `services/guide_shared_route_contract.py`,
  `guide_imported_manual_runtime_service.py`, `guide_trusted_source_package.py`.
- Guides pas à pas : `services/guide_atlas_*.py`, `views/shared_manual_atlas_*.py`,
  `tools/guide_atlas/`; contrôle des 95 : `tests/test_guide_atlas*.py`.
- Progression : `services/guide_progress_service.py`.
- Tests : `tests/test_guide_*.py`, `test_atlas_guide_*.py`, `test_ganymede_*.py`.

Point lent connu : première ouverture de Dofus Sylvestre **depuis les sources**, 16 à 21 s,
car la route est alors calculée. L'app installée embarque la route calculée; durée sur
l'EXE à mesurer (#502).
