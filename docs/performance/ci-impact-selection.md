# CI : EXE et benchmarks selon l'impact réel (#590)

Avant, la campagne lourde partait dès 8 fichiers produit modifiés, ou 12
fichiers dont 4 produit. Une PR de progression reconstruisait donc l'EXE, alors
qu'une montée de version de Qt ne le faisait pas.

## Règle

| Impact | Exemples | EXE et campagne |
|---|---|---|
| Packaging | `app/distribution/`, `scripts/windows/`, `DOFUS.bat` | oui |
| Démarrage | `main.py`, `launch.py`, `app/startup*.py`, préchargements | oui |
| Dépendances | `requirements-pyside.txt` | oui |
| Données livrées | `data/` | oui |
| Tout le reste, quelle que soit la taille | services, vues, tests, docs | non |

Une suppression compte comme une modification. Une PR limitée à la CI ou aux
docs garde ses contrôles ciblés : si elle modifie le workflow de l'EXE, l'EXE est
construit, sans la campagne de benchmarks.

À la demande : GitHub, Actions, « Atlas Doctor Complete Benchmark » (campagne et
EXE) ou « Atlas Windows Distribution », sur la branche voulue. Les benchmarks
bornés restent disponibles par commentaire, voir `docs/atlas-tools-on-demand.md`.

## Rejeu sur des PR passées

Ancien et nouveau plan calculés sur les SHA exacts de base et de tête.

| PR | Contenu | EXE et campagne avant | Après | Attente | Calcul cumulé |
|---|---|---|---|---|---|
| #523 (L24) | progression | oui | non | 41,9 → 23,1 min | 81,8 → 34,9 min |
| #562 | Doctor lot 3 | oui | non | 56,4 → 39,5 min | 94,0 → 49,6 min |
| #521 (L23) | SQLite | non, mais 3 benchmarks | aucun benchmark | 21,9 → 21,9 min | 42,0 → 32,8 min |
| #550 | Qt/PySide 6.12.1 | non | oui (dépendances) | plus longue, voulu | plus long, voulu |
| #570 | données de guides | oui | oui (données livrées) | inchangée | inchangé |

Les durées « avant » viennent des jobs GitHub des runs 50847908714, 50829542477
et 50843248608. Les durées « après » sont une projection : mêmes durées de jobs
mesurées, sans les jobs qui ne sont plus sélectionnés. Elles ne remplacent pas
une mesure sur de prochaines PR.

Entre le 30/11 et le 22/12/2026, les PR certifiées avec succès ont une durée
médiane de 56,2 min avec la campagne (7 runs) et de 13,7 min sans (54 runs).

## Défauts attrapés

Sur les 10 campagnes terminées de cette période, aucun job de la campagne n'a
échoué. Les 3 runs rouges ont échoué dans `Domain or Release Validation`, qui
reste exécuté. Dix runs ne prouvent pas que la campagne ne trouvera jamais rien :
elle reste donc obligatoire pour les quatre impacts ci-dessus.

## Passages dépassés

Tout workflow déclenché par une PR annule son passage précédent sur la même PR.
Neuf workflows ne le faisaient pas. Un test refuse un nouveau workflow de PR
sans annulation ; seuls sont exemptés ceux qui ne tournent que lorsqu'on modifie
leur propre fichier.
