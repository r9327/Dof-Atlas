# V4-02 — AI Context et continuité IA

Contrat source : #467. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 (#466 / #503). État : préparation, NOT_RUN.

## Points d'entrée vérifiés dans l'arbre
- `tools/ai_context.py`
- `tools/agent.py`
- `tools/agent_planner.py`
- `tools/agent_task_profiles.py`
- `AI_CONTEXT.md`

## Stratégie de réalisation
Le routeur classe déjà les chemins, propose contexte et tests et produit un handoff. Ne pas inventer une seconde indexation. Observer deux tâches isolées (petit bug et petite feature sans livraison fonctionnelle V4) et une interruption/reprise. Réutiliser les profils et le reçu compact #448, l'index Git et #438. Identifier où un chemin module est classé trop large avant correction; traiter uniquement ces cas, puis vérifier chemins inconnus, dérive et conflit d'écriture. Conserver les règles de lecture exact-SHA; le contexte réduit ne doit pas supprimer les règles obligatoires.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/ai_context.py tools/agent.py tools/agent_planner.py --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_ai_context tests.test_agent_checkpoint tests.test_agent_plan_cli tests.test_agent_scope_tests
```
Comparaison des fichiers lus, taille du contexte, commandes, temps setup/dev/tests/CI, reprise <2 min et >70% temps actif dev comme cibles, pas des PASS. OPTV-013/039; contributeur 037/040.

Les chemins et tests sont des candidats issus de l'inventaire Git, non un reçu Doctor ni une preuve de couverture. Revalider HEAD, dépendances, consommateurs et règles avant édition ; ajuster le lot au plan réel, utiliser Graphify exact-SHA pour toute opération structurelle. Les tests ne sont pas exécutés à ce stade. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #467 demeure l'autorité ; pas de registre d'état parallèle.
