# Générateur hors ligne : Ultime et Rush Dofus

Outil de développement indépendant du chargeur et de la publication des guides
importés. Il extrait, ordonne et vérifie des aperçus locaux ; il n'active, ne
fusionne et n'installe aucun guide. Il ne lit pas la progression du joueur et
n'envoie rien au client DOFUS.

L'outil compose les traitements de prérequis, de prises et rendus, de stocks et
récompenses, de combats/donjons, de portes, de classes et de trajets. Les événements
restent exclus de la sélection optimisée. Une carte inconnue n'est jamais
remplacée par des coordonnées proches. Une liaison dans un sous-graphe PC ne
prouve ni le trajet le plus court, ni l'accès serveur.

## Objectifs distincts et récompenses Rush

Ultime vise les succès ; Rush Dofus vise la progression vers les Dofus et
les niveaux. La sagesse, les multiplicateurs d'XP et les bonus du personnage
varient : aucun montant XP ne départage les quêtes dans le moteur d'ordre.
Les bénéfices
sur un trajet déjà prévu sont facultatifs : ils ne justifient pas un retour
ou un donjon supplémentaire à eux seuls.

Le montant indicatif de quête exige les références natives complètes (quête,
étapes, récompenses et liens inverses), une récompense applicable non ambiguë
par étape et une base XP connue pour tout ratio XP positif. Les montants
dépendant du niveau du joueur ne sont pas estimés. Les repères de succès
annoncent uniquement les types de récompense communs aux alternatives connues,
sans attribuer un gain universel à une branche de classe, même composée.
Un résultat inconnu n'est pas une récompense nulle. Ces contrôles ne prouvent
ni la vitesse de montée en niveau, ni un optimum global.

Pour insérer une chaîne de récompense dans Rush, le moteur compare ses
niveaux indicatifs au niveau de départ et aux seuls repères valides des
fiches d'origine placées avant le point d'insertion. Le niveau de la fiche
suivante et celui d'une chaîne ajoutée ne comptent pas dans ce repère.
Si le premier départ compatible se trouve après une fiche qui dépend de la
chaîne, l'insertion est différée. Le moteur vérifie aussi le bloc et les
repères de niveau après application des conditions natives communes aux
branches de lancement et du tri éditorial. La projection travaille sur
des copies des fiches. Si un préalable natif ou une priorité éditoriale
déplace le seul repère de niveau après le bloc, le moteur essaie un départ
compatible plus tard ou diffère la chaîne. Ce tri reste indicatif.

## Ordonnancement réel et comparaison des stratégies

La cible n'est pas un classement de quêtes : c'est un parcours d'actions
réalisables au bon moment (prise, objectif, collecte, combat, rendu, transport).
Ultime cherche à mutualiser les succès ; Rush conserve la priorité aux niveaux.
Les repères conditionnels ne doivent pas être confondus avec une permutation
réellement appliquée au parcours.

Les deux passes de réordonnancement de fiches privilégient les raccords
rendu → prise sur le même identifiant de carte. Un changement de carte
coûte une unité, quelle que soit sa distance ; deux cartes aux mêmes
coordonnées restent distinctes. Le moteur de raccords natifs départage
ensuite à l'aide de la distance proxy. Le moteur de marche cardinale ne
compare que les liaisons documentées : à nombre de changements égal, le
nouveau chemin doit rester strictement inférieur à l'ancienne borne
inférieure. Si le nombre de changements baisse, une marche plus longue
n'interdit plus la permutation. Les niveaux, prérequis, fiches protégées,
raccords d'entrée/sortie et périmètre restent inchangés. Une liaison
inconnue reste bloquante dans le moteur cardinal ; dans le moteur proxy,
un point de départ/rendu inconnu ne compte pas comme un raccord gratuit.
Les deux passes de raccords et le regroupement initial des zones partagent
désormais le même solveur exact de fenêtres par états mémorisés (quêtes déjà
placées, dernière quête), sans énumération factorielle ni troisième solveur.
Le regroupement de zones conserve ses deux balayages, les fenêtres de 2 à 8
fiches, les paliers, conditions et départages par rang initial ; ses coûts de
transition ne sont pas assimilés à une distance de marche. Le module du
solveur est chargé à la demande une seule fois par instance du générateur de
zones. Les mesures, seuils d'acceptation et départages historiques des
raccords restent distincts.

Le moteur cardinal réexamine les fenêtres précédentes après une
amélioration, avec au plus quatre balayages et arrêt dès un balayage sans
gain. Les permutations appliquées figurent dans
`permutations_prouvées_par_cartes` ; le rapport de réordonnancement et
chaque déplacement exposent les compteurs `changements_carte_avant` et
`changements_carte_après`. Les distances demeurent secondaires. Ces
compteurs mesurent uniquement les raccords entre fiches, pas les visites
des objectifs internes ; ces dernières relèvent du moteur d'actions.

Sur un graphe synthétique à quatre fiches, les deux passes retiennent
deux changements au lieu de trois malgré une marche de cinq transitions
au lieu de trois. Sur huit fiches, les balayages répétés passent de six
à cinq changements et de 23 à 11 transitions cardinales ; le deuxième
balayage découvre un raccord supplémentaire. Ce sont des tests du
moteur, pas des mesures de temps ni des résultats sur DOFUS.

### Contrôle de la progression finale

