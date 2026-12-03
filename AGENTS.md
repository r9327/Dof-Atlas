# Dofus Atlas — démarrage IA

Commencer ici. `AI_ENTRYPOINT.md` porte le protocole détaillé; `docs/AI_AGENT_RULES.md`, `ZERO_TRUST_RULES.md` et `DEVELOPMENT_GUARDRAILS.md` restent les autorités. `AI_CONTEXT.md` est une carte de navigation, pas une lecture intégrale systématique.

Identifier le lot, les critères et les chemins; vérifier HEAD, base, dérive et dépendances. Une reprise ne transfère jamais un PASS. Localement, pour un travail non trivial :

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json --compact --startup
```

--startup regroupe tools.ai_context status (index/dérive) et le profil; --quality economy/balanced/best si demandé. Préflight distant PR séparé. Respecter la qualité demandée; adapter les chemins et le flag structurel au lot. Lire status, contrat d'édition, règles, tests et `ai_tool_workflow`. Le reçu `rule_receipt.reading_route` n'autorise aucune écriture à lui seul. Si SCOPED_EXACT, lire chaque plage BEFORE_EDIT entière et les autres documents intégralement; lire les plages différées avant leur action ou toute modification du comportement qu'elles régissent. CI, sélection des validations ou certification modifiées : lire PHASE_CERTIFICATION.md en entier avant édition. En cas de version, scope, comportement, règle ou preuve inconnus, élargir/replanifier et lire le contrat complet. REVIEW/BLOCKED : résoudre avant la mutation concernée. Ne jamais tronquer une règle obligatoire. Réutiliser uniquement le texte complet encore disponible dans le contexte actif, avec SHA256/plages exacts; aucune preuve ancienne transférée.

GitHub-only : utiliser la procédure exacte de `docs/doctor-on-demand-pr.md` (préflight divergence, /atlas doctor-plan SHA chemins, rapport + freshness; /atlas doctor pour les tests). Sans reçu de sections exact, lecture complète des contrats applicables; ne pas prétendre avoir exécuté un plan local. Pour structure/dépendances/suppression, Graphify exact-SHA et inspection des consommateurs selon `GRAPHIFY.md` sont obligatoires avant édition; absence de preuve = pas de refactor risqué.

Préserver données utilisateur, identité character:<id>, sources canoniques, comportement, sécurité et permissions. Pas de doublon, régression masquée, faux PASS ou contrôle affaibli. Limiter le diff, vérifier source/consommateurs et tests avant patch. Pour spécialistes, catalogue `tools.tool_catalog`, `tools/skills/dofus-atlas-tools/SKILL.md`, `.agents/skills/` et seuls outils autorisés.

Draft pendant le développement; tests ciblés puis agent check --run-tests et agent validate selon le protocole. Relire le diff et chaque commit, audit intégré et certification du SHA exact selon `PHASE_CERTIFICATION.md` avant fusion. Respecter Delivery Guard, ne pas sauter de preuve, ni confondre SCOPED/PASS/NOT_RUN avec CERTIFIED. Ne jamais déclarer une phase terminée sans certification PASS du SHA exact.
