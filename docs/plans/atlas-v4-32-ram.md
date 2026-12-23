# V4-32 — RAM, caches et fuites mémoire résiduelles

Contrat source : #498. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-09 #511, V4-19 #521, V4-23 #526, V4-29 #532, V4-30 #533, V4-31 #534. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `tools/benchmark_phase8_memory.py`
- `main.py`
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `tools/atlas_doctor_lib/ram_forensics.py`

## Stratégie de réalisation
Reprendre le sampler canonique et vérifier cohérence snapshots/high-water. Mesurer les cycles 10/20/50, repos stabilisé, mémoire native Qt, caches d'images et process-tree, avec charge DOFUS séparée. Corriger les rétentions résiduelles prouvées via les propriétaires de widgets, signaux, workers et caches; aucune purge des données utilisateur, aucun GC forcé pour dissimuler une fuite. Conserver fidélité Unity, ressources locales et état léger des pages. La mesure doit distinguer mémoire retenue, RSS et pic de processus enfants.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/benchmark_phase8_memory.py main.py app/modules/encyclopedia/views/encyclopedia_page.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_phase8_memory_benchmark_contract tests.test_phase8_lifecycle_extended_contract tests.test_atlas_window_runtime_cleanup tests.test_atlas_lifecycle_soak
``
OPTV-034/036/038 : Home ≤70 Mio, pic arbre ≤180 Mio, zéro fuite confirmée, A/B même environnement, recette Windows réelle.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #498 demeure l'autorité ; pas de registre d'état parallèle.

## Constat de départ
Mesures Windows de la CI, code source, sur la PR #528 (`381b62e4`) :

| Mesure | Relevé | Cible V3 |
|---|---|---|
| Accueil stabilisé au démarrage | 76,8 à 79 Mio | 70 Mio |
| Atlas après visite de tous les écrans | 106 à 132 Mio | — |
| Pic de l'arbre de processus | 214 à 224 Mio | 180 Mio |

Le pic arrive au tout premier lancement, quand un processus temporaire prépare les caches : il prenait 128 Mio à lui seul.

## Réalisation
1. **Préparation des caches sans grande table en mémoire.** Pour retrouver un texte dans le fichier de langue, ce processus gardait la position de chaque texte dans un dictionnaire, environ 80 Mio. Les positions vont maintenant directement dans l'index SQLite, qui existait déjà. Code : `app/quest_source_index.py`, `app/quest_catalog_details.py`, `memory_bound_achievement_provider.py`.
2. **Sources Python oubliées en mémoire.** PySide lit le code source de chaque module importé et le laisse dans le cache standard `linecache`. Ce cache est vidé une fois au démarrage ; Python relit un fichier s'il doit afficher une erreur. Sans effet attendu sur l'exécutable, qui n'embarque pas ces fichiers.

| Mesure (Linux, même machine, cache vide) | Avant | Après |
|---|---|---|
| Pic du processus Quêtes | 154,7 Mio | 65,1 Mio |
| Pic du processus Succès | 133,8 Mio | 49,9 Mio |
| Pic du processus Guides | 42,4 Mio | 42,5 Mio |
| Durée Quêtes / Succès / Guides (une série) | 24,8 / 2,3 / 3,7 s | 22,7 / 1,8 / 3,6 s |
| Accueil, lancement depuis les sources (3 séries identiques) | 113,4 Mio | 108,5 Mio |

La mesure Windows après changement est celle de la CI de cette PR. Aucun gain Windows n'est annoncé ici.

**Contenu inchangé** : les caches produits à froid avant et après ont été comparés un par un ; seuls les dates de fichiers et l'identifiant de génération diffèrent. Les 1 976 fiches Quêtes sont identiques.

## OPTV-034 — images et caches
- Tous les caches du code ont une limite explicite (`lru_cache` borné, `OrderedDict` purgé, dictionnaires de module plafonnés à 4, 8 ou 96 entrées). Seule exception : le cache des noms de Succès, qui a une entrée par dossier de données, donc une seule.
- Images décodées : cache unique borné en taille et en nombre (`image_service.py`). Conversion des PNG en WebP sans perte : reportée après la V4, #668.

## OPTV-036 — fuites et cycles
Mesuré juste avant les deux changements ci-dessus. Vraie fenêtre, vraie boucle Qt, 50 allers-retours vers l'Accueil par écran, relevés à 10, 20 et 50, pour 13 destinations : Craft, Organizer, Almanax, Équipement, Scan Monde, Réglages, et les sept onglets de l'encyclopédie.

- Widgets : aucun de plus entre le premier relevé et le cinquantième aller-retour, sur chaque destination.
- Objets Python : moins d'un objet par aller-retour, compteurs de la mesure compris.
- Mémoire : stable à 1 ou 2 Mio près une fois l'écran ouvert.
- Fils d'exécution : aucun de plus au fil des cycles.
- Aucun ramassage forcé ajouté. Le relevé compte les objets avant et après ramassage : un objet d'écart au plus après 50 cycles.

La fuite trouvée sur la page Guides a été corrigée en V4-29.

## Limites
- Cibles Accueil 70 Mio et arbre 180 Mio : non déclarées atteintes. À lire dans la CI, puis sur le vrai exécutable (#502).
- Stress de plusieurs heures et vrais clients DOFUS : NOT_RUN, #502.
- Progression et stockage du joueur : rien de modifié. Les caches concernés se reconstruisent seuls.