Après toutes les permutations, le bilan `bilan_progression_niveaux` conserve
les compteurs dans le rapport et les détails dans le catalogue compressé.
Il identifie le premier rang de chaque nouveau seuil de lancement connu,
les retours vers un palier indicatif inférieur (avec les prérequis directs
de palier supérieur s'ils existent), les niveaux inconnus et les conditions
natives non recoupées. Les bornes de niveau communes proviennent des critères
natifs déjà compilés ; les conditions alternatives restent à confirmer.
Une borne affichée trop basse ou une borne maximale incompatible avec un
seuil précédent ou le niveau affiché est à relire, sans présumer une classe
ni un niveau acquis. Un intervalle impossible (par exemple PL>200) ou une
prise incompatible avec le seuil antérieur reste un conflit : il ne
propulse pas artificiellement les seuils des fiches suivantes.

Les objectifs dont la carte intérieure appartient à un seul donjon sont
groupés par quête et donjon, avec leur minimum documenté. Les entrées,
sorties, annexes possibles et niveaux non recoupés restent inconnus.
Les briefings de combat partagés documentent séparément le seuil maximal
du donjon et des quêtes participantes au premier passage prévu ; ils
restent conditionnels. Les blocs d'actions retenus conservent leur niveau
de scénario. Le rapport compte les visites ou partages dont le minimum
documenté dépasse le niveau indicatif de la fiche hôte : ce sont des
points de revue, pas une mesure d'XP ou des visites réellement effectuées.

Le bilan de rejeu recalcule ce diagnostic à partir des fiches, critères et
observations de salles, et compare le résumé et les détails lorsqu'ils
étaient enregistrés. Les anciens rapports sans ce champ restent lisibles.
Aucun ordre n'est corrigé à partir d'une estimation du niveau réellement
atteint ; une recette sur le client et le personnage reste indispensable.

### Trame de progression de référence

Le générateur principal utilise le `guide_complet.json` local, dont la
provenance actuelle est `atlas_quests+dpln_full_success_optimized_2026-08-17`.
Ce catalogue est partiel : il fournit une référence éditoriale d'ordre,
pas une preuve que son parcours est optimal ou à jour en jeu. Seules les
occurrences obligatoires uniques non événementielles sont retenues ;
les quêtes sélectionnées de chaque profil et leurs prérequis restent ceux
des catalogues spécialisés et du client. Une quête hors de cette référence
n'est ni supprimée ni ajoutée à cause de cette comparaison.

Le classement initial des deux profils ne considère que les quêtes dont
les dépendances sont prêtes. Il privilégie le premier palier indicatif
disponible (niveau initial déjà atteint, puis tranches fixes de dix niveaux)
et, dans ce palier, le plus faible seuil de lancement inconditionnel connu
au-delà du niveau initial. La référence puis la géographie départagent
les candidats restants. Une quête basse débloquée par une quête haute peut
légitimement apparaître plus tard ; un niveau inconnu n'est pas assimilé à
un accès libre. Le tri de comparaison niveau/ID historique reste distinct.
Les deux regroupements de zones utilisent désormais le même couple palier
et seuil requis ; ils ne franchissent pas les niveaux inconnus ni les
conditions non simulées. Les prérequis sont avancés avec le premier objectif
qui en dépend. Ces priorités n'attestent pas le niveau réellement acquis. Les réordonnancements de zones seuls
conservent la sous-séquence construite des quêtes référencées. Les
permutations ultérieures sur preuve cardinale restent possibles sous
leurs contrôles existants. Les deux passes de raccords exigent aussi le
même palier natif et éditorial pour chaque fenêtre, avec les seuils
inconditionnels et l'abonnement recoupés. Une métadonnée de niveau absente,
invalide ou un seuil affiché insuffisant immobilise la fiche. Le
recalcul du rang de fin d'un objectif ne transforme jamais une chaîne
incomplète de Dofus en chaîne terminée, même après un déplacement de fiche.
Le même `reindex` initialise les nouveaux objectifs issus du client
avant les passes de raccords, puis actualise les rangs après permutation ;
il remplace le calcul dupliqué dans le générateur. Les objectifs absents
restent sans rang et les changements de zone connus ignorent les zones
inconnues sans masquer une transition.
Cette préférence n'est jamais écrite comme
prérequis du jeu. Le choix des variantes compare d'abord les inversions
de la référence commune, puis les changements de zone ; le rapport final
`comparaison_ordre_de_référence` publie couverture et écarts, sans prétendre
que les inversions restantes sont des erreurs. Aucun score d'XP ne choisit
l'ordre, pour les deux profils. Six variantes distinctes sont calculées au
lieu de huit : les stratégies 2 et 6 sont des alias exacts de 1 et 5.
Les huit indices historiques du rapport restent stables pour les rejeux.

### Comparaison externe — revue du 13 décembre 2026

Les références servent à comparer les stratégies, jamais à importer leurs textes
ou à prouver la jouabilité d'une étape dans la version locale du client.

| Guide consulté | Observation à recouper | Application Atlas |
| --- | --- | --- |
| [Ganymède](https://ganymede-app.com/about) | Parcours complet et guides thématiques ; report de certaines quêtes pour limiter les allers-retours (pages indexées, contenu dynamique non intégralement accessible). | Conserver deux profils et recouper les regroupements par objectifs actifs. |
| [Skyzio](https://doflinks.fr/site/13-skyzio-guide-de-progression) | Tableur : ordre complet, onglets Dofus et avis de recherche ; versions hétérogènes selon l'onglet. | Comparer les ordres sur les identifiants communs, sans transposer les anciennes étapes. |
| [Frakkasu](https://frakkasu.notion.site/guide-de-rush) | Progression orientée rush, étapes facultatives et enchaînement des donjons (traduction publique de 2024 non synchronisée ; original inaccessible). | Tester les prises anticipées et séparer les hypothèses spécifiques au groupe. |
| [Dofus pour les Noobs](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p1.html) | Paliers de niveau, début complet ou départ rapide vers Astrub. | Respecter les variantes Ultime/Rush, vérifier les nouvelles introductions sur le client local. |
| [Guidactik](https://guidactik.com/dofus/guide-de-progression-pour-rush-xp-sur-dofus-unity/) | Parcours XP, préparation des ressources, prises avant les donjons et report de combats compatibles. | Recouper les stocks et les fenêtres de quête active avant de proposer un combat commun. |
| [DofusGuide Web](https://www.dofusguideweb.com/) | Navigation par chapitres/Dofus, niveaux, conditions, préparatifs et récompenses visibles. | Rendre la lecture locale lisible en distinguant conditions, contexte et actions ; réutiliser le lecteur commun. |

Ce premier échantillonnage Web n'est ni une revue exhaustive de toutes les étapes,
ni une mesure de temps, ni une preuve de couverture. Aucune donnée tierce n'est
importée. Pour un comparatif quantitatif, utiliser les mêmes identifiants de
quêtes et objectifs, le même périmètre et les mêmes préconditions : ordre
compatible avec le graphe des prérequis, visites de cartes, combats
mutualisables, stock et accès. Les inconnues doivent rester explicites.
Ne pas comparer directement des totaux de parcours de périmètres différents.

#### Comparaison chiffrée des références éditoriales (13 décembre 2026)

Sur le catalogue présent au commit `cddf947a136584b5d4fb86cba1e397eebfa5bc04`,
le [guide complet local](../../data/encyclopedia/guides/guide_complet.json)
(blob `703355ce3306f67d31a30598803707b84e60e45b`, provenance DPLN/Atlas)
contient 19 sections, 1 149 occurrences de quêtes et 1 123 identifiants
obligatoires uniques après exclusion des six IDs événementiels explicites.
Comparaison avec les 22 guides spécialisés permanents du catalogue,
hors Dokille et alignements : une occurrence obligatoire n'est comptée
qu'une fois par guide ; seules les paires de prérequis explicites dont les
deux IDs figurent dans la référence sont comparables. Pas de filtrage
supplémentaire par nom de quête ni de critères natifs dans cette mesure.

| Guide | Quêtes communes / obligatoires | Liens de prérequis comparables | Liens inversés dans la référence |
| --- | ---: | ---: | ---: |
| Sylvestre | 198/198 | 487 | 15 |
| Dofoozbz | 13/13 | 5 | 2 |
| Nébuleux | 101/101 | 160 | 21 |
| Dom de Pin | 181/200 | 471 | 15 |
| Cauchemar | 178/197 | 381 | 14 |
| Glaces | 70/71 | 86 | 0 |
| Dorigami | 20/39 | 16 | 0 |
| Tacheté | 30/49 | 25 | 0 |
| Argenté | 57/57 | 29 | 0 |
| Cawotte | 16/16 | 17 | 0 |

Les 17 guides sans inversion comprennent les cinq dernières lignes du
tableau ; 38 liens inversés distincts après déduplication sur les cinq
guides concernés. Par exemple, la référence place 2048 avant 1792
(rangs de quête 925 et 1042), et inverse deux liens de Dofoozbz
2516 → 2517 et 2518 → 2519. Une divergence avec l'ordre de référence
n'est donc pas nécessairement une erreur du générateur. Le moteur doit
garder les prérequis recoupés et les choix de progression avant cette
préférence. Les quêtes hors référence ne sont pas supprimées.
Ce diagnostic de sources locales ne mesure pas l'ordre final produit
par les passes natives, et ne constitue pas un relevé exhaustif du
site DPLN actuel.

La [partie 4 de DPLN](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p4.html)
confirme l'intérêt de vérifier le bon objectif actif avant l'Abraknyde
Ancestral. [Guidactik](https://guidactik.com/dofus/guide-de-progression-pour-rush-xp-sur-dofus-unity/)
recommande de différer le Fraktale jusqu'à son objectif Ébène et signale
une difficulté liée au niveau lors d'une quête Malléfisk. Ces exemples
justifient la revue des seuils hauts et des fenêtres de combat, mais
ne deviennent pas des verrous natifs par simple lecture du Web.

#### Contrôle ciblé par identifiants — Cawotte, Émeraude, Pourpre, Turquoise

Relevé sur `46bed45a64c291c05a087f1cacba7667909dcc10` :
noms résolus via `quests/source_mapping.json` (blob
`526e30089ff8c4b478a1a38b4701d1ef7584c512`), occurrences obligatoires
des guides spécialisés et rangs dans la trame complète locale (blob
`703355ce3306f67d31a30598803707b84e60e45b`). Les rangs ci-dessous
écartent les occurrences facultatives, alternatives, contextuelles,
les identifiants répétés et les six IDs événementiels explicites.
Il s'agit des **sources éditoriales**, pas des deux exports générés.

| Succès Dofus vérifié sur DPLN | Quêtes du succès présentes dans le spécialisé | Obligatoires avec prérequis locaux présentes dans la trame | Liens de quête explicites comparés | Inversions de ces liens |
| --- | ---: | ---: | ---: | ---: |
| [Cawotte](https://www.dofuspourlesnoobs.com/dofus-cawotte.html) | 11/11 | 16/16 | 17 | 0 |
| [Émeraude](https://www.dofuspourlesnoobs.com/dofus-emeraude.html) | 8/8 | 15/15 | 14 | 0 |
| [Pourpre](https://www.dofuspourlesnoobs.com/quecirctes-du-dofus-pourpre.html) | 8/8 | 16/16 | 11 | 0 |
| [Turquoise](https://www.dofuspourlesnoobs.com/quecirctes-du-dofus-turquoise.html) | 10/10 | 17/17 | 13 | 0 |

Les 37 quêtes des quatre succès sont identifiées ; les 55 liens sont
comptés par guide (des prérequis communs peuvent être comptés plusieurs
fois). Zéro inversion de ces liens ne signifie pas que tous les critères
de jeu sont présents ni que l'ordre des actions est optimal.

Comparaison indépendante de la trame avec les liens factuels du
[guide maître Ganymède](https://ganymede-app.com/guides/2251),
instantané local du 18 octobre 2026
(`ganymede_master_observed_links.json`, blob
`59c54106efe59e4dbe70485cba733ad9af9af4a4`) : 156 étapes observées,
52 IDs de quête distincts, 50 communs. Pour chaque paire d'IDs communs,
comparer seulement les intervalles premier–dernier lien disjoints,
sans départager deux liens dans une même étape ni des intervalles qui
se recouvrent : 1 071 paires concordantes sur 1 110 comparables,
39 divergentes, 115 exclues. Ce sont des ordres de mentions (96,5 %
de concordance sur le sous-ensemble), **pas des ordres prouvés de prise,
rendu ou validation**. Par exemple 1607 (Aventure miniature) et 153
(Le maître des clefs) sont inversés entre les deux références. Aucun
ordre de mention n'est transformé en prérequis natif.

#### Recoupement avec le client installé le 14 décembre 2026

Lecture seule de DOFUS PC 3.8.4.8. Les six tables consultées (quêtes,
étapes, objectifs, objets, donjons et succès) concordent en taille et
SHA-1 avec le manifeste Cytrus local. Périmètre du blob
`703355ce3306f67d31a30598803707b84e60e45b` : 1 123 quêtes obligatoires
uniques après exclusion des IDs événementiels explicites, toutes retrouvées
dans le client. Sur 800 liens obligatoires de fin de quête entre deux IDs
du périmètre, trois sont inversés dans la trame (2516 → 2517, 2518 → 2519
et 2518 → 2535). 333 critères contiennent une alternative ou un atome sans
interprétation dans ce relevé limité aux six tables. Les liens
supplémentaires des guides spécialisés et les conditions de succès
appartiennent à des périmètres différents.

- La [progression DPLN](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p2.html)
  propose de coordonner deux quêtes du Boostache. Les objectifs natifs
  4148 et 5527 visent tous deux le monstre 2975 en donjon. Seul 4148 donne
  une carte exacte. La quête 897 exige la fin de 2003, le niveau 30 et
  l'abonnement. Un boss commun ne suffit donc pas pour proposer cette fenêtre.
- La [partie 4 de DPLN](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p4.html)
  recommande de préparer les objectifs de l'Abraknyde Ancestral. La quête
  1620 exige la fin de 1619. Ses trois remises d'une unité (16200, 16227,
  16201) précèdent l'objectif 9566. Il vise le même boss et la même carte
  que 597, mais porte une consigne native distincte. La salle du donjon
  9 a un niveau minimal documenté de 80. Ces données ne prouvent ni un
  stock déjà acquis ni un passage unique.
- [Guidactik](https://guidactik.com/dofus/guide-de-progression-pour-rush-xp-sur-dofus-unity/)
  place « Dans la gueule du Milimilou » dans le départ Incarnam. Le client
  indique un niveau indicatif de 8 et exige la fin de 1634 pour lancer
  1635. Le niveau du personnage au lancement dépend du trajet joué.

Le bilan `comparaison_périmètre_de_référence` réutilise les critères natifs
compilés. Il archive l'ordre éditorial, identifie les critères à relire et
rapporte les liens inversés et prérequis absents dans chaque profil sur
ce périmètre. Le bilan de rejeu recalcule ce diagnostic sans modifier les
sorties. Les alternatives restent hors des liens obligatoires et un ID
hors profil n'est pas automatiquement une quête omise. Les instantanés
antérieurs restent lisibles. Le recoupement 3.8.4.8 ne remplace pas l'export
verrouillé PC 3.8.2.5 nécessaire à la génération et à la comparaison des
deux parcours effectivement produits.

#### Fenêtre de relais après rendu — préparation de la recette

Sur les 49 raccords éditoriaux listés dans la
[revue du 14 décembre](https://github.com/r9327/Dof-Atlas/pull/458#issuecomment-7701081809),
22 ont un écart de rang brut inférieur ou égal à neuf et 27 le dépassent
(31/49 à 24, 44/49 à 64 et 49/49 à 200 ; maximum 187).
Ces rangs de la trame ne sont pas ceux des deux parcours générés.
Le paramètre de recherche du moteur de relais après rendu reste neuf
par défaut ; la régression synthétique exerce aussi une fenêtre explicite
de 200, les écarts 9/10/187, les prérequis, cartes exactes, offres du PNJ,
doublons, ancres de succès et la conservation des fiches des deux profils.
Aucune extension de la fenêtre en génération réelle ni économie de trajet
n'est déduite avant le rejeu natif. Le test ne remplace pas GROUTE-006.

Points P0 de comparaison réelle à résoudre sur les deux futurs exports :

- **Wa Wobot :** 835 (fin du Cawotte) rang 306, 1431 (Tour du monde)
  rang 319 dans la trame. DPLN [partie 3](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p3.html)
  recommande de synchroniser les deux objectifs. Les fiches
  [835](https://www.dofuspourlesnoobs.com/lrsquooeliguf-ou-la-cawotte.html)
  et [1431](https://www.dofuspourlesnoobs.com/un-deacutefileacute-de-wobots.html)
  confirment deux lieux de lancement distincts, hors entrée du Terrier,
  ainsi que des actions de préparation et de sortie différentes.
  `compiler-passages-combats.py::build` accepte désormais une seconde prise
  hors entrée si elle partage exactement la carte de départ ou se situe
  sur un trajet cardinal recoupé sans allongement dans le sous-graphe connu.
  `compiler-briefings-combat.py::_paired` exige un retour de combat identifié
  dans le donjon ou une suite entièrement recoupée jusqu'à la carte de sortie ;
  les préparatifs de dialogue/découverte sur
  la carte exacte de prise sont également admissibles pour une paire,
  avant ceux de l'entrée et sans retour vers la carte de prise.
  Le cas Wa Wobot réel n'est donc pas déclaré couvert par ce mécanisme. Vérifier la présence
  de 1431 dans chaque profil, ses conditions, les objets équipés,
  l'activation des deux objectifs avant un même combat et les deux
  rendus après. Ne pas imposer 1431 comme quête terminée avant 835 :
  ce serait imposer le combat plutôt que le partager. Si 1431 n'est
  pas sélectionnée en Rush, ne pas ajouter le Tour du monde par défaut.
- **Maison Fantôme :** 897 et 675, rangs 135 et 140, mentionnées
  ensemble à l'étape 18 de Ganymède ; DPLN
  [partie 2](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p2.html)
  conseille de coordonner leurs lancements avant le Boostache.
  Vérifier la fenêtre réelle de prises ; même boss ou mention commune
  ne prouve pas une visite unique.
- **Pourpre :** 1524 et 1526, rangs 551 et 538, avant 1523 (rang 556).
  Les fiches [1524](https://www.dofuspourlesnoobs.com/il-faut-battre-le-lait-quand-il-est-chaud.html)
  et [1526](https://www.dofuspourlesnoobs.com/lanneau-de-tot.html)
  nécessitent une progression intermédiaire de 1523, pas sa fin.
  Vérifier le point exact du journal et les sous-quêtes actives ; ne
  pas réparer cet écart apparent par un lien Qf=1523.
- **Départ :** Destination Astrub (2004) est au rang 26, avant
  Des chafers qui marchent (1648, rang 31). Le générateur possède
  déjà une protection du départ pour un personnage de bas niveau.
  DPLN partie 2 prévoit aussi un retour à Incarnam. Ces variantes
  ne constituent pas une contradiction de prérequis ; contrôler
  le tutoriel, la branche du client et le scénario initial.

Aucune modification de données de production, aucun verrou de jeu ajouté
depuis le Web. Le rejeu complet exige les sources locales épinglées et
les fichiers `editorial/succes.json` / `editorial/dofus.json` du
candidat. Les deux exports et le client natif ne sont pas disponibles
ici ; la couverture et l'ordre final de chaque profil restent NOT_RUN.

**Comparaison ciblée du départ :** [Guidactik (17 février 2026)](https://guidactik.com/dofus/guide-de-progression-pour-rush-xp-sur-dofus-unity/)
distingue un rush XP pouvant renoncer à des prérequis Dofus et un parcours
complet. Atlas Rush conserve les prérequis nécessaires aux Dofus : les deux
objectifs ne sont pas interchangeables. [DPLN, partie 3](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p3.html)
propose de coordonner les étapes Cawotte avec le tour du monde pour éviter
un passage de donjon supplémentaire ; à vérifier via les objectifs actifs
et l'accès au donjon, pas par rapprochement de noms. Le [tutoriel Premiers pas](https://www.dofuspourlesnoobs.com/premiers-pas.html)
distingue les personnages antérieurs à la 3.6 du nouveau tutoriel : ne pas
transposer les introductions historiques au client local sans recoupement.
Aucune durée de rush, coordonnée ou nouvelle condition n'est importée.
Le [GP1 Incarnam Astrub de Ganymède](https://ganymede-app.com/guides/2)
annonce un inventaire de ressources en amont et des quêtes de relais actives
pour la suite. Le [guide DPLN, partie 2](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p2.html)
place également la prise et le rendu des quêtes du tour du monde autour
des visites de donjon. Ces deux observations renforcent le contrôle des
stocks initiaux et des prises avant combat déjà prévu par Atlas ; elles
ne prouvent pas la disponibilité des relais dans le client PC épinglé.

La lecture Markdown expose la zone de référence et les niveaux déjà présents
dans les fiches ; niveau requis et indicatif restent distincts, sans répétition
s'ils coïncident. Un bloc mutualisé affiche sa zone commune et son niveau minimum
de scénario. Une métadonnée absente n'est pas inventée. Ces indications
restent informatives et ne créent aucune action ou contrainte supplémentaire.
Les repères explicitement produits par le générateur (zone, départ déclaré,
succès et récompenses au passage, bonus Rush sans détour, avertissement du
journal) sont affichés comme notes, non comme actions obligatoires à cocher.
Seules les répétitions exactes des métadonnées déjà affichées sont masquées
dans la lecture Markdown ; une plage de niveau distincte, un prérequis
différent ou une ligne portant une ancre de succès restent visibles.
Les exports éditoriaux et les aperçus ne sont pas modifiés par ce rendu.
Les [parties 3](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p3.html)
et [4](https://www.dofuspourlesnoobs.com/guide-de-progression-dofus3-p4.html)
de DPLN distinguent également les détours facultatifs des actions nécessaires
avant une visite de donjon. Atlas conserve cette distinction sans déduire
de nouvelle condition native ni transformer une alternative en obligation.

Mutualisation UI/code : la projection des blocs dans `review_cards` est commune
à la lecture Markdown et aux cartes d'aperçu. Ne pas créer un second moteur
de préparation ou de rendu ; pour l'intégration future, conserver les
propriétaires existants (`SharedGuideManualView`, modèle de préparation,
contrat de parcours partagé). Le contrat de source autorisée reste distinct
de cet aperçu développeur. Chaque ligne d’action native de `lecture` porte
`native_action_ids` (prise ou identifiant d’objectif dans la chaîne d’origine) ;
un combat mutualisé conserve tous ses objectifs natifs distincts, dans
l’ordre retenu. La projection vérifie que la concaténation de ces listes
est exactement `taches_retenues`, sans perte, doublon ni permutation. Les
notes, prérequis, stock initial et raccords de lecture ne reçoivent pas
artificiellement une identité d’action native. Les identifiants de fiches
`calcul-actions-*` restent des repères locaux de lecture, jamais des clés de
progression. Ce contrat prépare #464 sans modifier le lecteur de production,
les sources de progression ni l’état non certifié de l’aperçu.


### Calcul automatique à l'échelle de l'action

Le moteur existant `AdventureRouteEngine` fournit le modèle d'actions
et la validation structurelle réutilisés pendant la génération des deux
profils. Les fenêtres contiguës peuvent couvrir **de deux à 24 quêtes**
entièrement recoupées, avec au plus onze objectifs (douze actions, prise
incluse) par quête et 144 actions au total par bloc. Une phase intermédiaire
peut contenir plusieurs objectifs si tous les identifiants et leur ordre
correspondent au journal natif recoupé, sur le même identifiant de carte.
La carte et le PNJ exacts de chaque dialogue ou remise sont contrôlés.
Les objectifs restent dans l'ordre de la chaîne de référence ; aucun
objectif n'est supprimé ni considéré comme déjà réalisé. La dernière phase
doit toujours contenir un objectif unique avec rendu explicite.

Le solveur conserve le calcul exact pour deux à quatre chaînes lorsque
le produit des longueurs augmentées de un reste inférieur ou égal à 7⁴
vecteurs de progression (quatre dernières actions au plus par vecteur).
Les chaînes longues qui dépassent ce budget utilisent le même faisceau
borné, même si le bloc ne contient que quatre quêtes.

Au-delà, la recherche déterministe en faisceau conserve au plus 32 états
par profondeur (144 actions au maximum, prise incluse), déduplique les
états de progression et utilise le nombre de cartes distinctes restantes
comme borne inférieure sur les futurs changements d'arrêt. Le parcours
de référence est rejoué et conservé comme solution de repli ; une recherche
tronquée ne peut pas produire un parcours incomplet. Toutes les fenêtres
courtes restent explorées ; au plus 64 fenêtres longues sont explorées par
profil, en privilégiant les positions partagées à plusieurs fiches
d'écart et en répartissant d'abord le budget sur les portions disjointes.
Le rapport indique la taille maximale, le budget, les fenêtres longues
écartées par ce budget, les limites d'actions et les blocs longs réellement
retenus. Le calcul
large est heuristique : aucun optimum global n'est revendiqué.

Les listes encodées par Doduda sous forme `{"Array": [...]}` sont comparées
à leur liste native ; ni les identifiants, ni l'ordre, ni les valeurs des
paramètres d'objectifs ne sont assouplis. Les deux recherches partagent
les mêmes transitions, dépendances, contrôles de stock et audit de
progression. Elles entrecroisent prises, dialogues, rendus, remises de
ressources ordinaires et combats extérieurs simples.

**Critère principal : supprimer les revisites inutiles.** Une visite est
une suite d'actions sur le même identifiant de carte ; quitter puis revenir
est une nouvelle visite. Deux cartes aux mêmes coordonnées restent distinctes.
Le calcul compte les arrêts d'action, pas les cartes traversées à pied.
L'entrée et le raccord de sortie de référence sont inclus ; le nombre
de cartes distinctes et toutes les actions obligatoires sont conservés.
À revisites égales, préférer moins de liaisons non indexées, puis moins
de marche cardinale documentée, puis les combats compatibles consécutifs.
Une liaison non indexée n'est admise que si la même paire orientée figure
dans la séquence de référence du bloc ; aucune nouvelle liaison inconnue
n'est introduite. Cela ne prouve pas l'accès serveur.

Un bloc n'est retenu que si ses revisites diminuent, même lorsque la marche
cardinale augmente. La sélection des fenêtres disjointes maximise le
nombre de revisites évitées, puis la couverture, puis minimise les blocs.
L'XP, les Zaaps et les distances ne fixent pas cet ordre d'action.
Une dépendance interne au bloc n'interdit plus le calcul si elle est
respectée dans le parcours de référence : le moteur doit réellement
terminer la quête préalable avant de prendre la suivante. Seuls les
prérequis extérieurs au bloc sont supposés terminés dans le scénario.
Une inversion, un prérequis absent ou un verrou de niveau non recoupé
reste bloquant.

Les tests synthétiques vérifient notamment qu'une baisse des revisites peut
primer sur une marche plus longue, sans inversion de dépendances ni nouvelle
liaison inconnue. Les preuves et résultats historiques sont conservés dans
la discussion de la PR #458 ; aucun gain en jeu n'est mesuré.

Les prérequis, niveau de scénario, abonnement et stock initial restent
explicites. Une remise consomme les objets ; une présentation les conserve.
Le stock minimal de référence borne le calcul, sans acquisition ni récompense
supposée : le joueur doit disposer de ce stock avant le bloc ou conserver
le parcours de référence. Les combats consécutifs sur une même carte et
un même monstre ordinaire, avec objectifs actifs de quêtes distinctes,
sont proposés ensemble ; le journal doit confirmer chaque objectif.
Le nombre de combats réellement économisés et le temps ne sont pas mesurés.

Les blocs disjoints `blocs_actions_ordonnes` des exports éditoriaux sont
calculés sur les fiches finales, après toutes les annotations et variantes
de classe. Le scanner accepte le journal intégral ou une fiche éditoriale
dont toutes les lignes d'objectif correspondent exactement au journal,
coordonnées comprises, sans son en-tête de repli (les séparateurs d'étape
peuvent tous être absents, mais l'ordre des objectifs reste inchangé).
Une prise explicite éventuellement placée avant ces lignes doit
correspondre exactement au nom de la quête et au PNJ natif, avec les
coordonnées natives si elles sont indiquées. Les en-têtes de zone et de
départ sont conservés dans la projection à la prise de la quête.
Une préparation « À préparer : quantité × objet » est acceptée seulement
si elle correspond à la totalité du stock requis par les objectifs natifs
de la fiche, en distinguant les objets montrés et consommés. Le bloc
regroupe alors ces préparatifs dans une seule liste de stock minimal,
sans supposer l'acquisition des objets. Tout objectif manquant, coordonnée
divergente, quantité non recoupée ou autre consigne non modélisée interdit
de remplacer la fiche. Cette reconnaissance exacte n'interprète pas les
paraphrases ni les instructions libres d'un guide.
Les blocs contiennent les actions dans leur ordre calculé, les haltes,
la provenance `sources_recoupées` (journal ou éditorial recoupé, contexte,
préparatifs et présence d'une prise explicite) et une projection de lecture
locale. Le rapport dénombre séparément les fiches éditoriales et les
préparatifs ainsi recoupés dans les blocs retenus.
Le rapport `ordre_actions_individuelles.diagnostic_couverture` rend compte
de **toutes les fiches du profil**, pas seulement des blocs retenus. Pour
chaque ID de quête, le premier motif de refus est identifié (protection,
événement/répétition, version, journal, carte/PNJ, condition, texte,
objectif ou stock non recoupé, limite de taille). Un objectif dont le
libellé natif est absent ou non interprétable est écarté avant la
recherche de fenêtres, afin de ne pas faire échouer des groupes voisins.
Les types d'objectifs non pris en charge sont comptés par identifiant
natif, selon le premier refus de la fiche ; ce n'est pas un inventaire
exhaustif de tous ses objectifs inconnus.

Les états forment une partition sans double comptage :

- `non_admissible` : la fiche ne satisfait pas les preuves nécessaires ;
- `admissible_non_explorée` : aucun bloc compatible n'a été simulé avec elle
  (paliers, frontières, absence de carte commune ou budget notamment) ;
- `simulation_non_aboutie` : tous ses essais ont été refusés ;
- `simulée_sans_gain` : au moins un essai a abouti, aucun bloc gagnant ;
- `gain_non_retenu` : au moins un bloc gagnant la contient, mais la sélection
  disjointe ne l'a pas retenue ;
- `retenue` : présente dans un bloc effectivement choisi.

Les compteurs cumulatifs (admissibles, explorées, simulées, avec gain
candidat, retenues) doivent rester emboîtés. Un gain candidat concerne le
bloc dans son ensemble, pas nécessairement chaque quête prise séparément.
`actions_admissibles` inclut les prises et objectifs des fiches admissibles,
pas les actions réelles de tout le guide. La validation en jeu reste
explicitement fausse. Ce diagnostic local permet de cibler les prochains
travaux de couverture d'après un véritable rejeu, sans élargir les règles
de preuve sur la base de scénarios synthétiques.

Le rapport `ordre_actions_individuelles` indique les visites avant/après
dans les blocs retenus et leur somme de revisites évitées (pas un total
de visites du guide entier). Chaque bloc expose les comptes par identifiant
de carte, avec entrée et sortie communes. Les métriques cardinales sont
secondaires, signées, et restent nulles si une liaison manque : une valeur
négative ne prétend pas mesurer un gain de marche.

Les fichiers `parcours/succes.md` et `parcours/dofus.md` constituent une
lecture linéaire locale : un bloc calculé remplace ses fiches d'origine
dans cette lecture, sans les répéter. Les autres fiches gardent leur
texte, prérequis affichables et ancres de succès de donjon. Les prérequis
d'une quête interne sont projetés juste avant sa propre prise dans la
lecture mutualisée, après les actions nécessaires qui la précèdent.
Les prérequis et le contexte sont des lignes informatives, pas des cases
d'actions à cocher. Les anciens blocs sans cette projection gardent
l'affichage historique. Le parcours
original reste disponible dans `apercu/` si le bloc conditionnel ne
convient pas au personnage. Dans le lecteur commun de revue (#464),
`generated_route_review_cards` exige l'inventaire explicite
`blocs_actions_ordonnes` de l'export éditorial pour le mode optimisé,
même si cet inventaire est vide. L'aperçu compact n'est accepté que sur
demande explicite du parcours de référence (`reference=True`). Dans l'export
éditorial, `reference_block_starts` permet aussi de retenir les fiches originales
d'un ou plusieurs blocs, désignés par leur premier identifiant de quête. Les
autres blocs restent optimisés et contrôlés. Les fiches originales doivent
rester lisibles même lorsque le bloc optimisé est retenu. Aucun repli implicite
ni changement de progression n'est introduit. Le test de
publication synthétique des deux profils traverse désormais cette projection
et sa pagination, sans créer de progression ni d'autorisation. Le lecteur
recoupe aussi l'inventaire natif original, l'ordre calculé/retenu, l'ordre
interne à chaque quête et les haltes avant d'afficher les avertissements
et coordonnées avec le rendu Qt partagé. Le générateur et le lecteur utilisent
une même fonction de présentation pure : la lecture archivée doit reproduire
exactement les libellés, le stock, le contexte, les combats groupés et le
raccord de sortie à partir des preuves fournies. Ces contrôles ne remplacent
pas le rejeu natif du générateur ni la certification des sources. Les sorties sont écrites
atomiquement et leurs empreintes figurent dans le rapport. Le lecteur de production,
ses données et sa progression restent inchangés ; aucune certification
en jeu n'est attribuée. Les objets de quête, acquisitions non simulées, combats de
donjon ou conditionnels, objectifs non localisés, conditions de classe et
fenêtres complexes restent hors de ce calcul automatique ; leurs traitements
spécialisés existants sont conservés. Le gain local de revisites ne démontre ni l'accès serveur, ni un optimum
global au-delà des fenêtres reconnues. Le rapport `recherche` de chaque
bloc distingue le calcul exact du faisceau borné ; les comparaisons
cardinales restent distinctes du gain de revisites.

### Mutualiser les visites de donjon

Le regroupement de deux quêtes reste possible ; trois quêtes peuvent désormais
partager un même combat si les trois preuves de paire concordent sur le boss,
la carte, l'instance exacte, les clés, les prises et les prérequis.
Les conditions de lancement complexes, objets spéciaux et modes de donjon
différents ne sont pas assimilés. Un objectif demandant plusieurs exemplaires
du boss est refusé faute de preuve de la composition du groupe. Chaque
objectif doit encore correspondre au boss, à la salle exacte et aux
paramètres du combat dans le journal compilé au moment du regroupement.
Les dialogues et découvertes préalables recoupés à la carte d'entrée
sont rappelés dans l'ordre du journal de chaque quête, uniquement si
l'objectif correspondant est actif. Une divergence de titre, de type,
de carte ou de boss exclut la proposition ; aucun préparatif arbitraire
n'est déplacé. Les actions d'origine restent présentes. Si le briefing
dépasse 1 000 caractères, la proposition est écartée plutôt que tronquée ;
un groupe concurrent plus court peut être retenu.
Pour deux quêtes, une prise extérieure est admise uniquement sur la même
carte exacte que la première ou si les deux portions cardinales recoupées
jusqu'à l'entrée ont la même longueur que le plus court trajet documenté
dans ce sous-graphe. Les cartes intérieures et les revisites sont exclues.
Le rappel est placé avant le déplacement de la première fiche, indique la
carte exacte de la seconde prise et conserve le parcours original de secours.
La preuve `trajet_de_prise` est rejouée avec le graphe archivé ; une prise
sur la même carte ne prétend pas prouver la liaison jusqu'au donjon.
Pour une paire, les dialogues et découvertes antérieurs au combat peuvent
aussi se trouver sur la carte exacte de prise de chaque quête. La suite
native doit rester carte de prise puis entrée ; une troisième carte, un
retour en arrière, une carte intérieure ou un objet/équipement non simulé
restent exclus. Le briefing annonce le préparatif de la première quête
avant la seconde prise, puis les préparatifs de l'entrée. Le champ
`préparatifs_sur_prise` conserve les identités, genres d'objectifs et cartes exactes
pour le rejeu. Les triples gardent leurs préparatifs et prises suivantes
à l'entrée. Lorsque le premier objectif suivant le boss est sur la carte
de sortie exacte du donjon, celle-ci doit être identique dans les deux
versions du catalogue, hors salles intérieures. Toute la suite de chaque
quête est alors recoupée : dialogues/découvertes sur une seule carte
intérieure commune, puis la sortie, jamais de retour vers une salle.
Les rappels intérieurs précèdent les objectifs après sortie ; ceux-ci
indiquent la carte exacte et ne prétendent pas devoir être exécutés avant
de sortir. Une suite non localisée, un autre type d'objectif ou une
seconde salle intérieure ne suffit pas à prouver ce cas.
Aucun accès serveur, gain global ou temps économisé n'est déduit.
Le rejeu des nouveaux exports conserve les fiches originales et réexamine
toutes les alternatives du catalogue, comme à la génération, au lieu de
réutiliser uniquement la présélection. Le retrait des anciens rappels de
combat reste réservé aux instantanés historiques.
Les options concurrentes sont comparées après vérification des actions de
sortie, des conditions de combat et de la capacité du lecteur. Jusqu'à douze
quêtes par composante, la sélection maximise le nombre de combats potentiellement
mutualisés, puis minimise l'écart de fiches. Au-delà, un choix déterministe
borné est signalé. Les rappels de suite exigent toujours la confirmation du
journal et conservent les actions originales. Aucun combat ni accès serveur
n'est déclaré validé.

Aucune simulation de budget XP ni rappel de mémorisation de Zaap n'est ajouté.
Les récompenses natives Rush restent calculées selon les contrôles ci-dessus.

## Utilisation

Depuis la racine du dépôt, avec Python 3.13 :

```powershell
py -3.13 -m tools.guide_routes bilan --inputs <sources-locales> --snapshot <instantané> --sortie <nouveau-bilan.json>
py -3.13 -m tools.guide_routes generer --inputs <sources-locales> --stable <export-client-PC-3.8.2.5> --sortie <nouveau-dossier>
py -3.13 -m tools.guide_routes regressions --inputs <sources-locales>
py -3.13 -m unittest discover -s tests -p test_guide_routes_dev.py -v
```

Les préparations de stock et l'affectation de récompenses réutilisent
le même contrôle de secteur. Un libellé de zone identique ne suffit pas
si une carte documentée se trouve ailleurs ou si les coordonnées
contredisent ce secteur.

Le bilan relit les deux exports et leurs empreintes, rejoue les contrôles en
mémoire et ne régénère rien. L'inventaire des empreintes doit couvrir les deux
fichiers éditoriaux, les deux aperçus et le catalogue ; les deux lectures
Markdown sont également obligatoires pour le rapport v2 ou dès qu'une
lecture est présente. Un ancien instantané complet sans lecture reste
accepté. Une empreinte manquante, mal formée ou un nom de sortie inattendu
est refusé avant le rejeu, même si les autres empreintes concordent. Les deux corrections historiques de classe sont
rejouées sur une copie : si elles figurent déjà dans l'export, le projecteur
natif doit restaurer exactement les branches et les notes, sans ajouter de
fiche ni modifier l'instantané. Les faits enregistrés sont aussi contrôlés.
Le dossier d'instantané contient `rapport.json`,
`catalogue-jeu.json.gz`, `editorial/` et `apercu/`. Les nouvelles générations
ajoutent `parcours/` (deux lectures linéaires locales). Le rapport version 2
résume les preuves détaillées de combats, de dialogues, de remises, de PNJ et
de déplacements : `détails_catalogue` indique leur chemin dans le catalogue
compressé, `comptes` dénombre les collections, sans les recopier. Le bilan
vérifie ces résumés ; les instantanés historiques restent lisibles.
Il rejoue aussi la projection des blocs d'actions munis d'identités natives
avec `review_cards`, compare exactement la lecture archivée et contrôle que
les actions originales et retenues sont les mêmes. Le bilan par profil
`lecture_actions_natives` distingue les blocs rejoués, les actions recoupées
et les blocs sans identités ; ces derniers restent possibles uniquement dans
les reçus historiques sans le nouveau champ `lecture_actions_natives`.
Toute nouvelle publication exige les deux profils non certifiés et inscrit
les compteurs exacts de chaque profil dans ce reçu. Le bilan refuse la perte
totale d'identités, un ordre d'actions propre à une quête modifié, un préalable
de prise non satisfait ou un écart de compteur. Il recompile les actions avec le compilateur existant et les libellés du
catalogue natif, sans relancer la recherche du meilleur trajet. Il recoupe
les prises, identités, types, paramètres, cartes et quantités, puis rejoue
les conditions de lancement, les stocks à réunir, les consommations,
les objectifs de combat commun et les revisites mesurées. Les dialogues
d'une même étape conservent la chronologie éditoriale recoupée.
Les distances documentées sont recalculées sur le graphe archivé avec le
même calcul borné que lors de la génération. Une liaison inconnue reste
inconnue, jamais zéro ; son sens exact doit déjà figurer dans le parcours
de référence. Un nouveau raccord inconnu est refusé, même si les mesures
archivées sont cohérentes. Le type de recherche (exacte ou faisceau borné)
et l'absence de preuve d'accès serveur ou de gain réel de combat sont
également recoupés. Les totaux des blocs retenus sont calculés par la
même fonction à la génération et au rejeu ; la partition de couverture
enregistrée doit être cohérente avec les fiches et les actions retenues.
Ce contrôle ne répète pas la recherche des fenêtres non sélectionnées.
Il compare aussi les deux formats publiés (aperçu original et Markdown) à
leur projection canonique depuis les fiches éditoriales. Les anciens reçus
restent inspectables ; une empreinte seule ne démontre pas ce recoupement.
Ce contrôle en mémoire ne rejoue ni le solveur natif complet ni le serveur
et ne modifie aucune sortie. Les trois
formats de parcours ont des consommateurs distincts (audit, lecteur,
lecture linéaire) et restent conservés. Les références aux guides spécialisés
sont indexées une seule fois pour les deux sélections finales ; les trajets
cardinaux par profil ne sont calculés qu'après leur réordonnancement.
Le calcul final regroupe les demandes des deux profils par carte de départ,
réutilise une seule lecture des extrémités natives par quête et ne garde pas
en mémoire tous les arbres de navigation. Les chemins retenus et leur ordre
restent identiques ; les raccords absents restent hors mesure. Sur une chaîne
synthétique de 2 400 cartes et 350 quêtes parcourues dans les deux sens,
le pic d'allocations Python mesuré par tracemalloc est passé de 24,896 à
0,502 Mio (Python 3.13.5, même processus et même résultat). La mesure ne
représente pas la RAM totale, la génération native ni le temps gagné en jeu.
La génération exige un export local compatible (manifeste, bundles et langue française, notamment
UnityPy pour les bundles). Elle consulte les sources quêtes, succès et guides
que l'opérateur a installées et peut utiliser avec autorisation. En absence de
sources ou de preuve suffisante, elle ne remplace pas un verrou par une valeur
inventée. Écrire vers un nouveau dossier hors dépôt et hors sources est obligatoire
dans les deux modes.

Les fichiers d'entrée attendus par les différents contrôles figurent dans
`LOCAL_INPUTS` du point d'entrée ; les sources Ganymède, archives du client,
bundles, instantanés, médias et données de jeu ne font pas partie de cette
publication de code. Le socle d'import de #363 n'est pas réimplémenté par la PR.

La commande `regressions` rejoue les tests détaillés du moteur : journal, relais,
coordonnées, chambres, classes, récompenses et conservation des sorties.
Elle attend aussi le dossier de référence et les reçus de contrôle listés
dans `REGRESSION_INPUTS`. Les preuves ou données d'origine restent des
entrées locales autorisées ; la commande n'écrit pas dans ces dossiers.

Le bilan des liaisons entre fiches vérifie les identités de chaque transition
cardinale archivée : elle doit relier deux quêtes adjacentes dans le bon
sens et ne peut compter qu'une fois. Les compteurs doivent être des entiers
non négatifs et respecter le nombre total de transitions. Une liaison
dupliquée, étrangère ou un compteur incohérent est refusé, même si les
empreintes concordent. Les transitions non mesurées restent inconnues ;
les sorties historiques valides conservent leurs résultats.
Lorsque l'index cardinal est absent à la génération, aucun déplacement
n'est archivé. Le bilan accepte cette absence dans le rapport **et** le
catalogue : toutes les transitions entre fiches sont hors mesure, sans
preuve de même carte ni de marche. Une archive présente d'un seul côté,
sans graphe ou sans les deux profils est refusée, et les preuves détaillées
historiques doivent correspondre au rapport. Il ne régénère aucun trajet.
L'import et le rejeu recoupent aussi les directions, mondes, coordonnées
adjacentes, cellules de bord et sorties réciproques du graphe archivé.
Un chemin doit rejoindre la prise native et partir du rendu natif lorsque
celui-ci est directement localisé. Un rendu recoupé par une autre source
reste distinct : l'existence des arcs ne prouve pas à elle seule son ancre.
Le nombre de raccords sur une même carte doit couvrir tous ceux que les
ancres natives prouvent. Un raccord supplémentaire exige une prise connue
et un rendu sans ancre native directe, sans chemin cardinal déjà archivé
pour cette transition. Cette borne laisse la place aux témoins historiques
de rendu, sans considérer une prise inconnue comme un raccord.
Les catalogues compressés, index et reçus JSON utilisent explicitement
UTF-8, y compris si Python suit l'encodage local de Windows.
Ces contrôles ne redécodent pas les bundles et ne prouvent pas l'accès serveur.
Le bilan refuse Python en mode optimisé (-O) afin de conserver les assertions
des contrôles historiques exécutés par le rejeu.
Pour le rapport v2, les repères de parcours par phase sont recalculés à
partir du catalogue natif et des deux parcours. Le bilan compare aussi les
détails archivés (cartes des objectifs, liaisons internes et relais) et les
compteurs du reçu ; une altération des détails ne passe pas avec des
compteurs identiques. Les anciens rapports v1 restent inspectables.

## Mesure de départ et limites

Sur l'instantané PC 3.8.2.5 testé : 784 fiches Ultime et 563 Rush, 3 245 liens
d'ordre et 40 scénarios structurels de classe. Les branches Bellaphone de
« Ça sent le gaz » (après Patt) et « La colère des dieux » (Dame du Lac)
sont produites pour une future génération ; l'instantané n'a pas été modifié.

Les transitions dont au moins une prise native touche Incarnam, Astrub ou
l'île des Wabbits ont le même dénominateur avant et après :

| Profil | Transitions | Même carte ou liaison cardinale candidate, avant | Après |
|---|---:|---:|---:|
| Ultime | 132 | 32 | 40 |
| Rush Dofus | 108 | 16 | 24 |
| Ensemble | 240 | 48 | 64 |

33 références de rendu supplémentaires ont été trouvées sur des transitions
dont la prise suivante est connue (16 Ultime, 17 Rush). Certains rendus
recoupés ne fournissent encore aucune liaison exploitable. Le % du tableau
mesure la **couverture des preuves**, pas les kilomètres ni le temps gagné.
Aucun ordre de fiche n'a été changé. Les cinq fichiers sauvegardés ont la même
empreinte après rejeu.

14 des 19 chaînes de récompense recoupées sont entièrement décodées ; les
334 quêtes obligatoires *identifiées* sont dans les deux profils. Les
conditions non décodées, les traversées spéciales et la recette manuelle
Windows/DOFUS Unity restent à vérifier. Pas de certification FULL ni de
permission de mettre un guide en production.

## Reprise du lot prioritaire de la PR #458

Le périmètre à recetter en premier comprend les 30 raccords Argenté et Cawotte.
La liste de reprise est dans l'[audit éditorial](https://github.com/r9327/Dof-Atlas/pull/458#issuecomment-7701081809).
Le client installé relevé le 14 décembre 2026 est en 3.8.4.8. La génération
et le rejeu intégral restent à exécuter avec l'export PC 3.8.2.5 sous verrou,
les sources locales autorisées et les reçus de référence. Le dépôt
`Dof-Atlas-App` contient l'export runtime Atlas. Les entrées du générateur
viennent du dépôt source et des fichiers locaux documentés ci-dessus.

1. Générer Ultime et Rush au HEAD de la PR avec `generer`, puis contrôler
   leurs sorties avec `bilan` et exécuter `regressions`.
2. Pour chaque raccord prioritaire, vérifier la présence des deux quêtes
   dans le profil, la carte exacte, le PNJ, les autres conditions et l'offre
   du journal. Contrôler notamment la fin de 843 avant la prise de 835 après
   le rendu de 834. Comparer les fenêtres sur ces sorties avant toute
   modification de la fenêtre par défaut.
3. Consigner la recette Windows/DOFUS Unity au SHA exact dans le suivi
   [GROUTE-006](https://github.com/r9327/Dof-Atlas/issues/460). Les tests du
   moteur portent sur des cas contrôlés. Le nombre de raccords natifs
   réellement disponibles et leur gain éventuel restent à mesurer.

### Recoupement des 30 raccords sur le client installé

Le client PC 3.8.4.8 fournit un deuxième contrôle en lecture seule. La
taille et le SHA-1 des tables `quests`, `queststeps`, `questobjectives`,
`mapsinformation` et `npcs` concordent avec le manifeste Cytrus local.
Le relevé utilise l'extracteur natif d'ancres directes et exige le
`Qf` du prédécesseur dans toutes les branches du critère de prise.

| Lot | Candidats éditoriaux | Même carte et PNJ directs | Même carte, PNJ et fin du prédécesseur |
| --- | ---: | ---: | ---: |
| Argenté | 20 | 14 | 14 |
| Cawotte | 10 | 8 | 7 |
| Ensemble | 30 | 22 | 21 |

Pour `834 → 835`, la carte `99746310` et le PNJ `640` concordent. La prise
de `835` exige `Qf=834&Qf=843`. Pour `828 → 830`, les ancres concordent mais
le critère de `830` exige `Qf=829`. Garder ce dernier cas hors des relais
automatiques fondés sur le rendu de `828`. Les huit cas sans paire d'ancres
directes restent à recouper, dont six rendus Argenté de type 9 qui demandent
un témoin indépendant et deux raccords Cawotte dont l'objectif final est
de type 0.

Ces résultats orientent l'ordre des vérifications. La présence dans chaque
profil, l'offre effective du PNJ et la recette des 30 raccords exigent
toujours les nouveaux exports et le client sous verrou.
