# V4-33 — Démarrage et préchargement final

Contrat source : #499. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-30 #533, V4-32 #498. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `launch.py`
- `main.py`
- `app/preload.py`
- `app/startup_preflight.py`
- `app/startup_timing.py`
- `app/distribution/startup_trace.py`

## Stratégie de réalisation
Réutiliser les mesures canoniques et séparer lancement, première peinture, première action acceptée, premier résultat utile et fin preload. Examiner imports, initialisations et I/O avant de changer la séquence. Prioriser ce qui est indispensable au Home; différer uniquement les tâches dont le coût n'est pas reporté au premier clic. Préserver arguments source/EXE, workers, single-instance, sécurité, hors-ligne et startup recovery. Aucun deuxième orchestrateur de démarrage.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan launch.py main.py app/preload.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_main_startup_fast_path tests.test_startup_preloader tests.test_startup_preload_window_visibility tests.test_startup_trace_report tests.test_phase8_preload_benchmark_contract
``
OPTV-001/020/021/033 : vrai EXE froid vers Home utilisable P95 ≤3 s, budgets mémoire et premier résultat utile respectés; comparaison A/B froid/chaud.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #499 demeure l'autorité ; pas de registre d'état parallèle.

## Constat de départ
Le démarrage a deux coûts, mesurés avec `main.py` sur la même machine Linux :
- **À chaque lancement**, 0,8 à 1,4 s pour construire l'icône de la fenêtre : le logo de 1254 × 1254 pixels était détouré pixel par pixel en Python avant que la première fenêtre puisse s'afficher.
- **Au tout premier lancement**, ou après une mise à jour des données, plus de 20 s de préparation des quêtes, passées presque entièrement à repérer chaque fiche dans les fichiers JSON.

## Réalisation
1. `app/ui/splash_image.py` : le détourage travaille par segments de ligne. Règle et résultat inchangés.
2. `app/quest_source_index.py` : deux raccourcis natifs avancent d'un membre simple ou d'une suite de textes et de petits objets à la fois. Ce qui est coupé par la fin du tampon passe toujours par le lecteur d'origine, avec les mêmes refus de fichiers abîmés.

La séquence de démarrage ne change pas : même ordre, mêmes processus, même moment d'affichage de l'Accueil. Rien n'est reporté au premier clic.

| Mesure (Linux, avant / après en alternance) | Avant | Après |
|---|---|---|
| Lancement, caches prêts, jusqu'à l'Accueil visible | 1,36 à 1,98 s | 0,98 à 1,16 s |
| dont application, polices et icône | 0,78 à 1,38 s | 0,26 à 0,47 s |
| Premier lancement, caches vides | 22,3 à 26,5 s | 13,1 à 15,0 s |

Preuves d'identité :
- détourage : mêmes octets sur le logo, le second logo et 3 000 images aléatoires ;
- index : mêmes positions sur les 21 fichiers réels et sur 6 000 JSON aléatoires, dont 868 abîmés, avec des tampons de 1 octet à 64 Kio ; mêmes erreurs.

## Audits OPTV
- **OPTV-001 — squelettes de chargement : sans objet.** Atlas affiche déjà une fenêtre de préparation avec progression réelle (`app/ui/preload_popup.py`), puis un Accueil complet. Un squelette ajouterait un affichage nouveau, hors du périmètre à affichage constant.
- **OPTV-020 — rendu à la construction : équivalent en place.** Les catalogues sont compilés dans des caches locaux par des processus séparés (`app/startup_cache_domain_worker.py`), puis relus aux lancements suivants. Livrer ces caches déjà prêts supprimerait l'attente du premier lancement, mais ils sont liés aux dates et chemins des fichiers installés : changement de format et de distribution, non fait ici.
- **OPTV-021 — scripts tiers différés : en place.** QtWebEngine, les raccourcis clavier et les macros ne sont pas importés au démarrage ; `tests/test_main_startup_import_boundaries.py` le vérifie : il passe, lancé à la main avec pytest, mais la CI ne le lance pas encore (#674). Le retrait de QtWebEngine du paquet est suivi dans #670.
- **OPTV-033 — démarrage et caches :** réalisé ci-dessus. Les quatre temps (fenêtre peinte, action acceptée, premier résultat, fin de préparation) restent tracés par `app/distribution/startup_trace.py`.

## Limites
- Cible « EXE à froid vers Accueil utilisable en 3 s, P95 » : **non déclarée atteinte**. Elle demande le vrai exécutable sous Windows, reporté dans #502. Le tout premier lancement après installation la dépassera : il prépare les caches avant d'ouvrir l'Accueil.
- Les durées Linux ne prédisent pas les durées Windows.
- Progression et stockage du joueur : rien de modifié.
