# V4-04 — Module Lifecycle

Contrat source : #469. Base intégrée : `6972d07cd0e579eb5604c24cfddda2402a044ebe` (#505 et #510 intégrées). État : consolidation ciblée implémentée, preuve locale, recette humaine NOT_RUN.

## Points d'entrée vérifiés dans l'arbre
- `main.py`
- `app/preload.py`
- `app/background_work.py`
- `app/modules/encyclopedia/views/encyclopedia_page.py`

## Stratégie de réalisation
Le shell reste le propriétaire des états : factory/placeholder (froid), page/widgets chargés (résident), préparation demandée (pending), widget courant (actif). Aucun second gestionnaire ni cache. `show_page` et le callback différé réutilisent désormais la même finalisation ; chaque demande porte une génération pour ignorer les callbacks d'anciennes demandes, même vers le même nom. Ne pas modifier le propriétaire de la création/destruction, ni libérer le récepteur pendant une I/O.

## Lot livré
Trois défauts reproduits en rouge sur la base locale `6e4488f21c03c19a4b01d3c2476f985730892ae9` : une factory dont la préparation aboutit synchroniquement reste pending ; la fin d'une demande annulée vers la même page détourne la navigation ; un callback synchrone suivi d'un retour booléen true active deux fois. Le commit `f2ebf86ef8c4d6046ef8d0e9a98ec1387920fe2c` consolide la validation de la demande courante, maintient la factory différée et empêche son exécution après fermeture. Le chemin de libération existant, les pages résidentes Organizer/Almanax, le rafraîchissement du personnage et l'hibernation prudente de Carte Monde ne changent pas.

## Vérification structurelle et fonctionnelle
- Doctor structurel READY/HARD, Graphify 0.9.72 EXACT/PASS avant (24 554 nœuds, 69 796 liens) puis après (24 574 nœuds, 69 791 liens) sur les deux SHA de code ci-dessus. Autour de `main.py` : 81 liens confirmés sur deux niveaux, zéro relation incertaine ni propriétaire manquant. Consommateurs contrôlés dans tests shell, cycle de vie, chargement, carte et caractérisation.
- Python 3.13, Qt 6.12.0 hors écran, 27 sources Doduda 3.7.10.10 vérifiées. Base : 124 tests de référence PASS ; candidat : 200 tests PASS sur la suite élargie, un échec préexistant identique reproduit sur base (test source `test_shared_manual_card_does_not_materialize_lines_before_sections`, hors périmètre Guide). Aucun skip ni correction hors lot. Doctor agent check ciblé PASS, Ruff NOT_AVAILABLE. Les cinq nouveaux tests incluent arrêt avant callback et 50 cycles réels Équipement/Home avec vérification de la destruction Qt, de la taille de pile et des registres, sans GC forcé.

```powershell
py -3.13 -m pytest -q tests/test_atlas_window_runtime_cleanup.py tests/test_atlas_lifecycle_soak.py tests/test_phase8_lifecycle_extended_contract.py tests/test_world_scan_async_loading.py tests/test_pyside_shell.py tests/test_application_runtime_characterization.py tests/test_memory_policy_contract.py tests/test_functional_preload_v2.py tests/test_shell_reliability.py
```

## Mesure avant/après
Quatre processus séparés A/B/A/B (A = base locale ci-dessus, B = commit de code) ; même hôte Linux, Qt hors écran, vraies pages Équipement et Home, startup/tray neutralisés, nettoyage Qt DeferredDelete sans appel explicite à GC Python. Échantillon chaque cycle, sans sous-processus ; RSS arbre en Mio, latence p50 en ms. Pas de mesure EXE ou DOFUS, pas de prétention à un gain.

| SHA | RSS départ | RSS cycles 10 / 20 / 50 | Pic arbre échantillonné | Ouverture p50 | Home p50 |
|---|---:|---:|---:|---:|---:|
| A1 | 87,94 | 89,39 / 89,41 / 89,45 | 89,45 | 0,664 | 0,759 |
| B1 | 86,58 | 87,95 / 87,96 / 88,04 | 88,04 | 0,699 | 0,867 |
| A2 | 86,54 | 87,91 / 87,93 / 87,99 | 87,99 | 0,692 | 0,779 |
| B2 | 86,51 | 87,87 / 87,90 / 87,98 | 87,98 | 0,741 | 0,891 |

9 widgets dans la pile, 1 thread, 0 wrapper de page libérée encore vivant aux cycles 10/20/50 dans chaque processus. Croissance RSS entre 10 et 50 de 0,06 à 0,11 Mio seulement. Les latences du candidat sont légèrement supérieures (moins de 0,12 ms sur ces essais) ; d'autres traitements ne sont pas mesurés. Les budgets globaux V3 et les performances de tous les modules ne sont pas établis par cette mesure.

## OPTV-007 : jobs non bloquants
`app/preload.py::StartupPreloader.run` exécute les tâches dans un Thread et publie status/done/error ; `main.py::AtlasWindow.start_preload` centralise les travaux Quest/Encyclopédie/Craft hors Qt, la mise à jour passe par la queue de résultats et `collect_preload_result`. `app/background_work.py::background_io_priority` conserve la priorité native Windows du worker. La cartographie (`app/ui/world_scan_panel.py`) garde sa génération de chargement, son signal de fin et interdit l'hibernation pendant I/O ; contrats testés sans les modifier. La consolidation du shell évite les activations obsolètes, ne crée aucun worker et ne prétend pas rendre la construction Qt asynchrone ou tous les jobs instantanés. Les temps des vrais préchargements et le coût I/O Windows restent à mesurer par les propriétaires concernés.

La recette humaine ATV4-044 est non exécutée, suivie dans #502/#539. Les validations hôte, certification FULL et publication sont distinctes ; aucun PASS natif ni objectif V3 global n'est revendiqué.
