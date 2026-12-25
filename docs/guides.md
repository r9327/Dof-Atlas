# Guides

Vision produit : issues #682 à #687. Ordre des travaux : issue #671.

## État

- **Guide Ultime** : route `data/routes/guide_ultime_manual/manifest_v1.json`,
  statut `CERTIFIED`. Un seul fichier par contenu, sans version empilée. Verrou :
  `canonical_lock.json`, même dossier.
- **Dofus Sylvestre** : deuxième guide optimisé.
- **Guides « pas à pas »** : 95 guides, 7 704 étapes, écrits par Atlas depuis les faits
  de Ganymède et du jeu. Essai Windows avec Dofus : à faire (#569).
- **Parcours générés** Ultime et Rush : aperçus, non branchés.

## Règles produit

- **Une fiche source = une fiche Atlas.** Rien n'est résumé, fusionné ni inventé.
- **Un seul lecteur** : `SharedGuideManualView` et ses cartes.
- Cliquer une coordonnée copie `/travel x,y`; rien n'est envoyé au jeu. Invalide : refusée.
- Pas à pas : cliquer un nom le copie; `↗` ouvre la fiche, une fois par étape. Ailleurs, le nom
  ouvre la fiche. Données du jeu illisibles : guide ouvert, sans `↗`. « Étape 33 » ouvre
  cette étape, aussi d'un autre guide; aucun lien si le guide n'est pas dit. « ← Retour » rend étape, hauteur, personnages.
- « Paramètres » : copier la position suivante en validant, ou par raccourci (jamais celui de
  l'Organizer).
- L'anneau d'un portrait = sa progression sur le guide. La pastille = fiche affichée
  validée par ce personnage.
- Valider une fiche est un geste du joueur. Une case cochée ne termine ni quête ni succès.
- Pas à pas, seule exception : le réseau confirme une fin de quête et toutes celles de l'étape
  sont finies : cochée, marquée « auto ». Décochée à la main : jamais recochée seule
  (`guide_auto_steps.json`, hors Git). Version de Dofus inconnue : inactive.
- Préparation : quantités réelles, sans double comptage. Rien d'inventé.
- L'accueil ne charge que les métadonnées; une route est chargée au clic.

## Identités et progression

- Personnage : `character:<id_dofus>`. Jamais le nom, l'ordre ou le PID.
- Guide importé : `source_guide:<guide_id>`; fiche : `source:<guide_id>:<source_step_id>`.
- `GuideProgressService` est le seul à écrire. Guides, Quêtes et Succès partagent la
  même vérité.
- Droits et prérequis sont revérifiés à chaque écriture. Un service libéré n'écrit plus.
- Un ID retiré du guide n'efface pas la sauvegarde. Sans inventaire exact :
  « inconnue », jamais 100 %.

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
  les candidats du jeu et refuse un objectif qui en nomme un autre.
- Parcours : `path` donne les gestes de chaque ligne dans l'ordre, avec des codes d'Atlas
  (`places.py`) et des IDs du jeu. `more` : mots non lus; `miss` : ils comptent; `tips` : astuce non reprise.
- Images : seulement leur nombre et leur action (`image`), jamais l'image ni son adresse.
- Quantités : guide, sinon objectif de quête qui nomme l'objet ou le monstre, sinon
  `quantity_reason`.

Résolu au 24/12 : quêtes 97 %, objets 99,8 %, PNJ 83 %, objectifs 49 %, cartes 11 %.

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

Il faut les données du jeu (`docs/donnees.md`). Sortie 1 : deux
constructions différentes; 2 : entrée absente ou non conforme. Résultats et bilan chiffré
(`_report.json`) : `data/encyclopedia/guides/unified/`.

## Mettre en service un export externe

1. **Comparer** avec `tools.atlas_guide_conformity` : zéro écart, inventaire complet.
2. **Préparer** un candidat hors de l'app : `tools.atlas_guide_pipeline`.
3. **Installer** en transaction : `tools.atlas_guide_package_publisher`, retour arrière
   sans toucher à la progression.
4. **Ouvrir** par `GuideTrustedSourcePackage` : octets, source, version et témoin
   indépendant contrôlés. Un doute : guide fermé.
5. **Essayer** sous Windows avec Dofus, fiche par fiche (#362).

Registre et témoin : pas encore créés.

## Les 95 guides pas à pas

`tools.guide_atlas` écrit un fichier par guide dans `data/encyclopedia/guides/atlas_guides/`
et leur index. Étapes et ordre de la source; phrases et astuces d'Atlas; aucun texte,
image ni lien d'origine.

```powershell
py -3.13 -m tools.guide_atlas           # contrôle, n'écrit rien
py -3.13 -m tools.guide_atlas --write   # réécrit les 95 guides et l'index
```

- Principe : le minimum pour jouer, chaque info une fois. Un guide complet est contrôlé contre la
  source, puis `brief.py` le raccourcit; `brief_check.py` bloque toute perte.
- Trajet extérieur sûr : « Aller en [x,y] ». Grotte, tour, dimension ou transport : chemin sur
  une ligne.
- Ligne sans sens : `unclear.py`, avec preuve ou « inconnu ». « À faire » : `announce.py`.
- Textes et captures : `data/local/guide_edits/`, hors Git. Ils suivent leur ligne après une
  régénération; si elle a changé, elle passe dans « Infos à compléter ».
- Chaque position garde son monde : `[2,2] · Srambad`. Copie `/travel` : monde normal sûr
  seulement. Réglage : `travel` dans `services/guide_atlas_worlds.py`.
- Adversaire ou mode inconnu : seulement dans « Infos à compléter ».
- Phrase mal lue : `hand_written.json`; étape confuse : `rewrites.json`. Les faits restent contrôlés.
- Donnée corrigée : `settled.json`; désaccord avec le jeu : `disputes.json`. Sans
  preuve écrite : blocage.
- Bloquent aussi : quête avant son prérequis, guides qui se contredisent.
- `guide_trust.json` liste l'inconnu et l'« à tester en jeu »; le reste est sûr. Rush et Full
  Succès n'utilisent que le sûr.
- `reading.py` bloque phrase coupée, faux renvoi, chemin mal placé.
- `exits.py` : « Sortir » d'un bâtiment, si c'est sûr.
- Pages de 12 à 20 lignes, étape jamais coupée, une case par étape. « Page 1 / 45 » suit la
  fenêtre; progression et position restent par étape.

## Générateur de parcours

`tools.guide_routes` ordonne hors ligne deux profils : **Ultime** (succès) et **Rush**
(Dofus et niveaux). Il ne publie rien.

- On ordonne des **actions** (prise, objectif, combat, rendu), pas des quêtes.
- Priorité : prérequis, niveaux, cartes revisitées, marche.
- Deux cartes aux mêmes coordonnées sont différentes.
- Combat commun : boss, salle, instance, prises et prérequis identiques.
- Stocks jamais supposés acquis. Événements exclus.

```powershell
py -3.13 -m tools.guide_routes generer --inputs <sources> --stable <export-client> --sortie <nouveau-dossier>
py -3.13 -m tools.guide_routes bilan --inputs <sources> --snapshot <instantané> --sortie <bilan.json>
py -3.13 -m tools.guide_routes regressions --inputs <sources>
```

Gain non mesuré en jeu : #460.

## Contrôler les guides

```powershell
py -3.13 -m tools.guide_tools_cli doctor
```

Entrées : `tools.guide_gps`,
`tools.guide_forensic`, `tools.validate_guide_ultime_manual_transversals` et
`tools.guide_tools` (Guide Integrity).

`tools.guide_integrity_contracts` fixe la frontière : chaque action devient une `GuideAction`,
et on contrôle ces données, pas le texte affiché. Text heuristics stay compatibility
diagnostics and must not be promoted blindly from REVIEW to HARD.

Après une modification voulue de la route Ultime, réécrire son verrou avec
`tools.audit_guide_ultime_canonical_lock --write`. Il refuse une empreinte ou un nombre de
fiches différent, et tout fichier du dossier que le manifeste ne nomme pas. Ne pas
corriger une phrase de la route qui cite une ancienne version : des identifiants en dépendent.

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
  `tools/guide_atlas/`; contrôle : `test_guide_atlas*.py`.
- Progression : `services/guide_progress_service.py`.
- Tests : `test_guide_*.py`, `test_ganymede_*.py`.

Point lent : première ouverture de Dofus Sylvestre **depuis les sources**, 16 à 21 s (#502).
