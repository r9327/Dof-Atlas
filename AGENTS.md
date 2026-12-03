# Dofus Atlas — démarrage IA

Commencer ici. `AI_ENTRYPOINT.md` porte le protocole; `docs/AI_AGENT_RULES.md`, `ZERO_TRUST_RULES.md`, `DEVELOPMENT_GUARDRAILS.md` sont les autorités. `AI_CONTEXT.md` = navigation, pas lecture intégrale systématique.

Identifier lot, critères et chemins; vérifier HEAD/base/dérive/dépendances. Avant création PR ou changement de rang, lire les règles de numérotation/livraison. Une reprise ne transfère aucun PASS. Localement, travail non trivial :

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <paths> --base-ref HEAD --json --compact --startup
```

--startup regroupe tools.ai_context status (index/dérive), profil indépendant et Doctor; --quality economy/balanced/best si demandé. --include-rules : paquet exact; --received-rules : plages conservées verbatim dans le contexte actif, SHA256 identiques. Préflight distant PR séparé.

Lire status, contrat d'édition, règles, tests, `ai_tool_workflow` et oss_selection. SCOPED_EXACT : toutes plages BEFORE_EDIT et documents non partitionnés; différés AVANT leur action ou modification du comportement couvert. CI/choix des validations/certification modifiés : PHASE_CERTIFICATION.md intégral avant édition. Doute, version inconnue, contexte perdu ou extension : replan et repli complet pertinent. REVIEW/BLOCKED : résoudre avant mutation. Reçu/paquet ≠ autorisation ni preuve de lecture. Ne jamais tronquer de règle obligatoire.

GitHub-only : `docs/doctor-on-demand-pr.md` (dérive, /atlas doctor-plan SHA chemins, artefacts + freshness; /atlas doctor pour tests). Sans reçu exact, lire contrats applicables intégralement; source ≠ exécution. Structure/dépendances/suppression : Graphify exact-SHA et consommateurs selon `GRAPHIFY.md` avant édition; sans preuve, pas de refactor risqué.

Préserver données, identité character:<id>, vérité canonique, comportement, sécurité et permissions. Pas de doublon, régression masquée, faux PASS ni garde-fou affaibli. Diff limité, source/consommateurs/tests inspectés avant patch. Spécialistes : `tools.tool_catalog`, `tools/skills/dofus-atlas-tools/SKILL.md`, `.agents/skills/`, outils autorisés uniquement.

Draft pendant développement; tests ciblés, agent check --run-tests puis agent validate. Relire diff/chaque commit, audit intégré et certification exacte selon `PHASE_CERTIFICATION.md` avant fusion. Respecter Delivery Guard; SCOPED/PASS/NOT_RUN ≠ CERTIFIED. Ne jamais déclarer une phase terminée sans certification PASS du SHA exact.
