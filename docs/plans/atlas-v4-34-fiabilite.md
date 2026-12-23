# V4-34 — Fiabilité et robustesse globale

Contrat source : #500. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-20 #523, V4-30 #533, V4-32 #498. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `app/core/json_store.py`
- `app/core/progress_coordinator.py`
- `app/network/application_coordinator.py`
- `app/distribution/user_data.py`
- `app/distribution/health.py`

## Stratégie de réalisation
Valider les incidents sur fixtures isolées: disque plein, lecture seule, accès refusé, verrou, interruption d'écriture, générations JSON/INI, migration, restauration et concurrence. Corriger les causes racines chez les propriétaires, sans changer l'identité, progression, données ni comportement hors-ligne. Coordonner #431 et les contrats natifs existants. Vérifier parcours Windows, clavier, focus, accessibilité et DPI 100/125/150/200; ne pas assimiler un test offscreen à une réception DOFUS.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/core/json_store.py app/core/progress_coordinator.py app/network/application_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_json_store tests.test_network_runtime_stop_lifecycle tests.test_distribution_user_data tests.test_distribution_first_boot_recovery tests.test_shell_reliability
``
OPTV-041 et contributeur 039/036 : preuves de restauration relues, absence de perte, parcours et charge réels au SHA exact, limites documentées.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #500 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Trois correctifs de #431, repris parce qu'un test les prouve sans DOFUS :

1. **Retour arrière d'une mise à jour** (`app/distribution/install.py`). Après une mise à jour ratée, l'ancienne version pouvait hériter de la taille et de l'empreinte de la version ratée, puis être refusée au lancement suivant. Les informations de version sont maintenant remplacées en bloc. Des informations anciennes invalides bloquent le retour arrière sans rien modifier.
2. **Repères de métier** (`app/craft_preload.py`, `app/pages/craft_leveling_dialog.py`). Le bouton « + » retrouvait l'objet par son nom ; 9 objets fabricables partagent leur nom avec un autre objet du jeu. L'identifiant officiel est utilisé. Une quantité invalide n'est plus transformée en 1. La fenêtre sort de `craft_page.py`, qui passe de 1 410 à 1 336 lignes.
3. **Garde des clics envoyés par Atlas** (`app/core/runtime_state.py`). Recharger les raccourcis pendant une macro ne lève plus cette protection. Seuls la fin de la macro et Stop le font.

## Incidents vérifiés
| Incident | Preuve |
|---|---|
| Atlas tué pendant une écriture | nouveau : vrai processus tué, aucune quête confirmée perdue, fichier non verrouillé |
| Disque plein au milieu d'une écriture | nouveau : ancien fichier intact, aucun reste, écriture suivante correcte |
| Fichier tronqué, puis sauvegarde remise en place | nouveau : refus, copie gardée, progression retrouvée |
| Accès refusé, fichier tenu par un antivirus | `test_achievement_compact_process_lock`, `test_distribution_smart_update`, `test_distribution_install_location` |
| Plusieurs Atlas sur la même progression | `test_progress_interprocess_locking`, `test_progress_concurrent_instances` |
| Schéma invalide, instantané périmé | `test_critical_json_schema`, `test_core_shared_state` |
| Retour arrière d'installation | nouveau : `test_install` |

Aucun format de stockage ne change.

## Non repris de #431
À décider par le propriétaire, car seul le jeu réel peut les valider : nouveaux délais des vitesses, durée d'appui sur Espace, changement de mode Macro/Mirror sans arrêt, Mirror gardé armé après un changement de vitesse.

## OPTV-041 et limites
PC modeste, DPI 100 à 200 %, 1/4/8 fenêtres, focus, clavier et sessions longues avec DOFUS : NOT_RUN, reportés dans #502. Les tests hors écran ne remplacent pas cette recette.
