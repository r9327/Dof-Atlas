# V4-30 — Atlas Integration

Contrat source : #496. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-10 #512, V4-11 #513, V4-14 #516, V4-17 #519, V4-21 #524, V4-22 #525, V4-27 #530, V4-28 #531, V4-29 #495. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `main.py`
- `app/pages/home_page.py`
- `app/core/progress_coordinator.py`
- `app/network/application_coordinator.py`
- `app/modules/encyclopedia/services/link_service.py`

## Stratégie de réalisation
Les PR précédentes doivent rester intégrées et utilisables au fil des fusions. Ce lot ne reconstruit pas Atlas depuis plusieurs applications: vérifier les raccords réels restants du shell, les liens d'entités, les transitions, la progression, les personnages et les données partagées. Conserver Organizer et ses contrats actuels; vérifier son propriétaire distinct, aucun transfert de branche implicite. Éviter les adaptateurs de compatibilité supplémentaires; si le raccord fonctionne déjà, conserver le code. Une anomalie propre à un module retourne à son propriétaire plutôt que d'élargir ce lot.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/pages/home_page.py app/core/progress_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_pyside_shell tests.test_shell_reliability tests.test_quest_detail_navigation tests.test_atlas_doctor_app_ui_smoke
``
Smoke de chaque module et parcours croisés, fixtures de progression, profils et réseau; identité, navigation, erreurs et comportement inchangés. Contribue OPTV-039/041/043.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #496 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Les raccords entre modules fonctionnent déjà ; le lot reste petit et n'ajoute ni couche ni adaptateur.

- **Imports internes contrôlés.** Atlas charge beaucoup de modules tard, dans la fonction qui en a besoin. Un nom déplacé n'y échoue qu'à l'exécution, parfois dans un processus séparé : c'est arrivé en V4-25, sur la préparation du cache Guides. `tests/test_internal_imports_resolve.py` vérifie maintenant chaque import interne de `main.py` et `app/`, ainsi que chaque module nommé dans une chaîne.
- Seul défaut trouvé par ce test : une annotation de type dans `home_page.py`, sans effet à l'exécution. Corrigée.
- **Lien Guide → Quête.** `navigate_to_entity("quest", …, source="guide")` plantait depuis un guide optimisé si la page à trois colonnes n'avait pas encore été créée. Elle est maintenant créée à ce moment. Aucun clic actuel ne passe par là : les fiches utilisent `guide_gps`, vers l'onglet Quêtes.

## Preuves
Vraie fenêtre, vraies données, Linux hors écran :
- les 9 pages ouvertes deux fois ;
- 25 tours au hasard : quête → succès → guide → quête depuis le guide → onglet Quêtes → retour au guide → accueil → autre module → Encyclopédie. 270 vérifications, 0 échec, 0 exception, page Encyclopédie libérée à chaque retour à l'accueil.

Progression par personnage, écritures concurrentes et réseau : déjà couverts par les tests existants, code inchangé.

## Points d'audit
- Cycle d'imports réseau à trois fichiers : il n'existe que pour les annotations de type (`TYPE_CHECKING`). Aucun effet à l'exécution, laissé tel quel.
- `app.constants` importé par 94 fichiers et imports de `app/` par `tools/` : un vrai chantier d'architecture sans effet pour le joueur. Reporté après la V4 (#582, #584).
- `load_all` vide avec l'exécutable (#665) : aucun écran ne s'en sert. Le contrat des guides passe par `compact_name_index` ; le reste est appelé par des outils de développement.
- Fond flouté de l'Organizer lu à une mauvaise position : noté dans #669 pour le lot UI, car la correction change l'affichage.

## Limites
Aucune preuve OPTV-039/041/043 déclarée, aucun gain annoncé. Progression et stockage : rien de modifié. Recette Windows : NOT_RUN, reportée dans #502.
