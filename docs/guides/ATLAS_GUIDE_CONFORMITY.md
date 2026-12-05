# Atlas Guide Conformity — clean candidate

Status: prototype under development. No certification is claimed.
PR #363 branch: feat/atlas-guide-importer-pr337-20261102, rebuilt as a
single-parent clean commit on main@fa3ecd08b413824856febb918074a625f0387c78
(after #406 Organizer). It does not carry the old #337 commit history.
Its code and documentation diff was checked against the clean #363 candidate;
shared CI ownership rules from Organizer and Guides were reconciled.
PR #363 remains Draft. No real guide route is staged, activated, or certified.

## Plan actif de clôture — 4 décembre 2026

**Décision prioritaire du 4 décembre ([#363](https://github.com/r9327/Dof-Atlas/pull/363), [#361](https://github.com/r9327/Dof-Atlas/issues/361), [#362](https://github.com/r9327/Dof-Atlas/issues/362)) :** aucun justificatif de licence externe ne conditionne le diagnostic isolé ni la livraison du code. Les contrôles techniques, la provenance, la fidélité, la référence indépendante et la recette Windows/DOFUS sont conservés. Une publication de contenu tiers reste distincte et ne reçoit aucun faux reçu de droits. Les anciennes formulations contraires sont historiques.

Le contrat #361 conserve les 19 IDs GIMP. #363 livre le socle partagé.
Après sa fusion, Cawotte est le premier des 95 guides suivis dans #451.
GIMP-007 et GIMP-017 sont reportés à la recette indépendante #362. Ils restent
requis avant l’activation de Cawotte et le passage au guide suivant.
Le journal archivé conserve les décisions et résultats à leurs SHA d’origine.
[Contrat #361](https://github.com/r9327/Dof-Atlas/issues/361),
[recette #362](https://github.com/r9327/Dof-Atlas/issues/362),
[suivi #451](https://github.com/r9327/Dof-Atlas/issues/451),
[journal archivé](archive/pr-363-history-2026-12-01.md).

Réutiliser le manifeste canonique, le registre révocable, le vérificateur
indépendant, l'extracteur, le comparateur, le publieur transactionnel, le
lecteur et le modèle communs. La progression utilise le service canonique
par `character:<id_dofus>`. Les règles propres à chaque guide s'appuient sur
les IDs Dofus et les services Atlas pour leur validation.

### État du candidat

- Le lecteur et le panneau continu copient les coordonnées avec le presse-papiers.
  Le calculateur et les raccords d'envoi propres aux Guides ont été retirés.
  Le lecteur conserve les instructions de déplacement et le texte du guide
  autour des coordonnées et des pictogrammes Zaap.
- La composition de confiance vérifie la génération sélectionnée avant et après
  l'attestation. Un rollback retire l'accès à cette génération, y compris pour
  la progression dans un lecteur déjà ouvert.
- Le passage à un guide suivant exige la confirmation de la fusion de #363 par
  le vérificateur de séquence existant. L'attestation du pilote reste distincte.
- Le premier diagnostic isolé Cawotte est exécutable sans pièce de licence externe. La qualification de conformité, la référence indépendante et la recette #362 restent à établir. Le checkpoint GitHub de #363 porte le SHA candidat et les preuves exécutées.

### Préparation du pilote Cawotte — opérateur et vérificateur indépendant

Le pilote certifiant reste `NOT_RUN`. Le premier diagnostic développeur utilise la [fiche française /24](https://ganymede-app.com/guides/24), en lecture seule, sans publication, activation ou écriture de progression. Il ne demande ni reçu de licence, ni certificat, ni référence déjà constituée. Sur un checkout au SHA candidat, avec Playwright et Chromium installés :

```powershell
$env:ATLAS_LIVE_CAWOTTE = "1"
try { py -3.13 -X utf8 -m unittest discover -v -s tests -p 'test_atlas_guide_live_cawotte_probe.py' }
finally { Remove-Item Env:ATLAS_LIVE_CAWOTTE -ErrorAction SilentlyContinue }
```

La découverte automatique exécute uniquement les contrats sur fixtures locales de ce module. Le diagnostic réseau reste une invocation manuelle, hors certification du socle.

Ne pas activer `ATLAS_CAWOTTE_VISUAL` dans un workflow qui diffuse des captures de contenu tiers ; le diagnostic de structure n'en a pas besoin. Conserver les comptages, le SHA et les anomalies techniques. Un PASS du diagnostic n'est pas une certification.

Pour la conformité complète, utiliser un seul export `dofus_cawotte`. La référence indépendante documente l'ordre, l'identité et le contenu de chaque fiche et action de la même version, séparément des exports Atlas. Les résumés historiques et la fiche anglaise /2205 ne sont pas la référence de /24.

1. L'autorité habilitée valide les preuves B4 du checkout candidat et remet
   les reçus de `tools.atlas_guide_sequence_gate`. Chaque reçu de `phase0`
   associe le nom du contrôle, `status: PASS`, `head_sha`,
   `source_sha` (64 zéros pour le socle commun) et `artifact_sha256`.
   Son vérificateur doit confirmer ce tuple et l'état de la décision, y
   compris pour `phase0.lazy_loading_regression`. Le plan du pilote porte
   `next_guide_id: dofus_cawotte` et une liste `completed` vide.
2. Après qualification et autorisation, placer les pages et médias reçus
   hors contrôle de version. Renseigner un manifeste de capture mono-guide
   (`complete_single_guide: true`, inventaire de pages, nombre de fiches
   vérifié par le relecteur et correspondances de médias). Dans un dossier
   dédié sous `artifacts/`, utiliser des sorties neuves à chaque tentative.

   ```powershell
   py -3.13 -X utf8 -m tools.atlas_guide_html_capture --manifest local/authorized-cawotte.json --inventory-only --output artifacts/cawotte/media-inventory.json
   py -3.13 -X utf8 -m tools.atlas_guide_html_capture --manifest local/authorized-cawotte.json --verify-entities --output artifacts/cawotte/source.json
   py -3.13 -X utf8 -m tools.atlas_guide_conformity --reference local/cawotte-independent.json --before local/cawotte-atlas-before.json --after local/cawotte-atlas-after.json --output-dir artifacts/cawotte/conformity
   ```

   Conserver `before.json`, `after.json` et `before_after.json` dans le même
   dossier de conformité avec les empreintes des entrées. Le diagnostic de structure ci-dessus peut précéder cette étape ; ne pas le confondre avec le staging attesté.
3. L'hôte indépendant utilise le même vérificateur pour
   `current.source_rights` et `current.independent_reference`. Le pipeline
   lie la décision au SHA Git et à l'empreinte JSON canonique de la source.
   Le témoin reçoit comme empreinte d'artefact celle de la source pour les
   droits et celle de la référence pour la comparaison indépendante.
   L'hôte appelle `stage_checked_candidate` avec le plan, les quatre
   documents et la sélection CAS observée, puis consulte le candidat avec
   `preview_staged_guide` ou `preview_staged_step`. Il conserve le reçu
   de staging, le SHA de la génération et le rapport de conformité.
4. Suivre [la recette Windows/DOFUS #362](https://github.com/r9327/Dof-Atlas/issues/362).
   Pour chaque fiche et action, relever l'identifiant source, l'ordre,
   le rendu et le résultat métier avec preuve autorisée. Vérifier les
   préparatifs, les récompenses, les conditions, la reprise, la copie exacte
   de `/travel x,y` sans envoi et l'isolation de deux identités
   `character:<id_dofus>`. Consigner les versions, l'opérateur, la date,
   les SHA et les anomalies. En cas d'écart, corriger la cause et produire de
   nouveaux exports, revalider les impacts et contrôler de nouveau le
   rapport complet du même pilote.
5. Pour la livraison, le reçu final indépendant lie guide, SHA du paquet,
   SHA source, HEAD et référence de certificat. Le propriétaire de confiance
   fournit le registre épinglé, son empreinte par un canal indépendant et
   le témoin révocable. Après préparation et installation transactionnelles,
   `open_selected_guide_package` vérifie la génération et
   `encyclopedia_arguments` fournit les raccords du lecteur existant.
   Après une erreur d'E/S, repartir de la sélection vérifiée. Après un arrêt
   brutal avec verrou ou génération incomplets, conserver le magasin intact
   pour diagnostic. Avec l'autorité, repartir d'un magasin dédié neuf à
   partir du paquet attesté et vérifier sa sélection avant raccordement.
   Les données de progression restent hors de ce magasin.

Pour le diagnostic isolé, aucune pièce administrative externe n'est attendue. Pour la conformité complète, les reçus B4 vérifiables et la référence exhaustive indépendante restent nécessaires ; le certificat et la recette du pilote sont produits après exécution. Le staging attesté et la publication de contenu conservent leurs contrôles de droits et de confiance, distincts de la livraison du code.

Les fixtures pré-pilote couvrent la conservation des sous-titres internes,
le refus des contrôles HTML et des numérotations que le lecteur ne sait pas
représenter, la copie des coordonnées colorées et le rejet d'un registre
épinglé dont l'entrée ne correspond pas à la génération installée. Une
source autorisée qui contient une structure refusée reste bloquée jusqu'à
sa prise en charge fidèle dans le même lecteur.

### Preuves historiques
- HEAD de développement `9069b7efc3c55a169d346f113e59981ee8d5d43f`, main `c14b0406e2243079768ed57c050a83b83869c5ff` : 473 commits devant, 0 derrière, 81 fichiers, mergeable mais Draft. Recalculer au démarrage/reprise ; si main bouge, vérifier les chevauchements et intégrer sans force-push ni réécriture, seulement quand nécessaire.
- Rapport machine existant à `54eb217b398eecf70c536639506cdccecb135fb0` : 15 DONE techniques, GIMP-016/019 PENDING, GIMP-007/017 DEFERRED vers #362. **Rapport historique, non qualifié au nouveau HEAD.** Revalider la portée des preuves affectées, ne pas promouvoir les statuts ni déplacer le SHA sans preuve. 15/19 ne vaut pas avancement du développement à 79 % ni 15 guides certifiés.
- Phase 0 [46486085629](https://github.com/r9327/Dof-Atlas/actions/runs/46486085629) SUCCESS (stdlib Linux, Qt Windows synthétique) ; [Focused Windows](https://github.com/r9327/Dof-Atlas/actions/runs/46486085861), [Qt shell screenshot](https://github.com/r9327/Dof-Atlas/actions/runs/46486085739), [Scoped feedback](https://github.com/r9327/Dof-Atlas/actions/runs/46486085712) et [Targeted contracts](https://github.com/r9327/Dof-Atlas/actions/runs/46486085662) SUCCESS au HEAD de développement ci-dessus. Delivery Guard [46486085796](https://github.com/r9327/Dof-Atlas/actions/runs/46486085796) régression SUCCESS, contrat SKIPPED ; [Phase Certification](https://github.com/r9327/Dof-Atlas/actions/runs/46486086186) SKIPPED. Aucune certification native ou finale.
- Les derniers commits couvrent déjà parsing mono-guide, parité, provenance/transaction/rollback, classification, liens DofusDB, notes de préparation, garde de validation, chargement/libération au retour catalogue (67b42817), récompenses et progression différées. Ne pas refaire ces chantiers sans défaut ou manque de preuve concret. Le registre de production et l'autorité indépendante restent à qualifier ; le diagnostic Cawotte public antérieur n'est ni autorisation ni pilote. 0 guide réel certifié par ce pipeline.

### Cinq blocs autonomes — ordre de livraison
| Bloc | Priorité / exigences existantes | Travail restant et condition de sortie |
| --- | --- | --- |
| B1 — Extraction, entités, fidélité | P0 ; 001/003/005/008/009/013/016 | Reprendre le lot entités et classement au HEAD réel, pas une réécriture : type+ID, liens/métadonnées puis nom exact unique, boss confirmé par référentiel, homonymes et IDs non résolus fail-closed. Préparation/items/kamas/quantités sans double comptage, prérequis réels, récompenses, actions/PNJ/combats/objets en cours de route. Conserver texte, ordre, choix et notes ; ne pas déplacer des actions vers des panneaux statiques ni inventer de quantité. Vérifier les cas FR/EN, checklist mixte, notes optionnelles et liens réels via fixtures ; compléter seulement les trous d'extraction/projection/comparaison prouvés. Sortie : tests ciblés positifs/négatifs, couverture de capacité 95/7705 synthétique, inventaire exhaustif et zéro anomalie bloquante connue dans le périmètre synthétique. |
| B2 — Lecteur universel et coordonnées | P0 ; 012/013/014/015/016/019 | Supprimer le calculateur Zaap propre aux Guides et ses raccords. Un clic sur une coordonnée valide copie exactement `/travel x,y`, les coordonnées invalides sont refusées et le lecteur ne déclenche aucune commande ou macro. Vérifier avec Graphify et les consommateurs que l'ordre des étapes, Organizer, la carte et les favoris gardent leurs fonctionnalités. Qualifier les interactions affectées du lecteur partagé et la parité des deux guides optimisés selon #362. |
| B3 — Chaîne de confiance et livraison | P0 ; 002/004/005/006/008/009/010/011/014/015/016/018 | Compléter les lacunes démontrées du pipeline de confiance, du registre révocable et des validations métier. Exercer sur fixtures la chaîne candidat → publication transactionnelle inactive → lecture autorisée, l'intégrité, le rollback, la reprise, le refus des attestations fausses ou périmées et la révocation. Vérifier les identités stables et l'isolation par `character:<id_dofus>`, le catalogue de métadonnées, le chargement d'une seule route au clic et sa libération au retour à l'accueil. La référence et les preuves techniques indépendantes restent nécessaires à la conformité B5. Les contrôles de droits et l'autorité de production ne bloquent pas le diagnostic isolé ni la livraison du code sans publication de contenu. |
| B4 — Qualification du socle | P0 ; 001–019 selon preuves applicables, 016/019 bloquants | Qualifier le socle une fois par version sur fixtures, avec Qt Windows, parité des guides optimisés, témoin `phase0.lazy_loading_regression`, Doctor et Graphify selon les règles du dépôt. Relier au SHA livré les preuves réutilisées si identité, dépendances, règles, environnement et portée sont vérifiés. Requalifier les composants et consommateurs affectés. Réutiliser les audits de commits vérifiables et compléter les lacunes selon les règles du dépôt, puis auditer le diff intégré avec `main` et les zones à risque, merges compris. |
| B5 — Pilote unique | Après fusion de #363 et avec référence indépendante ; 007/017 et 002/004/010 | Certifier Cawotte avec une source autorisée, une référence indépendante, un rapport complet AVANT/APRÈS/delta et une recette Windows/DOFUS exhaustive et indépendante. Dokoko est le seul repli si Cawotte est réellement inaccessible. Si un écart subsiste, corriger sa cause, requalifier les impacts et contrôler le rapport complet du même pilote. La certification du pilote est obligatoire avant son activation et avant le guide suivant. |

Après B1–B4, terminer l’audit final et le rapport Delivery Guard au SHA exact,
passer Ready et exécuter la certification FULL finale sur ce SHA. Corriger tout
échec requis avant de fusionner le socle. Après fusion, exécuter B5 pour Cawotte
selon #362. Le verrou GIMP-018 s’applique au passage au guide suivant dans #451.
Les campagnes RAM/latence relèvent de #367/#366.

### Mode de développement autonome intensif
- Réutiliser AGENTS.md, AI_ENTRYPOINT.md, DEVELOPMENT_GUARDRAILS, Doctor, Graphify, scopes et ai_context handoff ; #438 porte la continuité globale et #437 la détection de dérive, ne pas dupliquer ces règles/outils ni bloquer le travail indépendant de #363 sur leur fusion. À chaque reprise : HEAD/base/état de travail/run, carte active et fichiers/owners ; lire uniquement le contexte du bloc. Plan Doctor ciblé et Graphify exact-SHA si structurel, résoudre REVIEW/BLOCKED sans contourner les règles.
- Enchaîner les micro-lots cohérents au sein du bloc, lectures groupées et parallélisées, modifications/tests/corrections/commits par résultat. Pas de GO intermédiaire, micro-commit cosmétique, réaudit global injustifié ou reprise de code déjà validé. Viser de longues sessions utiles (20–40 min si hôte compatible, sans garantie). Véritables tâches parallèles uniquement avec checkout/agents disponibles et périmètres disjoints ; un intégrateur contrôle le HEAD et la composition.
- Draft : tests locaux ciblés et routes à la demande autorisées, lire les jobs/artefacts exact-SHA réellement nécessaires ; regroupement des pushes cohérents, pas de FULL ni campagne benchmark par micro-lot. En attente CI, avancer les tâches indépendantes sans déplacer un SHA sous certification ; pas de polling inutile. Les workflows automatiques existants restent en place, pas de désactivation des gardes. Après changement, invalider seulement les preuves impactées, mais ne pas rebaptiser un ancien PASS en preuve exact-SHA.
- Checkpoint court dans la description active de #363 ou le handoff existant : bloc/sous-lot, HEAD/base, IDs, fait/restant, fichiers/owners, tests PASS/FAIL/NOT_RUN et liens, décisions, run ID, blocage et prochaine action exécutable. Pas d'empilement de longs bilans ; remplacer le checkpoint actif, historique des commits et journal conservés. Reprendre directement le même bloc au prochain tour si limite hôte, pas de promesse d'arrière-plan. Retour utilisateur seulement à fin du périmètre ou véritable blocage/limite/approbation nécessaire ; distinguer 100 % code, validation technique et certification.
- Cibles de méthode : zéro GO intermédiaire, doublon, réanalyse injustifiée ou FULL inutile ; 100 % des micro-lots livrés avec checkpoint et preuve ; reprise <2 min et >70 % du temps actif consacré au dev si mesurables. Mesurer sur deux tâches réelles distinctes sans inventer des temps ; améliorer les outils généraux dans leurs propriétaires (#367/#438), pas de nouveau gate Ganymède.

### Checkpoint de développement B1–B4

- **Reprise du 3 décembre.** Le contrôle strict des prérequis inspecte aussi les
  entrées des listes de tâches. Une alternative FR/EN non représentable bloque
  l'export et reste lisible dans l'aperçu. Le publieur récupère d'une première
  écriture interrompue avec erreur d'E/S, puis permet une nouvelle installation.
- **GIMP-019.** Les essais historiques de déplacement ne font plus partie de
  la qualification. La recette active porte sur la copie des coordonnées,
  le retrait du calculateur Guides et la non-régression des consommateurs.
  [Recette #362](https://github.com/r9327/Dof-Atlas/issues/362).
- **Pilote.** L'entrée Cawotte publique ouvre toujours le parcours historique
  partiel. Le parcours historique de 64 étapes n'atteste pas les objectifs.
  Pour passer à B5, obtenir la qualification Phase 0 et les preuves
  indépendantes de droits, de référence et d'autorité de production. Le
  miroir App reçoit le guide via l'export Windows du SHA DEV fusionné et
  certifié.

- **B1.** Le convertisseur conserve les alternatives FR/EN en aperçu et refuse
  les expressions conditionnelles non représentables dans un export qualifié.
- **B2/B4.** Le catalogue Cawotte reste au niveau métadonnées en Phase 0. La preuve
  visuelle Qt utilise des fiches fictives. Le diagnostic réseau Cawotte a un
  déclenchement manuel, réservé au pilote autorisé après qualification.
- **B3.** Le publieur restaure une sélection devenue illisible après écriture,
  puis vérifie la restauration avant de retirer la génération de la tentative.
- **B4.** Le routage CI reconnaît exactement `tests/helpers.py` pour ses
  consommateurs Guides, UI, Craft et données. Les fichiers inconnus
  continuent de bloquer la qualification modulaire.
- **B2/B4.** La découverte locale globale a révélé une régression du mode
  compact du Guide Ultime et une catégorie Succès absente de la galerie.
  Le lecteur reprend la politique compacte de `main`, la galerie reprend
  les rôles et portraits communs et les tests vérifient la copie sans
  dispatch, le regroupement des positions et la libération synchrone.
- **B1/B2/B3 — reprise après intégration du socle IA #448.** Merge
  `c14e00c7f` de main `ed937175f`, 89 chemins Guides conservés.
  `69072a874` corrige les conditions FR/EN dans les liens ordinaires,
  y compris les liens adjacents coalescés. `ef6a4fe90` rattache exactement
  le modèle Guide au scope et à ses domaines de consommateurs, sans
  assouplissement de gate. `44c8f7522` compte exclusivement les identités
  actuelles du registre épinglé, refuse les inventaires incohérents, préserve
  les anciennes sauvegardes et invalide le catalogue même à nombre de fiches
  constant. Les résumés anciens affichent une progression inconnue.
  Plans Doctor distants READY et fraîcheur vérifiée :
  [B1](https://github.com/r9327/Dof-Atlas/actions/runs/47110480395),
  [B2](https://github.com/r9327/Dof-Atlas/actions/runs/47113362572).
  Au SHA code `44c8f7522`, [Phase 0 Linux/Qt](https://github.com/r9327/Dof-Atlas/actions/runs/47114002241)
  PASS (426 cas Linux dont un skip, 355 tests Qt Windows), dont trois nouveaux
  tests de registre/progression et le scénario Qt d'invalidation.
  Le diagnostic doctor-lot [47111532264](https://github.com/r9327/Dof-Atlas/actions/runs/47111532264)
  reste BLOCKED par le périmètre autorisé du résolveur de base ; ne pas le
  transformer en PASS de check/validate. Aucun FULL ni certification finale.
- GIMP-016 et GIMP-019 restent PENDING. Le pilote attend la qualification,
  les droits et une référence indépendante. GIMP-007 et GIMP-017 exigent
  la recette du pilote avant fusion. Condition historique désormais remplacée par
  la décision #361 du
  4 décembre. Les essais synthétiques portent sur des données fictives.

---

## Historique technique et contrats de conformité

Les sections suivantes conservent les détails techniques et preuves à leurs SHA historiques. Le plan actif ci-dessus gouverne la priorité et les tâches restantes.

## Scope

tools.atlas_guide_conformity compares an independently collected, authorized guide reference
with two successive Atlas representations. Offline, read-only and no Qt/runtime imports.
It reports missing and extra guides/steps/actions/fields, mismatched values or types,
order changes and duplicated stable IDs. Each discrepancy carries guide/step/action IDs,
field path, expected/actual values, source evidence reference and proposed correction.

The CLI writes before.json, after.json and before_after.json, with resolved, persistent
and introduced differences. A blocked comparison exits 1.

An exact JSON comparison is never gameplay or author-rights certification:
all reports explicitly contain certified=false.

## Data contract

Reference and Atlas snapshots contain a guides array. Stable identifiers are
guide_id, source_step_id and action_id. The reference also declares
reference_verified=true, rights_verified=true and complete=true. These flags
are input claims, NOT independent evidence; validate underlying permissions
and source parity separately. Evidence refs should identify source material
the user is authorized to consult. Do not publish protected source text in logs.

## Reproducible commands (full repository checkout)

    py -3.13 -m unittest tests.test_atlas_guide_conformity -v
    py -3.13 -m tools.atlas_guide_conformity --reference reference_authorized.json --before before_atlas.json --after after_atlas.json --output-dir artifacts/guide_conformity

## Historical validation snapshot

**Completed, synthetic-only evidence on previous exact HEAD
`400c80152917e31be5ee11e0146e1ea36183cf0f`:**

- Phase 0 stdlib Linux and Qt Windows: [run #43023319786](https://github.com/r9327/Dof-Atlas/actions/runs/43023319786), PASS.
- Doctor visual Windows campaign: [run #43023319897](https://github.com/r9327/Dof-Atlas/actions/runs/43023319897), PASS.
- Existing Graphify/Doctor bridge: [run #43023311623](https://github.com/r9327/Dof-Atlas/actions/runs/43023311623), PASS.
- Every subsequent source commit requires its own exact-SHA tests. A PASS
  on an earlier HEAD is **not** automatically a PASS on a later HEAD.

**Recorded as NOT_CERTIFIED / NOT_RUN at that SHA:**

- Rights-cleared real-source extraction, independent verification and complete
  95-guide inventory; no authorized real source has been processed.
- Protected publication/activation with complete install, rollback and
  integrity evidence, beyond synthetic staging.
- Full Windows/DOFUS Unity gameplay, real characters and performance/
  memory measurements; preservation of the two optimized guide routes.
- Independent manual comparison of the single future Cawotte pilot, and only
  then guide-by-guide certification. All GIMP criteria require honest evidence.

The library CLI and 95/7705 fixtures exercise the **tool contract** only.
The GitHub Delivery Guard remains blocking while GIMP criteria are PENDING.

## GIMP-011 — protocole documentaire reproductible

Cette section est le registre documentaire de GIMP-011. Elle ne transforme
aucune preuve synthétique en certificat de guide réel. Toutes les commandes
doivent partir d'un checkout complet et propre du **même SHA exact** :

    git rev-parse HEAD
    py -3.13 -X utf8 -m unittest -v tests.test_atlas_guide_conformity tests.test_atlas_guide_importer_preview tests.test_atlas_guide_pipeline tests.test_atlas_guide_package_publisher
    py -3.13 -X utf8 -m tools.atlas_doctor graph --rebuild --json
    py -3.13 -X utf8 -m tools.atlas_doctor agent check tools/atlas_guide_conformity.py tools/atlas_guide_pipeline.py tools/atlas_guide_package_publisher.py --base-ref <base-sha> --run-tests --json
    py -3.13 -X utf8 -m tools.atlas_doctor agent validate tools/atlas_guide_conformity.py tools/atlas_guide_pipeline.py tools/atlas_guide_package_publisher.py --base-ref <base-sha> --json
    py -3.13 -X utf8 -m tools.atlas_guide_conformity --reference reference_authorized.json --before before_atlas.json --after after_atlas.json --output-dir artifacts/guide_conformity/<guide-id>-<head-sha>

`<base-sha>`, `<guide-id>` et `<head-sha>` doivent être remplacés par les
valeurs réellement contrôlées. Un dossier de rapports neuf est obligatoire.
Rassembler dans un rapport logique par guide l'inventaire exhaustif,
`before.json`, `after.json`, `before_after.json` et les empreintes des entrées.
Lier les preuves du socle au SHA livré, avec les sorties Doctor/Graphify et
les liens CI pertinents. Toute preuve réutilisée indique son SHA d'origine
et les éléments vérifiés qui établissent qu'elle couvre encore le composant.

### Matrice des preuves obligatoires

| Preuve | Producteur indépendant ou commande | Seuil d'acceptation | État tant qu'elle manque |
|---|---|---|---|
| Droits de la source | Autorité autorisée, distincte de l'export Atlas | reçu valide lié au SHA source | `NOT_CERTIFIED` |
| Référence indépendante | Collecteur/vérificateur distinct de l'importeur | inventaire complet, reçu valide, identité distincte | `NOT_CERTIFIED` |
| AVANT/APRÈS/delta | `tools.atlas_guide_conformity` | statut PASS et zéro anomalie | `BLOCKED` |
| Projection lecteur commun | adaptateur canonique + tests ciblés | aucune action perdue, dupliquée ou réordonnée | `BLOCKED` |
| Code et architecture | Doctor + Graphify au SHA exact | PASS sans blocker, graphe de provenance exact | `NOT_RUN` ou `BLOCKED` |
| UI Qt synthétique | CI Windows et témoin `phase0.windows_qt` | preuve liée à la qualification du socle au SHA livré | `NOT_RUN` |
| Windows/DOFUS réel | opérateur humain selon #362 | recette entière signée sur le pilote | `NOT_RUN` |
| Certificat final | hôte de confiance indépendant | source, code, règles, runtime et guide liés aux SHA exacts | `NOT_CERTIFIED` |

Le seuil du comparateur est strict : `after.issue_count == 0`, aucune entrée
dans `persistent` ou `introduced`, inventaires complets et compteurs strictement
égaux. `resolved` peut conserver la trace des anomalies corrigées entre AVANT
et APRÈS, mais ne dispense jamais de vérifier que l'état APRÈS est entièrement
vert. Toute anomalie `MISSING_*`, `EXTRA_*`, `VALUE_MISMATCH`,
`TYPE_MISMATCH`, `DUPLICATE`, `AMBIGUOUS` ou `UNVERIFIABLE` est bloquante.
Un test non exécuté, un skip, une preuve périmée ou un rollback incomplet vaut
également `BLOCKED`, jamais PASS.

### Exemples de diffs réellement émis par le comparateur

Les exemples suivants proviennent des fixtures fictives de
`tests.test_atlas_guide_conformity`; ils montrent le format réel sans exposer
de contenu Ganymède. La suppression d'une branche produit notamment :

    MISSING_GUIDE  .guides[2220]
    MISSING_STEP   .guides[2220].steps[one]
    MISSING_ACTION .guides[2220].steps[one].actions[fight]

Une coordonnée modifiée ou incomplète produit notamment :

    VALUE_MISMATCH .guides[2219].steps[B].actions[move].coordinates[0]
    MISSING_FIELD  .guides[2219].steps[B].actions[move].coordinates[1]
    VALUE_MISMATCH .guides[2219].steps[B].actions[move].coordinates.length

Ces lignes sont des exemples de diagnostic, pas des faits DOFUS ni des preuves
sur Cawotte. Les rapports JSON complets conservent aussi les valeurs attendue
et observée, l'identité stable, `evidence_ref` et la correction proposée.

### Confidentialité et limites de l'automatisation

Les exports autorisés et références indépendantes restent hors Git, hors logs
publics et hors captures. Les rapports partagés ne doivent contenir que les
identifiants bornés, compteurs, empreintes, codes d'anomalie et références de
preuve nécessaires ; supprimer les textes protégés, URLs privées, jetons,
identités de compte et données de personnage. Une empreinte prouve seulement
l'identité d'octets, jamais les droits, l'indépendance ou l'exactitude métier.

Les tests automatiques prouvent le comportement du code sur leurs entrées. Ils
ne prouvent ni l'autorisation de la source, ni l'exhaustivité réelle des 95
guides, ni la fidélité visuelle, les clics dans DOFUS, la progression d'un vrai
personnage, les performances Windows, le rollback d'une installation réelle
ou l'indépendance du certificateur. La recette humaine Windows/DOFUS reste
séparée dans l'issue #362, conformément à GIMP-007 ; son report explicite est
suivi dans cette issue et ne peut pas être remplacé par cette documentation.


## Création structurée et utilisation commune (PR #363)

**IMPORTANT — PHASE 0 : NE PAS EXÉCUTER LES COMMANDES CI-DESSOUS SUR DES
GUIDES RÉELS.** Elles décrivent la future interface de développement,
pas une autorisation d'extraire Cawotte ou les 95 guides. Avant la
qualification intégrale de tous les outils/classes UI, exécuter uniquement
les tests sur fixtures fictives. Le seul point d'entrée d'orchestration
contrôlé est `tools.atlas_guide_pipeline` et son CLI refuse toute
opération réelle en l'absence d'attestation de confiance.


La création hors ligne se fait avec `tools.atlas_guide_importer` :
une seule source JSON v1 autorisée, `guides` ordonnés, IDs stables
`guide_id` / `source_step_id` / `action_id`, `rights_verified`,
`reference_verified`, `complete`. **Les drapeaux déclarent un état,
ils ne constituent jamais une preuve indépendante de droits ou de fidélité.**

    py -3.13 -m tools.atlas_guide_importer --source authorized_export.json
    py -3.13 -m tools.atlas_guide_importer --source authorized_export.json --output artifacts/guide_preview/preview.json

Le mode complet exige exactement **95 guides et 7 705 étapes**.
`--partial` est disponible uniquement pour des lots explicitement incomplets,
sans possibilité de les qualifier de complets/certifiés. L'outil refuse
un fichier de sortie déjà présent, ne touche ni `data/` ni les sauvegardes,
n'installe aucune route et ne scrappe aucune source tierce.

L'adaptateur `guide_shared_route_contract.project_authorized_guide` forme
les cartes compatibles avec `SharedGuideManualCard` existant dans `main` :
IDs stables, positions au format `[x,y]` cliquables, objets/quantités,
PNJ/choix et combats structurés conservés. La **visualisation réellement
branchée à l'application et ses validations par personnage restent à faire**.

Commandes de test ciblé :

    py -3.13 -m unittest tests.test_atlas_guide_importer_preview tests.test_guide_shared_route_contract tests.test_atlas_guide_conformity -v

L'extracteur de source réelle autorisée, la publication live certifiée et
la recette Windows/DOFUS ne sont pas terminés. Les preuves Graphify et
CI citées plus haut portent uniquement sur la qualification synthétique ;
**tous les guides restent NOT_CERTIFIED**.

## Ordre obligatoire de livraison — zéro guide réel avant qualification

**Décision du 30/11/2026 — séparation fonctionnelle / performance.**
Le gate de séquençage exige `phase0.lazy_loading_regression` attesté au SHA
exact : catalogue sans hydratation des routes, chargement d'une seule route
au clic, libération au retour Home. Les tests existants de
`tests/test_guide_imported_manual_runtime_ui.py` et
`tests/test_guide_trusted_source_package.py` couvrent ces invariants.
L'artefact Windows de la Phase 0 liste les cas fonctionnels réussis dans
`windows.json`, sous `lazy_loading_regression`. Un cas requis absent ou ignoré
fait échouer ce contrôle. L'hôte indépendant vérifie l'artefact et son SHA
candidat avant d'attester le reçu du gate.
Les mesures de RAM, latence, quantiles et budgets sont transférées à
#367 / #366 et restent non certifiées par #363. Une ancienne preuve
`memory_benchmark` ne remplace jamais le nouveau témoin.
La qualification du socle couvre Doctor, Graphify et Qt sur Windows selon
la portée affectée. `phase0.windows_qt` atteste les essais Qt sur fixtures.
La provenance et la recette Windows/DOFUS indépendante restent propres au
pilote, puis aux guides de #451.

**Phase 0 (en cours) : architecture et outils uniquement.** À ce stade,
AUCUNE route réelle n'est extraite, prévisualisée, importée, publiée ni certifiée.
Les fixtures entièrement synthétiques sont permises pour les tests. La mise en
place de scripts capables de traiter les 95/7705 ne donne aucune permission
de les exécuter sur des guides réels maintenant.

Avant de traiter le premier guide réel, qualifier **le socle partagé** :
lecteur et cartes `SharedGuideManualView/Card` existants, en-tête commun,
navigation, couleurs et clics NPC/objets/positions, copie `/travel`,
préparation/combats, progression et validation par personnage, adaptateur,
outils de création/import, comparaison et certification, publi­eur atomique,
non-régression des deux grands guides, chargement différé et Qt sur Windows.
Doctor et Graphify doivent fournir des preuves **au SHA exact** ; un
`NOT_RUN` ou une fonctionnalité uniquement documentée ne vaut pas `PASS`.
Tous les critères GIMP-001…016 concernés restent bloquants.

**Phase 1 — pilote unique après qualification et fusion du socle.** Choisir
`Dofus Cawotte` ; ne choisir `Dokoko` qu'en cas d'indisponibilité
de référence Cawotte (pas pour masquer une anomalie). Obtenir une référence
Ganymède **autorisée et indépendante de l'export Atlas**. Construire ce seul
guide de bout en bout, passer les outils de certification, puis réaliser
une **contre-comparaison manuelle indépendante** Atlas vs référence,
étape par étape et action par action : textes/ordre/positions/quantités/PNJ,
choix/dialogues, objets, prérequis, combats, liens, classes UI,
copie `/travel`, progression, persistance et validation sous Windows/DOFUS.

**Phase 2 — Correction sur le même pilote.** Corriger la cause de chaque
écart, exécuter les contrôles affectés ou encore en attente, puis vérifier
le rapport complet du même pilote. La certification exige des preuves
indépendantes concordantes et une recette Windows/DOFUS complète.

**Phase 3 — Les 94 autres guides dans #451 après fusion.** Traiter un guide
à la fois. Chaque guide exige une comparaison exhaustive, une vérification
métier indépendante, des contrôles Windows/DOFUS ciblés sur ses règles et
interactions, et son rapport AVANT/APRÈS/delta lié aux SHA du code et des
sources. Réutiliser les preuves du socle dont la portée et l'identité sont
vérifiées. Attendre la certification du guide courant avant de commencer
le suivant. [Suivi #451](https://github.com/r9327/Dof-Atlas/issues/451).

Le protocole et les critères GIMP-016…018 sont conservés dans
l'issue #361 ; la recette Windows et le pilote sont détaillés
dans #362. Cette documentation ne constitue **aucune certification**.


## Un seul point de contrôle et verrou de séquence (GIMP-016…018)

Le point d'entrée de contrôle est `tools.atlas_guide_pipeline` :
ce module assemble le gate séquentiel, le prévisualisateur de création,
la comparaison indépendante avant/après et le stockage **non activé**
du candidat. Il **ne lit aucune route réelle au stade actuel**.

Commande de diagnostic **métadonnées seulement** (ne prépare jamais un guide) :

    py -3.13 -m tools.atlas_guide_pipeline --plan evidence_plan.json --head-sha <git-sha-40>

Le `plan` ne contient **que** des identifiants de guide et des reçus
de preuve, jamais le texte des quêtes. Sans vérificateur externe de
preuves fourni par un hôte de certification autorisé, la commande
échoue **systématiquement en BLOCKED**, même si le JSON indique PASS.
Aucun `--force`, `--trust`, `--apply` ou `--skip-checks` n'est disponible.
La fonction Python `stage_checked_candidate` n'est pas une commande
CLI : elle exige le vérificateur d'attestations indépendant et un
alignement des quatre représentations (source autorisée, référence
indépendante, Atlas avant et après), exactement **un** guide et zéro
écart après comparaison. Elle ne crée qu'un *candidat* immutable
sans activation de route ni modification de la progression.

`tools.atlas_guide_sequence_gate.assess_next` est le seul propriétaire
de la règle chronologique : qualification du socle et des outils d'abord,
puis **Cawotte seul** comme pilote (Dokoko uniquement si
l'indisponibilité de Cawotte est elle-même attestée). Après certification
intégrale du premier guide, l'autre candidat pilote redevient un guide ordinaire
non traité ; aucun doublon ni remplacement d'un pilote en échec n'est autorisé.
Pour chaque guide suivant, chaque preuve du précédent doit être **PASS et vérifiée
indépendamment** au SHA source+code exact, avec couverture positive
des étapes et actions et aucune anomalie bloquante ou non vérifiée.
Le verrou exige en plus `certification_status=CERTIFIED`, un reçu
`independent_final_certificate` vérifié par l'hôte de confiance et
l'égalité stricte `certified_steps == total_steps > 0` et
`certified_actions == total_actions > 0`. Une signature/attestation
indépendante absente interdit toute étape suivante.
Le retour `ELIGIBLE_FOR_INDEPENDENT_REVIEW` **n'est PAS un certificat**.
Une preuve manquante, un SHA périmé, une chaîne interrompue ou un
vérificateur indisponible retourne BLOCKED. Un guide ne peut être
certifié par le certificateur lui-même.

Commandes de tests uniquement sur **fixtures intégralement fictives** :

    py -3.13 -m unittest tests.test_atlas_guide_sequence_gate tests.test_atlas_guide_pipeline -v

Le `verifier` factice injecté dans les tests n'est pas un système
de confiance de production. Aucun export Ganymède réel, aucune fiche
Cawotte réelle, aucune donnée de guide réelle n'a été utilisée.
**Ne pas déclencher le pilote** tant que Graphify, Doctor,
l'architecture UI et les outils ne sont pas réellement qualifiés.
L'activation en production, la certification indépendante et la
vérification Windows/DOFUS restent des étapes futures obligatoires.

## Correctifs de sûreté du comparateur et du stockage candidat

Le comparateur n'ignore plus les `source_url` et champs métier/média
au niveau des actions, et vérifie désormais les champs racine du schéma,
les champs supplémentaires, ainsi que le **type** des identifiants.
Seul `evidence_ref` est exclu du rendu fonctionnel ; sa présence
dans la source n'établit pas à elle seule une vérification indépendante.

Le CLI de conformité exige un **dossier de rapports neuf**, hors des
répertoires de données et sauvegardes, sans lien symbolique. Il refuse
d'écraser un précédent `before.json`, `after.json` ou
`before_after.json`. Réexécuter un audit dans un **autre** dossier.

Le pipeline exige **deux attestations de source distinctes**,
`current.source_rights` et `current.independent_reference`,
sur les hachages réels des deux JSON et le SHA du code. Leur validité
doit être contrôlée par un hôte de confiance ; deux copies identiques
ne sont **pas** une preuve d'indépendance. Sans ce vérificateur,
le staging reste bloqué. Le callback fictif dans les tests ne
vaut jamais preuve réelle.

Le magasin de candidats est **hors runtime et jamais activant** :
chaque génération est créée via fichier temporaire synchronisé puis
renommage atomique, avec couverture `guide_count/step_count/action_count`
vérifiée et refus des liens symboliques pointant hors du stockage.
Le choix d'une génération utilise le contrôle compare-and-swap,
la reprise et le rollback de *candidats seulement*, jamais les
progressions de personnages.

Ces modifications sont du **code présent mais NON_VALIDÉ** tant que
l'exécution des tests sur un checkout du SHA courant n'est pas attestée.
Elles ne permettent en aucun cas de passer à la phase pilote.


### Conservation intégrale des données dans les cartes UI

Avant de stocker un candidat, le contrôleur vérifie également que
**chaque action source** figure **une seule fois et dans le même ordre**
dans les sections du lecteur commun, qu'aucune ligne rendue ne manque
et qu'aucun texte/titre/identifiant n'a été substitué. Il recoupe les
positions `[x,y]` copiables, le type et la catégorie d'action
(combats et avertissements inclus), les noms d'objets nécessaires
aux liens de copie, leurs quantités dans le panneau de préparation,
les prérequis, les noms/IDs de quêtes et les métadonnées source.

Une divergence de projection est bloquante même lorsque la comparaison
des JSON source/Atlas est verte : **deux exports identiques ne prouvent
pas que l'UI affiche fidèlement toutes leurs actions**. Les tests de
mutation correspondants utilisent exclusivement des objets imaginaires.
La certification finale des couleurs/clics effectifs attend toujours
la vérification réelle du lecteur sous Windows/DOFUS.


### Inventaire exhaustif et reconstruction canonique (durcissement Phase 0)

Le rapport `compare` comporte maintenant les compteurs
`reference_full_guides/steps/actions` et
`atlas_full_guides/steps/actions`, calculés **sur les deux documents
complets**, et pas seulement dans les guides communs. Deux exports
identiques contenant une route sans étapes, une étape sans actions ou
un type d'action inexploitable ne peuvent plus produire de PASS.
Un guide manquant reste bloquant, mais ses étapes/actions restent
comptabilisées dans l'inventaire source complet.

Les cartes candidates doivent être exactement identiques à une
**reprojection fraîche depuis les étapes source** via l'unique adaptateur
`project_authorized_guide`. Cela bloque les faux drapeaux de
certification/renderer, l'index de page altéré, l'en-tête substitué,
les étapes omises et les champs invisibles ajoutés hors du schéma.
Le guide conserve désormais ses métadonnées d'origine **une fois par
route**, pas une copie complète par fiche.

Ces protections sont testées avec des fixtures fictives. Une
coïncidence de données ne constitue toujours pas une preuve
d'authenticité de la source ou de validation UI réelle ; les
attestations indépendantes, Doctor/Graphify et Windows restent
obligatoires, et aucun guide réel n'est traité en phase 0.

## Phase 0 — contrôle supplémentaire des références (3 novembre 2026)

- Le gate de séquence refuse les versions de schéma booléennes, identifiants
  de guide non canoniques et un prédécesseur fictif sur le premier parcours.
- Le magasin hors runtime valide les références compare-and-swap et rollback
  **avant toute création/écriture de répertoire**, et refuse une sélection
  symbolique pendante au lieu de l'interpréter comme `NONE`.
- Des tests synthétiques négatifs ciblent chacun de ces scénarios. Leur présence
  dans le dépôt ne constitue **pas** une exécution : Doctor, Graphify exact-SHA,
  tests Python, Windows/DOFUS et bench restent `NOT_RUN` tant qu'un vrai
  checkout vérifié ne les a pas exécutés. Aucun guide réel n'est préparé.

### Sorties hors runtime et schémas déclarés

Le dry-run de création refuse maintenant les destinations de prévisualisation
par lien symbolique (fichier ou dossier parent), même lorsque le chemin lié
n'existe pas encore. Les chemins `data` et `saves` restent exclus, et
aucune donnée ne passe en production par ce CLI.

Dans le comparateur, une version de schéma explicitement déclarée doit être
l'entier `1` ; deux exports également falsifiés avec `true`, `null`,
`"1"` ou `2` ne peuvent obtenir `PARITY_CHECK_PASS`. Une référence
historique qui n'a pas ce champ conserve sa compatibilité, mais cette
comparaison ne confère ni autorisation ni certificat. Tests ajoutés et
exécution au SHA exact encore à prouver.

## Exactitude des identifiants dans le comparateur

Les identifiants de guide, étape et action doivent être comparés sans trim ou
normalisation silencieuse. Deux exports qui contiennent tous les deux un ID
avec espaces de début/fin sont `UNVERIFIABLE` et non `PARITY_CHECK_PASS`.
Ces vérifications protègent le comparateur hors runtime ; elles ne prouvent
pas la conformité du lecteur Qt ni une certification de guide.

Le schéma des IDs reste celui de l'adaptateur canonique : caractères ASCII
alphanumériques suivis de caractères alphanumériques, points, tirets ou
soulignés, longueur maximale 120. Les IDs comportant espaces internes,
segments de chemin, Unicode hors contrat, booléens ou entiers négatifs
sont `UNVERIFIABLE`, même s'ils sont identiques dans les deux exports.

## Correctifs du comparateur — inventaire et faux PASS (3 novembre 2026)

- Lorsqu'un guide ou une étape disparaît entièrement, les rapports listent
  aussi leurs étapes et actions enfants. Une clé de collection `guides`,
  `steps` ou `actions` entièrement absente déclenche cet inventaire détaillé
  des pertes ou ajouts, sans masquer les compteurs de chaque export.
- Les champs et valeurs identiques ne suffisent pas à rendre valide une source
  inexploitable. Le comparateur indépendant refuse les types d'action inconnus,
  les déplacements sans coordonnées valides, les titres vides, les ressources
  ou monstres sans nom/quantité positive et les combats sans monstres.
- Les listes optionnelles `items: []` et `monsters: []` sont acceptées pour
  les actions qui ne les exigent pas, conformément à l'adaptateur existant.
  Une liste requise vide reste bloquante.
- Tests adversariaux synthétiques ajoutés ; ils ne constituent pas encore une
  preuve d'exécution sur le SHA final. Doctor, Graphify, Windows/DOFUS et la
  certification des guides restent indépendants et `NOT_RUN`.

### Compatibilité des routes affichées — preuve synthétique

Le comparateur vérifie aussi l'ordre des rubriques partagées
(`now → opportunity → keep → boss → before_leave`), l'antériorité de la
préparation et les listes typées de quêtes/prérequis. Deux exports identiques
avec un rang de rubrique inversé, une rubrique inconnue ou des identifiants
de quête non entiers sont **bloqués** avant leur présentation comme parité.

Le contrôle Draft utilise les tests des modules Guide (stdlib, sans Qt)
uniquement lorsque leurs chemins changent ; une réussite certifie leur
exécution à un SHA donné, **pas** un guide réel ou la conformité Windows.

### Diagnostic complet sans copies géantes de collections (3 novembre 2026)

- Une clé entière `guides`, `steps` ou `actions` absente/ajoutée
  reçoit une preuve racine bornée `{collection, count, sha256}` au lieu
  de dupliquer une énorme liste source dans un seul `MISSING_FIELD`.
  Chaque guide, étape et action reste signalé individuellement, avec son
  identité, ses champs utiles, son emplacement et la preuve référencée ;
  l'empreinte permet de vérifier la collection complète sans l'afficher
  une deuxième fois. Il ne s'agit ni d'un raccourci de couverture ni
  d'une autorisation/certification.
- Les IDs invalides conservent la vraie valeur brute dans `actual` ;
  deux contenus différents partageant le même ID provoquent à la fois
  `DUPLICATE` et `AMBIGUOUS`. Des doublons strictement identiques
  restent `DUPLICATE` et sont bloquants.
- Ces cas sont couverts par des tests synthétiques. Aucune donnée de
  guide réel, progression, route ou lecteur Windows n'est modifiée.

### Empreintes réservées (séquence de certification)

Un SHA tout à zéro n'est jamais une preuve valide de commit, de guide
certifié ni d'artefact. Les vérifications refusent cette sentinelle même
si une fonction témoin renvoie un booléen positif. La sentinelle interne
`source_sha=00…00` reste autorisée **uniquement comme contexte de preuve
de Phase 0** et de preuve d'indisponibilité Cawotte, où il n'existe
volontairement aucun export de guide réel. Cela ne certifie rien par soi-même.

### Reconnaissance stricte des collections de parcours (3 novembre 2026)

- Seuls `guides` à la racine, `steps` sous un guide identifié et
  `actions` sous une étape identifiée déclenchent la comparaison
  par ID/ordre. Des champs `steps`/`actions`/`guides` contenus dans
  des métadonnées, captures ou actions restent des **champs génériques
  à préserver** et ne sont pas interprétés comme de nouveaux parcours.
- Si une vraie collection de parcours change de type (liste remplacée
  par un objet, texte, etc.), un `TYPE_MISMATCH` demeure bloquant et
  le comparateur énumère aussi les guides/étapes/actions identifiables
  du côté resté valide. Les pertes ne sont pas masquées par l'erreur de type.
- Tests de non-régression fictifs ajoutés. Le schéma du lecteur Qt et
  les sauvegardes existantes ne sont pas modifiés.

### Contrôle des fichiers JSON entrants (3 novembre 2026)

- Les CLI indépendantes de comparaison AVANT/APRÈS et de prévisualisation
  rejettent maintenant les clés JSON dupliquées à **tous les niveaux**
  (`object_pairs_hook`), ainsi que `NaN`, `Infinity` et `-Infinity`.
  Une paire de clés `actions` conflictuelles n'est plus écrasée
  silencieusement par le parseur Python.
- Un export ambigu est refusé **avant** la création du dossier de
  rapports ou du fichier de prévisualisation (code de sortie 2).
- La lecture des JSON par des API Python recevant déjà des dictionnaires
  impose toujours au producteur de valider l'authenticité/provenance ;
  ces contrôles CLI ne constituent pas une certification ni une extraction.

### Rapport AVANT/APRÈS : conservation de la multiplicité

Les anomalies sont maintenant rapprochées par identité **et occurrence**.
Deux validations indépendantes peuvent diagnostiquer le même champ
avec le même code `UNVERIFIABLE` (ex. coordonnées malformées et absence
de position de déplacement vérifiée). L'ancien dictionnaire de
rapprochement écrasait une des observations ; le rapport
`before_after.json` conserve toutes les anomalies résolues,
persistantes ou introduites. Les compteurs sont testés contre
`compare(...).issue_count` avant et après, sans prétendre certifier
un guide ou une source.

### Vérification supplémentaire des flottants JSON

Le parseur Python accepte par défaut aussi des nombres JSON comme `1e9999`,
qu'il transforme en `inf` (sans déclencher le contrôle `parse_constant`).
Les deux CLI vérifient donc également `math.isfinite` pour chaque flottant
avec `parse_float`. Ce débordement est bloqué au même stade que les clés
dupliquées et `NaN`, sans écrire de sortie. Les tests utilisent uniquement
des nombres et des parcours fictifs.

### Découverte des outils par Doctor / catalogue IA — Phase 0

Les cinq moteurs `tools.atlas_guide_*` exposent désormais des
`TOOL_SPEC` statiques, lisibles par `tools.tool_catalog` sans import ni
exécution des moteurs. Leur rôle, coût, modes, périmètre `encyclopedia_guide`
et tests recommandés sont déclarés à la même source que le code.

- **Point d'entrée préféré :** `tools.atlas_guide_pipeline` pour l'avis
  de séquence en lecture seule via sa CLI. La fonction Python
  `stage_checked_candidate` reste réservée à un hôte de certification
  équipé d'un vérificateur de preuves indépendant.
- **Utilitaires spécialisés :** aperçu source, comparateur AVANT/APRÈS,
  interverrouillage séquentiel et magasin de candidats. La
  qualification `repo_mutation_explicit` des composants comportant une
  fonction d'écriture empêche de les traiter comme de simples
  diagnostics automatiques, même si leur CLI usuelle est plus restreinte.
  Le gate séquentiel seul est `read_only`.
- Une régression automatisée vérifie la reconnaissance par le parseur
  réel du catalogue et l'existence des tests déclarés. **La présence
  dans le catalogue n'est pas une preuve que Doctor exécute
  automatiquement ces fonctions**, ni une autorisation de publication,
  ni une validation Qt/Windows/DOFUS. L'intégration structurelle au lecteur
  reste soumise au Graphify du SHA exact et au cycle Doctor complet.

### Sélection du catalogue vérifiée avec un dépôt miniature

Un second test utilise l'API réelle `catalog(root)` et `select_tools()`
sur un arbre temporaire limité aux cinq outils. Il vérifie que le
point d'entrée `atlas_guide_pipeline` est préférentiel, que le verrou de
séquence en lecture seule est éligible à la découverte et que les deux
API d'écriture (pipeline et magasin) ne deviennent pas
`automation_ready` du seul fait de leur déclaration.
Ce test n'autorise aucune action d'écriture et ne parcourt pas tout le
dépôt à chaque exécution ciblée.

### Protection des API Python contre les nombres non JSON

Les CLI contrôlent déjà le JSON entrant. Les interfaces **Python**
`prepare_preview`, `compare`, `stage_checked_candidate` et
`publish_candidate` peuvent aussi recevoir directement des dictionnaires
fournis par un appelant, sans passer par le parseur CLI. Leurs points
de sérialisation canonique interdisent désormais `NaN`, `+/-Infinity`
et les objets non sérialisables avec `allow_nan=False`. L'importeur,
le pipeline et le magasin remontent leur erreur métier explicite ;
le comparateur échoue sans produire de faux `PARITY_CHECK_PASS`.
Aucun candidat ni fichier de rapports n'est écrit si ces frontières
de sérialisation échouent. Quatre tests de régression purement fictifs
couvrent ces cas.

### Lecture sécurisée du magasin de candidats

L'écriture refusait déjà les valeurs JSON non finies. Le lecteur interne
`selected_candidate` et la vérification de génération/rollback contrôlent
désormais aussi les fichiers **déjà présents sur disque** : clés
dupliquées (y compris dans les objets imbriqués), `NaN`,
`Infinity`, `-Infinity` et débordement `1e9999`. Un pointeur
`selected.json` altéré est rejeté, même si ses champs obligatoires
restent cohérents ; de même une génération dont le SHA-256 a été
recalculé sur un JSON ambigu. Aucun contenu n'est promu, certifié
ou chargé dans le lecteur pour contourner ces vérifications.

### Écriture, rollback et reprise de staging (11 novembre 2026)

Le magasin `tools.atlas_guide_candidate_store` reste un **staging local non
activable**, distinct de l'installation d'Atlas et des sauvegardes. Sur
`publish_candidate()`, le remplacement atomique du pointeur `selected.json`
est inclus dans la transaction surveillée : même si le remplacement a
effectivement réussi puis qu'une erreur d'E/S remonte, le magasin rétablit
l'ancienne sélection. Après écriture, il relit le pointeur exact, puis vérifie
la génération SHA-256 choisie. Le rollback `rollback_candidate()` applique
désormais les mêmes contrôles après sélection de la génération restaurée.

Si l'intégrité du résultat ne peut être prouvée, la tentative **échoue
sans annoncer SUCCESS**. Une restauration du pointeur initial est effectuée,
puis elle-même contrôlée. Si le disque empêche aussi cette restauration,
l'erreur exige une **revue manuelle** : ne pas utiliser la sélection comme
preuve, ne pas réactiver un guide ni supprimer des fichiers de staging
à l'aveugle. Une génération immuable restée sur disque ne constitue
ni une installation ni un certificat.

Suite synthétique de référence :

    py -3.13 -m unittest tests.test_atlas_guide_candidate_store -v

Les tests simulent une corruption après sélection, un `os.replace` ayant
réussi avant de lever une exception, une reprise normale et un échec de
récupération nécessitant une revue manuelle. Ils ne valident ni un installateur
Windows réel, ni la provenance des guides, ni le jeu DOFUS/Unity. GIMP-004
et GIMP-011 restent **PENDING** jusqu'à ces preuves supplémentaires.

### AVANT/APRÈS : identité d'anomalie liée au motif (3 novembre 2026)

Deux diagnostics différents peuvent partager `issue_code` et `field_path` :
par exemple « coordonnées malformées » et « position requise absente ».
Le rapport rapproche désormais les anomalies en incluant leur
`expected` (motif indépendant de la valeur observée), en plus de
l'identité guide/étape/action et du champ. Corriger un seul des deux
motifs ne peut plus marquer le mauvais diagnostic comme persistant.
Une quantité fautive qui passe de 8 à 9 garde son statut **persistant** :
le référentiel attendu reste 10. Deux tests synthétiques vérifient ces
cas sans intégrer ni certifier de guide réel.

### Test de capacité fictif : inventaire entier 95 / 7 705

La suite stdlib couvre désormais la création d'un inventaire **entièrement
synthétique** de 95 parcours, 7 705 étapes et 7 705 actions, avec des
identifiants stables et une répartition 82/81 étapes. Le test confirme
l'ordre, les totaux, le dernier `manual_stage_id` et le statut
`PREVIEW_ONLY_NOT_CERTIFIED`. Un second test compare la totalité de la
référence fictive puis modifie uniquement la **dernière action du dernier
guide** pour vérifier la détection exacte et l'inventaire intégral.
Ce test prouve un comportement sur données fictives, pas l'extraction
ou l'exactitude des 95 guides réels ; ce n'est pas non plus un benchmark
Windows ou un certificat de RAM.

### Destination du staging : protection du code source

Une destination de candidat explicitement fournie ne doit pas pouvoir
se trouver par accident dans `app/`, `tools/`, `tests/`,
`docs/`, `.github/`, `local_dofus_data/` ou à la racine du
checkout. Le magasin refuse désormais **tout emplacement situé à
l'intérieur du dépôt**, sauf un sous-dossier explicitement choisi sous
`artifacts/`. Les emplacements externes restent soumis aux protections
existantes contre les segments `.git`/`data`/`saves`, les symlinks,
les dossiers appartenant à des tiers et les écritures concurrentes.
Ces chemins sont contrôlés **avant** toute création de dossier ; des
tests fictifs vérifient le refus des sources et l'acceptation statique
d'un chemin d'artefact sans l'ouvrir ni y écrire. L'activation réelle
reste interdite par Phase 0.

### Protection homogène des sorties hors runtime (3 novembre 2026)

Les trois outils hors runtime (importeur, comparateur, magasin de candidats)
refusent les chemins contenant un segment `..` **avant toute création** :
`Path.absolute()` ne supprime pas ces segments et un chemin
`artifacts/../app/` pouvait autrement être interprété comme autorisé.
Les fichiers et rapports sont refusés sous le code source du dépôt
(`app/`, `tools/`, `docs/`, etc.). À l'intérieur du checkout,
seul un **sous-dossier dédié** de `artifacts/` est autorisé ;
le dossier `artifacts/` directement ne devient jamais un magasin.
Les sorties explicites hors du dépôt restent autorisées sous réserve des
contrôles existants (dossiers sensibles, symlinks, existence et conflits).
Les tests de sécurité utilisent uniquement des parcours synthétiques et
ne prouvent pas une activation ni une certification Windows/DOFUS.

### Lot de cohérence des actions et d'attestations figées (3 novembre 2026)

Les cartes source interdisent désormais qu'une action `travel`, `talk`,
`combat` ou `item` soit cachée dans le panneau exclusivement destiné aux
préparatifs. Inversement, une action `prepare` ne peut quitter ce panneau.
L'adaptateur et le comparateur indépendant appliquent cette règle, et
refusent les noms de quête vides/non textuels et les prérequis qui ne sont
pas des objets structurés non vides. Les champs métiers inconnus de ces
objets sont conservés sans interprétation inventée.

`stage_checked_candidate` exige que l'identifiant du prochain guide
soit celui vérifié par le gate séquentiel, et fige les empreintes de la
source, de la référence indépendante et des exports Atlas AVANT/APRÈS.
Une mutation de ces documents par un hôte de vérification, ou durant la
préparation, bloque le stockage. Ces empreintes sont des protections
contre les mutations involontaires, **pas** des certificats de source.

Tests ciblés : uniquement fixtures fictives, jamais de guide réel.
Le contrôle Graphify exact-SHA, la boucle `doctor agent plan/check/validate`,
la recette UI/Windows/DOFUS et la certification de Phase restent à faire.

### Test de bout en bout : 95 transactions synthétiques isolées (3 novembre 2026)

Le test de `tests.test_atlas_guide_pipeline` exerce désormais une chaîne
**entièrement fictive** de 95 transactions unitaires, avec sélection CAS,
empreintes de génération distinctes, attestations simulées par une fonction
explicitement marquée `test-only`, ordre du pilote et chaînage des
prédécesseurs. Il injecte une action fausse au 48e passage, confirme le
refus et l'absence de création/remplacement de génération, puis valide le
passage après correction de la fixture. La 96e demande reste bloquée.
La sélection de candidats n'active jamais de route dans le runtime et
ne modifie pas de progression de personnage.

**À ne pas confondre avec une preuve de certification :** ces 95 parcours,
leurs attestations et leurs étapes sont fabriqués par le test. Aucun des
95 guides réels n'a été extrait, comparé, certifié ni publié. La Phase 0,
Doctor agent/Graphify exact-SHA, l'UI Qt et la recette Windows/DOFUS
restent des contrôles distincts obligatoires.

## Phase 0 — limites de lecture et redirections Windows

Les trois outils de préparation utilisent désormais des lectures **bornées avant
le décodage** : 64 Mio par export de l'importeur et par snapshot du comparateur,
128 Mio par génération candidate, 16 Kio par pointeur/marqueur de stockage.
Un document vide, surdimensionné, mal encodé ou profondément imbriqué est
refusé sans publication, sans certification implicite et sans modification des
sauvegardes. Ces limites s'appliquent à l'outillage hors runtime : elles ne
signifient pas qu'un guide installé peut consommer autant de RAM.

Les dossiers de sortie rejettent aussi les **jonctions Windows**, en plus des
liens symboliques et des chemins protégés ; le comparateur refuse `.cache`.
Les tests utilisent uniquement des routes fictives, injectent de très petites
limites pour tester les rejets sans allouer 128 Mio et simulent les jonctions
sous Linux. Ils doivent être exécutés au SHA exact avant de déclarer ce lot
PASS. Aucun guide Ganymède n'est autorisé, importé ou certifié par ce durcissement.

## GIMP-004 — publication et installation transactionnelles (Phase 0)

Une étape de plus sépare le candidat prévisualisé du déploiement :
`tools/atlas_guide_package_publisher.py` prépare **un seul** paquet JSON
authentifié à partir d'une génération CAS encore sélectionnée. L’hôte doit
fournir un reçu indépendant final, lié au guide, aux empreintes de la source
et du fichier, au HEAD Git exact et à la référence du certificat. Le
vérificateur est interrogé plusieurs fois et la sortie est relue par le
chargeur canonique ; la moindre révocation ou corruption refuse le paquet.

Aucun répertoire existant n'est réutilisé lors de la préparation ; les pannes
d'écriture et les redirections Windows sont testées avec des fixtures fictives.
Les données réelles et la progression des personnages ne sont pas touchées.
Un résultat `PACKAGE_PREPARED_NOT_INSTALLED` reste `certified=false`,
`runtime_activation=false`, et ne doit jamais être présenté comme une
certification du pilote Cawotte.

Le même publieur possède maintenant l'unique étape d'installation
`install_attested_guide_package`. Elle copie le paquet dans un magasin dédié
versionné, sous verrou exclusif, puis publie un pointeur CAS `selected.json`.
Avant et après la publication du pointeur, le fichier, l'entrée, le HEAD Git,
la source, le certificat révocable et la reconstruction canonique du lecteur
sont relus. Une panne après `os.replace`, y compris le cas ambigu « écriture
réussie puis exception », restaure et vérifie le pointeur précédent avant de
supprimer uniquement la nouvelle génération créée par la transaction.
Si le nouveau pointeur devient illisible pendant cette vérification, le
publieur contrôle le magasin sous le verrou existant, réécrit la sélection
précédente à partir du snapshot validé puis la vérifie de nouveau.

`rollback_installed_guide_package` exige la sélection exacte observée et ne
peut restaurer qu'une génération immuable dont l'entrée, le SHA et le témoin
sont encore valides. Même si la sélection sortante est révoquée, le rollback
peut la retirer en choisissant `NONE` ou en vérifiant la génération cible.
Le perdant d'une course de verrou ne supprime jamais le
verrou du gagnant. L'installation et le rollback conservent
`runtime_activation=false`, ne modifient ni `data/`, ni `saves/`, ni les deux
guides optimisés, ni la progression des personnages. Le raccordement runtime
reste une autorité séparée et révocable du `GuideTrustedSourcePackage`.

Suite reproductible, uniquement avec des parcours fictifs :

    py -3.13 -X utf8 -m unittest -v tests.test_atlas_guide_package_publisher

Ces tests couvrent installation initiale, deux générations, rollback CAS,
corruption/révocation, sélection périmée, panne post-pointeur, remplacement
ambigu et verrou concurrent. Ils qualifient le contrat de code GIMP-004 mais
ne constituent ni une installation de Cawotte, ni une activation, ni une
preuve Windows/DOFUS, ni un certificat de guide réel.

### Protection contre la réutilisation d'une source certifiée

Une empreinte SHA-256 de source canonique contient l'identité du guide et ne peut pas représenter deux guides distincts. Le verrou de séquence rejette toute empreinte répétée dans `completed`, même si les reçus sont acceptés par le témoin. Le pipeline rejette également la source courante si son empreinte figure déjà parmi les guides terminés, avant comparaison et toute écriture. Les tests utilisent uniquement des fixtures synthétiques, des empreintes distinctes pour la chaîne positive de 95 guides et un témoin de test. Aucune certification ni autorisation de source réelle n'est déduite.
