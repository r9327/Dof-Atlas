# Rapport d'échec des PR : rejeu sur 75 certifications rouges

Rejeu de `tools/ci_failure_report.py` sur les 75 dernières Phase Certification de
PR en échec dont les journaux existaient encore le 23/12/2026 (#628). Les jobs et
les journaux sont ceux de GitHub ; le graphe des jobs est celui du commit testé.

| Mesure | Valeur |
|---|---|
| Jobs rouges | 313 |
| Présentés comme causes | 80 |
| Présentés comme échecs en cascade | 233 |
| Jobs rouges absents du rapport | 0 |
| Tests en échec retrouvés, avec leur message | 83 sur 83 |

Première ligne du commentaire :

- 17 fois un test, son fichier et sa ligne ;
- 55 fois une étape et son message d'erreur ;
- 3 fois « Cause non certaine ».

Étape la plus souvent en cause : `Fail fast on PR whitespace and stale AI context`,
40 fois sur 75 (index IA périmé). `agent check --run-tests` peut l'éviter avant le push.

## Cas non reconnus, et pourquoi

- **3 causes non certaines.** Le job dit seulement « Modular tests BLOCKED » après
  une suite réussie : la raison est dans un artefact, pas dans le journal. Le
  rapport donne l'étape et le lien, et annonce le doute.
- **1 message peu parlant.** L'étape `Plan exact-SHA test scope` finit par un
  rapport JSON ; le rapport en cite la dernière ligne utile et le lien.
- **2 commits absents du clone.** Leur graphe de jobs a été lu dans `main`.

## Limites

Ce rejeu porte sur Phase Certification seule. Les autres workflows d'une PR et la
publication du commentaire sont couverts par des tests, avec une fausse API ; le
premier commentaire réel se vérifie après la fusion.
