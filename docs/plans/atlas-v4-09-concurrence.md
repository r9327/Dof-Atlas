# V4-09 — CPU, workers et concurrence

Contrat source : #474. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-04 #506, V4-07 #509, V4-08 #473 (PR #510), toutes fusionnées ; reprise sur `main@673e186a`. État : implémenté ; recette Windows ATV4-094 NOT_RUN (#502).

## Points d'entrée candidats
- `app/background_work.py`
- `app/preload.py`
- `app/startup_cache_domain_worker.py`
- `main.py`

## Stratégie de réalisation
Identifier les workers par propriétaire, durée de vie et source du déclenchement; mesurer avant de modifier. Prioriser travail visible, annulation des demandes dépassées, limitation de concurrence et livraison déterministe du résultat. Préserver les frontières des hooks Windows et de capture; pas de pool universel spéculatif. Ne pas traiter les optimisations de démarrage final (V4-33) ni la RAM finale (V4-32) ici. Mesurer CPU repos et gel Qt, comparer après chaque correction.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/background_work.py app/preload.py app/startup_cache_domain_worker.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_startup_preloader tests.test_atlas_window_runtime_cleanup tests.test_encyclopedia_cold_worker_release tests.test_runtime_hook_lifecycle
```
OPTV-016/036; stress, stop/restart, callbacks obsolètes, CPU et latences mesurés; zéro gel >100 ms cible finale.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #474 demeure l'autorité ; pas de registre d'état parallèle.

## Inventaire des workers (exact-SHA)
| Worker | Propriétaire | Concurrence | Annulation / fin |
|---|---|---|---|
| `DofusAtlasPreload-<tâche>` (`main.py` `start_preload`) | AtlasWindow | une seule tâche lourde à la fois ; les autres réessaient par minuteur (180/250 ms) | builder non coopératif : non annulable en cours ; résultat collecté par `preload_poll_timer` (120 ms, arrêté dès qu'aucune tâche ne charge) |
| `DofusAtlasQuestImage` (`guides_view.py`) | vues Guides | `ThreadPoolExecutor` 4 | future annulée à la destruction du widget, `shutdown(cancel_futures=True)` à la sortie |
| Hooks clavier/souris, capture réseau, `AtlasRuntime` | runtime | un thread par service | démarrés après préchargement, arrêtés au `stop` ; frontière préservée (non modifiée) |
| `atlas-download` (`release_client.py`), `atlas-updater` | distribution | borné par `workers` | hors périmètre UI |
| `StartupPreloader` (`app/preload.py`) | — | — | non appelé en production (`run_startup_preload` gardé par `test_performance_guards`) ; laissé tel quel, pas de suppression sur graphe seul |

**OPTV-016 (parallélisme indépendant)** : sur Atlas, les préchargements lourds sont volontairement sérialisés (RAM/CPU bornés, budgets V3) ; seul l'I/O indépendant et léger est parallèle (décodage d'images 4 workers, téléchargements de release bornés). Aucun nouveau parallélisme n'est introduit : un pool universel augmenterait le pic mémoire sans gain mesuré. État : audité, sans action supplémentaire justifiée.

## Défaut prouvé et correction
- **Constat** : ouvrir Craft (ou Quêtes) déclenche un préchargement « utilisateur ». En revenant à l'Accueil avant la fin, la tâche restait dans `preload_user_tasks` : priorité Windows normale conservée pour un travail abandonné, préchargements de fond reportés, et `start_runtime` (raccourcis, macros) reporté toutes les 250 ms jusqu'à la fin du chargement Craft. Reproduit sur la vraie `AtlasWindow` (builder Craft bloqué) : 5 reports en 1 s, runtime démarré seulement après la fin du chargement.
- **Correction** : `main.release_abandoned_preload_priority` (appelée par `switch_to_page`) retire la priorité utilisateur des tâches dont la page propriétaire (`PRELOAD_USER_PAGES` : craft→Craft, quests/encyclopedia→Quetes) n'est ni visible ni en attente ; la priorité de réessai associée repasse à fond. `app/background_work.py` enregistre aussi les workers démarrés en premier plan (`background_io_priority(foreground=True)`) et `release_preload_user_priority` rétrograde le worker encore actif (`demote_background_thread`, symétrique de la promotion). Le chargement continue (résultat conservé pour le retour), il cesse seulement de passer devant.
- Après correction, même scénario : 0 report, runtime démarré sur l'Accueil.

## Preuves locales (Linux offscreen, proxy de boucle Qt)
Bench maison sur la vraie fenêtre (profil de dev isolé, préchargement complet, 4 cycles Craft/Quêtes/Équipement/Carte/Almanax/Accueil, minuterie Qt 10 ms, échantillonneur de pile à 90 ms) :
- Avant / après : aucun gel ≥ 100 ms en navigation (max 89,6 / 97,8 ms, première ouverture à froid) ; démarrage max 102,6 / 89,1 ms, attribué à l'import du module Organizer (V4-33, hors lot) ; CPU au repos 1,2–1,9 % avec la sonde de mesure active (la sonde elle-même pompe Qt toutes les 5 ms : ce chiffre n'est pas le CPU repos d'Atlas).
- Stress : 3 × (60 changements de page sans attente pendant le préchargement, fermeture pendant le chargement, réouverture) : aucune exception, aucun worker restant 3 s après fermeture, un seul gel de 101,5 ms au premier lancement à froid (même ordre avant correction : 97,4 ms).
- Limites : priorité de thread Windows non exerçable sous Linux (testée par simulation) ; le préchargement Craft échoue hors réseau dans ce conteneur (`api.dofusdu.de` bloqué), donc le gain réel dépend de la durée Craft sur Windows ; aucune annulation coopérative des builders (hors lot) ; zéro gel > 100 ms reste une cible non certifiée.
- Tests : `tests/test_shell_reliability.py` (3 nouveaux), `tests/test_phase8_preload_priority_memory.py` (3 nouveaux) ; mutation (fonction désactivée et rétrogradation supprimée) → 4 échecs. Suites candidates du plan OK.
