# Dofus Atlas — point d’entrée pour les agents

Commencer par `AI_ENTRYPOINT.md`. Le contrat permanent complet est dans
`docs/AI_AGENT_RULES.md`. Lire les règles sélectionnées par Doctor et les
`AGENTS.md` imbriqués applicables avant de modifier le dépôt. Le contrat
permanent comprend `ZERO_TRUST_RULES.md` et `DEVELOPMENT_GUARDRAILS.md`.

Pour une tâche non triviale, lancer `py -3.13 -m tools.ai_context status` et
consulter `AI_CONTEXT.md`. Vérifier HEAD, base et dépendances à la reprise
d’une PR. Suivre le profil de travail et le protocole Doctor décrits dans
`AI_ENTRYPOINT.md`, à commencer par :

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json
```

Lire le contrat d’édition, le reçu des règles et `ai_tool_workflow`. Un
statut REVIEW ou BLOCKED exige de résoudre la cause avant la mutation
concernée. Pour un travail structurel, construire et examiner le graphe du
SHA exact selon `GRAPHIFY.md`. Replanifier si le périmètre change.

Préserver les données utilisateur, les comportements existants et les
garde-fous. Respecter le périmètre autorisé. Suivre la cadence Draft et
les contrôles ciblés du dépôt pendant le développement. Avant la fusion,
relire chaque commit et le candidat intégré, puis vérifier les preuves du
SHA exact selon `PHASE_CERTIFICATION.md`. Réserver les mentions CERTIFIED
et « phase terminée » aux états établis par ce contrat.

Pour les outils, suivre `tools/skills/dofus-atlas-tools/SKILL.md` et le
catalogue canonique. Les compétences spécialisées sont sous `.agents/skills/`.
