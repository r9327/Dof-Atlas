# Dofus Atlas — carte pour les agents

À consulter au besoin, pas une lecture obligatoire. `AGENTS.md` ouvre, `AI_ENTRYPOINT.md`
porte le protocole.

## Quelle doc pour quel sujet

| Sujet | Doc |
|---|---|
| Dossiers et règles de structure | `docs/architecture.md` |
| Interface | `docs/ui.md` |
| Guides | `docs/guides.md` |
| Organizer, macros, Miroir | `docs/organizer.md` |
| Données, sauvegardes, réseau | `docs/donnees.md` |
| Tests, CI, certification | `PHASE_CERTIFICATION.md` |
| Livrer une PR | `docs/delivery/DELIVERY_GUARD.md` |
| Outils et commandes | `docs/outils.md` |
| Publier l'app | `docs/distribution.md` |
| Mémoire et vitesse | `PERFORMANCE_GUARDRAILS.md` |
| Structure et consommateurs | `GRAPHIFY.md` |

Lire seulement la doc du sujet touché. Mettre à jour cette doc dans la même PR, au lieu
d'en ajouter une. Priorités et feuille de route : issue #671.

## Boucle de travail

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <chemins> --base-ref HEAD --json --compact --startup
```

Puis `agent check --run-tests`, puis `agent validate`. Lire `ai_tool_workflow` : ce qui est
recommandé n'est pas exécuté. Outils : `tools.tool_catalog` et
`tools/skills/dofus-atlas-tools/SKILL.md`.

## Se repérer

```powershell
py -3.13 -m tools.ai_context route <chemins>   # domaine, docs et tests utiles
py -3.13 -m tools.ai_context drift             # chemins sans propriétaire
py -3.13 -m tools.ai_context handoff --base-ref <base> --objective "..." --next "..."
```

Ces réponses orientent. Elles ne remplacent ni la lecture du code ni la recherche des
consommateurs.
