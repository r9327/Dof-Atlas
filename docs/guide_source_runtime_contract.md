# Imported Guide runtime contract — PR #363 / Phase 0

Status: **architecture and synthetic proof only**. No source guide is
automatically installed, registered or certified. This document defines the
runtime boundary for the eventual one-by-one certified import.

## Priorité des décisions actuelles

Le [plan de clôture](guides/ATLAS_GUIDE_CONFORMITY.md#plan-actif-de-clôture--4-décembre-2026)
applique la décision du 3 décembre. La PR #363 couvre la qualification du
socle puis le seul pilote Cawotte. Les preuves fonctionnelles de chargement
différé, de libération au retour à l'accueil et de non-régression font partie
de la qualification. Les mesures RAM/latence relèvent de #367/#366. Les 94
autres guides seront traités un par un après fusion.
[Contrat #361](https://github.com/r9327/Dof-Atlas/issues/361),
[recette #362](https://github.com/r9327/Dof-Atlas/issues/362),
[suivi #451](https://github.com/r9327/Dof-Atlas/issues/451).

**Décision du 4 décembre (#363/#361/#362).** Le diagnostic développeur isolé et la livraison du code ne nécessitent plus de justificatif externe de licence. Les contrôles de provenance, intégrité, conformité indépendante, progression et recette native restent applicables. Les API de staging attesté, d'installation et de publication de contenu ne sont pas contournées ; aucun contenu tiers non autorisé n'est intégré au dépôt. Les règles historiques relatives à la publication ne sont pas des préconditions du diagnostic en lecture seule.

## Ownership and memory

- `tools.atlas_guide_pipeline` stages source documents **outside** the app.
  A candidate is SHA-pinned, read-only, `NOT_CERTIFIED`, and non-active.
  The staging pipeline cannot write into user Guide progress.
- `app/modules/encyclopedia/services/guide_shared_route_contract.py`
  projects one authored source guide into canonical card sections, preserving
  source action/step IDs. No runtime app module imports a `tools` module.
- `ImportedSourceManualRuntimeService` consumes **one explicitly supplied**
  already-projected route without opening the V5 generated artifacts or
  `guide_ultime_manual` manifest. It copies that one route into its own
  memory; **do not construct this service for all 95 guides at startup**.
- `ManualRouteGuidesView` accepts an optional map of explicitly supplied
  source services or lazy factories, an optional trusted metadata catalogue
  provider, and a trusted per-route approval callback. The default maps are
  empty, and without a callback, construction or selection fails closed.
  Existing `guide_complet` and `dofus_sylvestre` routing is unchanged.
- `SharedGuideManualView` remains the only renderer. It uses the same
  preparation, copy/travel, NPC, combat and navigation components as the two
  optimized guides; no second reader is allowed.

Dans le sélecteur, l’anneau d’un portrait indique la progression globale du
personnage sur le guide. La pastille indique que ce personnage a validé la
fiche actuellement affichée, même si son portrait est désélectionné. Elle
utilise l’état canonique de cette fiche pour l’identité `character:<id>` et
reste masquée en aperçu de lecture ou si l’autorisation du guide est révoquée.
Le composant de portrait est commun au lecteur et à Dev UI.

## Source-first fidelity: one contract for every guide

**Universal rendering invariant: 1 original Ganymède sheet = 1 Atlas sheet.**
`SharedGuideManualView._reading_step_range` mounts only the selected
`source_step_id` for an authorized source guide. Adjacent optimized-guide
details may be prefetched without mounting extra Qt sheets. A non-playable
review can reflow whole authored rich blocks (or unverified local candidate
actions when no rich source exists) into reading pages, but never gains a
validation control or a numerical progress identity.
The canonical reader owns that reflow and its single timer; leaving the
review evicts its cached pages. Original-pixel image zoom uses the common
`AtlasImagePopup` with its interactive variant. All source
actions, rich paragraphs and linked entities stay inside that single sheet,
in source order, separated by ordinary layout line breaks. No inner Atlas
cards, invented action headings, combat sub-steps or duplicate page titles
are allowed. The same indexed reader and generic sizing policy serve Cawotte's read-only
candidate and future authorized imports: authorized sheets use
`SharedGuideManualCard`, while the reader's read-only continuous page
presents whole blocks without progression controls. `GanymedeGuideShell`
delegates Qt composition rather than implementing a second renderer. Source prerequisites and preparation remain inspectable in
their dedicated shared panel without pretending preview progress.
During Phase 0 the catalogue opens only metadata for Cawotte, with zero
loaded sheets. Automated Qt captures inject fictional review cards explicitly.
The historical local candidate remains available for authorized diagnostic use.

**The authored guide is immutable input, never material for an Atlas rewrite.**
Keep each original step and every action in the original order and retain
its complete source metadata in `manual_runtime_metadata.source_step`;
guide-level metadata is retained once in `source_guide_metadata`.
Atlas' UI sections, clicks, typography, progress and preparation aggregate
are a **derived, separate presentation layer**, not a replacement for the
authored source. Explicitly indexed preparation and prerequisite instructions
are shown in their dedicated panels rather than duplicated in Route. The
complete original source snapshot is retained for fidelity comparison.

`project_authorized_guide` invokes `assert_source_fidelity` on **every**
guide. It fails on a lost/added/reordered action, changed instruction,
step ID/title or modified source snapshot. A shared importer test runs this
contract across 95 fictional guides and 7,705 steps, with no guide-specific
exceptions. No approximation or content insertion is an accepted fallback.

**Limit of this guarantee:** it establishes JSON source-to-projection
integrity, **not** that an external author's entire formatted page was
captured in the source JSON. Image blocks, rich text, interactive checkboxes,
dialogue branches and other structures that the shared renderer cannot
faithfully represent must remain blocked, not flattened into prose or
silently dropped. Capture of the original structured guide with permission,
field-by-field visual support, independent reference comparison and actual
Windows/DOFUS parity are separate release gates. The existing 64-step
Cawotte candidate with 191 summarized actions is *not* that original
structured source and cannot be marked equivalent or certified.

## Offline Ganymède HTML capture — no more 3-line substitute steps

The previous 64-step Cawotte candidate contained shortened instructions, *not*
the original pages. **Never use its 191 candidate action labels as fidelity
evidence.** The real website serves paginated HTML: collecting only the first
visible articles (often three) does not reproduce a 64-step guide.

The offline `tools.atlas_guide_html_capture` converter now accepts **locally
saved, authorized** Ganymède HTML pages, not remote requests. It detects
`article#step-N` boundaries, retains ordered paragraphs, colored/linked text,
source checkboxes and locally supplied images, and produces one source action
with ordered rich blocks **inside each original step**. This avoids inventing
substeps for every paragraph while preserving the original content.

Example local manifest, with fictional IDs and *user-supplied* capture files:

```json
{
  "rights_verified": true,
  "reference_verified": true,
  "guides": [{
    "guide_id": "fictional",
    "title": "Parcours fictif",
    "expected_steps": 2,
    "pages": ["guide-first.html", "guide-last.html"],
    "media_files": {
      "https://example.org/screenshot.png": "images/screenshot.png"
    }
  }]
}
```

```bash
python -m tools.atlas_guide_html_capture \
  --manifest local/authorized-guide-manifest.json \
  --inventory-only --output artifacts/source-media-inventory.json

python -m tools.atlas_guide_html_capture \
  --manifest local/authorized-guide-manifest.json \
  --output artifacts/authorized-full-source.json

python -m tools.atlas_guide_importer \
  --source artifacts/authorized-full-source.json \
  --partial --output artifacts/authorized-preview.json
```

For the sequential pilot and subsequent one-guide transactions, declare
`"complete_single_guide": true` in the authorized manifest (exactly one
guide, never together with `complete_inventory: true`). The converter
requires `--verify-entities` for this scope, validates contiguous pages and
the declared step count, then emits `complete: true` for that single guide.
It does not claim that the 95-guide inventory is complete. A default capture
without either completion declaration is still partial. The existing
95/7705 full-inventory count remains unchanged. Do not send the single-guide
complete export to the historical `--partial` CLI, which targets the full
inventory; the trusted host passes it to `stage_checked_candidate` only after
the existing Phase 0, sequence, rights and independent reference checks.
The flag is an input scope declaration, never an attestation or permission
to capture real data before Phase 0 qualification. The saved-page reader
bounds physical reads to 16 MiB, rejects invalid UTF-8 and binds each
`capture_id` to the actual original bytes (including line endings). Inventory
and conversion share entity selection; the untyped decorative dungeon glyph
does not create a false unresolved identity, but a typed unsupported ID
remains blocking.

The optional `--inventory-only` preflight checks all saved article numbers
and reports every non-decorative source image requiring an explicitly supplied
local `media_files` sidecar. It writes only image URLs and step counts, **no
source-authored text or image bytes**. It still demands a declared authorized
capture, never claims text fidelity, and cannot activate a guide. A clean
inventory is not a successful conversion; run full capture afterwards. Both modes validate every media
sidecar path and URL with the same rules. Capture fingerprints are computed
once per saved HTML page. Explicit output is new-only under `artifacts/`,
rejects redirected paths and traversal, and streams JSON into an exclusively
created file. Reward/usage instructions terminate material-list classification;
explicit reward-only statements and reward headings with typed item or numeric
kamas/XP rows are indexed into the existing shared header Récompenses drawer.
Original blocks remain immutable; mixed gameplay and ambiguous reward lines
stay in the source sheet. Reward indexes cannot overlap prerequisites or
preparation, and the route validator checks their source semantics.
variable or party-shared amounts retain their source notes and are never
treated as verified per-player quantities. Entity preflight reuses Atlas'
item/Quest providers and the existing indexed Doduda NPC/monster/achievement records
with localized names. Equal numeric IDs in separate entity types never
alias. When the authored ID is absent, the offline inventory lazily checks
exact localized names in the corresponding catalogue only. A unique match
is a `NAME_CANDIDATE`, not an authored ID or certification; homonyms and
unknown names remain unresolved. In strict offline conversion
(`--verify-entities` without `--inventory-only`), the same typed catalogue
must independently return the candidate ID with the exact localized name
before the derived rich run receives an `entity_id_origin: local_exact_name`.
The HTML and its digest are unchanged. Any unresolved typed identity blocks
that export; this mode is still a preview, not an independent certificate.
The ordinary conversion without this flag is unverified. An explicit but incorrect ID is never
silently replaced by a name match. If a typed tag has no ID, a matching
DofusDB HTTPS database URL can supply its authored identity; contradictory
IDs or entity namespaces block conversion and appear as `CONFLICTING_LINK`
in the inventory. A partial anchor cannot establish an authored ID, but must
agree with the explicit or independently resolved identity; contradictory partial
anchors are blocking too. Nested typed entities own their respective links.
Unrelated URLs cannot supply IDs. Standalone explicit
quest/achievement prerequisites and bare typed entries in their respective lists are indexed; mixed
gameplay instructions remain on the original route, as do gameplay verbs
within a material declaration after a transition. Unmapped typed entities are included as
`UNSUPPORTED_ROLE` in the inventory, and conversion refuses to discard
their semantics. Dungeon tags with an authored ID retain their typed identity
in the shared reader and strict capture checks the ID and label against
`dungeons.json`. A dungeon tag without an ID remains display-only.
A monster match alone does not prove boss-specific identity. A boss ID is
matched only when the local `dungeons.json` explicitly lists that monster
ID in a dungeon's `bosses` array and the name matches `monsters.json`.
Names without IDs are searched among those explicitly listed bosses only.
Absent, unsupported or malformed dungeon evidence leaves the role unresolved;
this intentionally does not infer world/quest bosses from ordinary monsters.
The Unity DungeonData schema and Doduda dungeon export are the source format
references; the actual installed catalogue still requires qualification.
The offset cache is reconstructible and owned by the existing Quest data service.

The converter checks every sequential step number and exact
`expected_steps`. The media inventory and converter share the same typed-icon
classification. Relative media URLs resolve against the fixed Ganymède HTTPS
origin; offline conversion still requires explicit authorized local bytes.
Mixed text/image paragraphs are split only at actual image boundaries, with
original styled/linked runs and image order retained inside the same source
action and fiche. Missing pages, duplicates, external images without local
authorized bytes, unsupported rich widgets and changed source semantics
**block** export. It never fabricates prose or activates a Guide. The
`rights_verified` and `reference_verified` declarations are inputs,
**not independent evidence** of permission or a trustworthy comparison.
Original rights, license, source parity, visual comparison, and in-game checks
remain separately mandatory before release.

## Full-fidelity authorized source blocks (one schema for 95 guides)

An **authorized, structured source export** may add `rich_blocks` to an
existing source action. This is not a scraper: the importer accepts a local
source JSON after the producer has established rights and provenance.

- First block: `{"type":"paragraph","runs":[{"text":"...","role":"plain"}]}`;
  the concatenated run text **must exactly equal** the original `action.text`.
  It is never rewritten or summarized by Atlas.
- Other ordered blocks: `paragraph`, `heading` (level 1–3),
  `checklist` (stable item IDs/text/boolean source status), `image`
  (source `alt`, PNG/JPEG/WebP MIME, embedded Base64 bytes and their exact
  lowercase SHA-256). The image format and hash are checked before projection.
- Inline colored runs use the one `app.ui.entity_link_roles` Dev UI palette
  (plain, npc, quest, achievement, position, item, equipment, monster, boss, warning).
  Explicit positive source IDs route monster/boss/Quest/achievement links to the existing
  Atlas navigator; item/equipment links copy the authored name. Both classic
  and explicit Zaap coordinates copy only /travel. Unresolved references
  keep their authored label but do not open a browser from an imported
  guide. The original HTTPS destination stays in the source JSON as
  provenance; it is not required for reading the guide offline.
  Returning from a review to Home evicts its source cards, cached pages and
  temporary preparation widgets.
  Explicit external source links must use HTTPS; no remote image download,
  arbitrary HTML, CSS, JavaScript, path traversal or unknown widget is accepted.
- Every original action keeps its `action_id`, text, coordinates, exact JSON
  snapshot and order in `manual_source_action_order`. Presentation keeps
  consecutive source actions as unboxed lines; it never sorts them into
  fixed category buckets or fabricates Atlas sub-steps. Explicit source
  preparation indexes move presentation into the dedicated panel without
  modifying the original step snapshot.
- Ordinary authored checklist items are interactive only in the authorized
  shared reader; reviews and preparation-only instructions remain read-only.
  The original rich label and links are retained beside the checkbox.
  `GuideProgressService.source_objective_count` stores the player's boolean
  as 0/1 under the guide/character and stable stage/action/item key with the
  suffix `check`, disjoint from native monster counts. Source `checked` flags
  remain evidence, never initial player progress. Authorization and hard
  gates are rechecked on every write; compare-and-swap and a fresh read
  restore the actual persisted state after a rejected or stale click.
  An ordinary check never completes a Quest, Achievement or whole source
  sheet; those keep their own validation contracts. Unsupported source
  behavior remains blocked rather than pretending fidelity.

Run `python -m tools.atlas_guide_importer --source authorized_guides.json
--partial --output artifacts/authorized-preview.json` for an explicitly
unapproved subset. The full source inventory may be run without
`--partial` only when it genuinely contains **95 guides / 7,705 steps**;
both modes stay preview-only. Evidence and a legitimate content license
remain mandatory before real import and distribution.

**Not accomplished by this schema alone:** collecting or licensing the 95
Ganymède originals, extracting their rich source blocks and comparing the
original website/app visually against Qt. The current 64-step Cawotte
candidate has reduced action summaries, and is explicitly not accepted as
a full original source export.

## Source progress and validation

- One Guide identity: `source_guide:<guide_id>`.
- One stable stage identity: `source:<guide_id>:<source_step_id>`.
- One character identity: `character:<id_dofus>`.
- `GuideProgressService` alone owns atomic persistence and multi-character
  compare-and-swap. The source service **never** writes under
  `guide_ultime_v5` or `catalog_manual:dofus_sylvestre`.
- A quest mentioned by an authored step is **not** sufficient automatic proof
  that the step is finished. Source automatic completion is disabled until
  guide-specific, independently verified evidence becomes available.
- A step with `hard_runtime_gates` is blocked unless its **own guide-specific
  evaluator** explicitly approves it for that particular character.
  A missing, failing or unqualified evaluator is not success.
- Both the manual progress setter and the shared multi-character validation
  button recheck runtime authorization on each write. Revocation must not
  leave a stale clickable page able to mutate progress. A review-only stage
  rejects both completion and undo, including a queued team click or a stage
  that becomes read-only during the final authorization callback. Objective
  writers also recheck the review-only flag after authorization.
- Locked progress navigation, preparation status and other manual states
  remain scoped to the source Guide's own progress identity.

## Generated-route review boundary (#458 / #464)

The offline generator keeps its separate `succes` and `dofus` editorial
plans and `native_action_ids` on proven reading rows. The shared reading
projection `generated_route_review_cards` (module
`guide_generated_route_reading.py`) accepts only an explicit
`non_certifie: true` plan. It replaces only the exact disjoint reference
ranges of proven action blocks, preserves the other instructions and
their dungeon-achievement anchors, and exposes the proven map/coordinates
from native action evidence. A caller may explicitly request the original
reference route, or select individual blocks in the editorial export via
`reference_block_starts`, identified by their first quest IDs. Unknown,
duplicate and invalid selections are rejected; the other blocks must still
pass the optimized review checks. Even an optimized block must keep readable
original instructions. A damaged block never silently becomes a successful
optimized review. Optimized review requires the explicit
`blocs_actions_ordonnes` inventory of the editorial export (an empty list
is valid). The compact reference export has no such inventory and is
accepted only with `reference=True`. The adaptive page projection retains each
native ID in order, including every distinct objective of a grouped combat.
It rechecks the original/retained/calculated action inventory and the relative
order within every quest. The generator and reader share one pure presentation
function: archived cards must exactly replay their action labels, preparation,
context, grouped combats and exit connection from the supplied native evidence.
Shared combat groups must describe distinct quests and contiguous native
combat objectives (type 6), on the same map, for the same monster. The
group's quantity is the maximum of the original required amounts, not a sum
or arbitrary count. An explicit in-game validation requirement is mandatory.
The reader rejects contradictory, duplicated or foreign group identities,
and keeps each member's authored context before the shared combat line
without adding progress identities to context rows.
This verifies presentation fidelity, not independent source certification.
Archived reading rows accept only the generator's
typed action, note or warning fields; structured coordinates come from the
checked native halt, not an arbitrary extra row field. Preparation, conditions
and other context do not acquire native objective IDs. Warnings use the
canonical source warning palette in the real read-only Qt page.

These are developer review cards and presentation identities, not a
runtime service, player-progress keys, a certificate or a live catalogue
entry. The shared reader must remain read-only until the generated route's
conditions, identities, fallback and native progression have been qualified.
No existing authorized source route or its source-first invariants change.

## Exact trust boundary

The authorizer is injected by **trusted application composition**, not by a
candidate's `certified` field, a source JSON file, an exported URL or the
end-user Guide catalogue. Its future implementation must verify independent
certificate evidence against the exact packaged route bytes and block
withdrawn/invalid attestations.

A callback returning `True` in synthetic tests is **test scaffolding**, not
a production certificate. Until the verification/publishing owner exists,
do not wire `imported_source_services` into the production `EncyclopediaPage`
composition and do not expose unverified source routes on the Home catalogue.

Opening an authorized route by ID, the injected metadata catalogue, lazy
route factories and the catalogue category order (Dofus, Alignements, Îles,
Dimensions, Événements) are implemented and covered by synthetic contracts.
`GuideTrustedSourcePackage` verifies pinned route bytes and a separately
injected certificate witness; it does not create production trust.
**The production certificate registry, independent authority, installation
and composition wiring remain unqualified.** No synthetic navigation test
is a real source certificate or authorization to enable the catalogue.

## Repeatable evidence

Targeted, source-only tests (Python 3.13):

```powershell
py -3.13 -m unittest -v tests.test_guide_imported_manual_runtime_service
py -3.13 -m unittest -v tests.test_guide_imported_manual_runtime_ui.ImportedSourceRouterQtTests
py -3.13 -m unittest -v tests.test_guide_source_objectives_ui tests.test_guide_source_reader_ui tests.test_guide_source_team_ui
py -3.13 -m unittest -v tests.test_guide_manual_selected_validation.ImportedSourceSharedManualUiTests
```

The first suite belongs to the lightweight Scoped PR Feedback owner. The
Qt suites run on Windows in the reused focused Doctor UI proof. Run
`tools.atlas_doctor agent plan/check/validate` on changed paths, consult
Graphify for the **exact final HEAD**, and carry out the complete
Phase Certification/Windows/DOFUS evidence only when the architecture and the
first pilot Guide are ready. Neither a successful stdlib suite nor an offscreen
Qt proof is final Guide certification.

## Pilot and scaling gates

1. Qualify registry loading, independent witness checks and composition on
   fixtures through the existing lazy package loader and Home metadata
   catalogue. Test loading a single route on demand and releasing it at Home.
2. Validate the source reader with one **fictional** projected route, including
   team validation/undo, prerequisites, and disabled authorization. Record
   the synthetic Windows Qt evidence as `phase0.windows_qt`.
3. After Phase 0 and independent proof of rights and reference, qualify
   Cawotte with complete Windows/DOFUS acceptance and an independent review
   of every step and action. Dokoko is the fallback only if Cawotte is
   genuinely unavailable. Keep inventory, before, after, delta and hashes
   together in one report for the pilot.
4. After the pilot is certified and #363 merges, qualify the remaining 94
   guides one by one in #451. Compare each guide exhaustively and test its
   own rules and interactions on Windows/DOFUS. Reuse shared qualification
   with verified component identity, dependencies, environment and scope.
   Requalify affected components and consumers when those inputs change.
5. Preserve the two optimized existing routes and prove lazy loading on the
   exact #363 SHA: no route hydration at Home, one selected route loaded,
   release on return Home, and no regression of existing routes. The trusted
   sequence witness is now `phase0.lazy_loading_regression`, not a benchmark.
   Decision 30 November 2026: global RAM/latency measurements and budgets
   belong to #367 / #366, after integration of #363. They remain unmeasured
   or historical until Opti V3 certifies them; #363 does not claim a budget
   PASS. All independent source, Doctor, Graphify, Windows/DOFUS and
   per-guide functional proofs remain mandatory.

## P0 GIMP-019 — copy coordinates to the clipboard

Clicking a valid `[x,y]` coordinate in the shared Guide reader copies exactly
`/travel x,y`. Invalid coordinates are refused. Copying produces no game
dispatch or macro. Remove the Guide-only Zaap calculator, cost and eligibility
checks, route planning, shortcut and provider wiring. Organizer, map, favorites
and step ordering keep their own behavior.

Exercise the shared reader on fixtures and in the final Windows/DOFUS recipe.
Verify exact clipboard content, invalid input, absence of dispatch, keyboard
focus, accessibility and parity across the two optimized guides. Travel
choices belong to the player and DOFUS. GIMP-019 covers the Guide interaction
and its regression checks. [Recette #362](https://github.com/r9327/Dof-Atlas/issues/362).

## Shared UI / Dev UI styling and bounded reader lifetime

The developer UI gallery in PR #365 (`app/pages/dev_ui_page.py`,
`app/ui/ui_registry.py`) is the **visual reference** for Guide controls:
Unity tokens, typography, icons, button states, badges, breadcrumbs,
scrolling, panels, spacing and hover/focus behavior. PR #363 must keep
using `SharedGuideManualView`, `AtlasButton` and the existing global Qt
stylesheet; no Guide-specific parallel palette or second style system. The
styling rollout is owned by merged #365; #363 consumes that base and must
not reintroduce a parallel renderer or duplicate QSS.

A source Guide reader is now cached only while that source route is active.
Selecting another source, an existing optimized/legacy route, going Home,
or losing authorization releases the previous source reader from the Qt stack
with deferred deletion. Reopening reconstructs the same **shared renderer**
from the explicitly injected service and independently checked authorization.
The optimized Guide Ultime/Sylvestre readers are not evicted. This bounds
retained *Qt reader* instances, not the caller-provided source services: the
composition owner must still avoid constructing 95 source services at startup.
No guide is certified or activated by this lifecycle optimization.

## Factories de services vérifiées à la demande (Phase 0)

L'installateur futur peut fournir explicitement à `EncyclopediaPage`
`imported_source_factories={source_guide_id: factory}`. Chaque fabrique
est une fonction sans argument qui retourne un `ImportedSourceManualRuntimeService`
avec exactement le même identifiant canonique. Aucun parcours n'est créé
pendant l'affichage de l'accueil. Lorsqu'un guide est sélectionné, sa fabrique
est appelée uniquement pour lui, puis le contrôle indépendant
`imported_source_authorizer` doit rendre littéralement `True` avant
l'ouverture. Un refus, une exception ou une identité erronée échoue fermé,
sans repli sur une autre route. L'Encyclopédie refuse un registre de
fabriques sans authorizer dès sa construction ; les identifiants et types
sont contrôlés lorsque le routeur Guides est créé, avant toute fabrique.

Le service construit à la demande est libéré avec son unique lecteur Qt lors
d'un retour à l'accueil, changement de guide ou retrait d'autorisation.
Les services explicitement injectés restent la propriété de l'appelant.
Attention : une closure de fabrique qui capture toutes les routes réelles
annulerait ce gain mémoire ; le futur fournisseur doit lui-même conserver un
index de métadonnées léger sans précharger les données des 95 guides.

Ce mécanisme n'effectue aucune découverte des dossiers locaux, ne certifie
aucun contenu et n'active aucun guide Ganymède réel. La preuve actuelle
porte uniquement sur des fixtures fictives ; l'autorisation indépendante
et la recette native Windows/DOFUS restent obligatoires.

## Paquet installé attesté — frontière de confiance (Phase 0)

`app/modules/encyclopedia/services/guide_trusted_source_package.py`
fournit une passerelle **optionnelle**, sans Qt et sans import du dossier
`tools/`, entre un répertoire de guides packagés par un éditeur de confiance
et les factories explicites introduites ci-dessus. Ce n'est **pas** un
certificateur : aucune instance n'est automatiquement branchée dans `main.py`
ni créée par les données utilisateur. Le registre contient uniquement les
métadonnées indépendantes `GuidePackageEntry(guide_id, filename, sha256,
source_sha256, head_sha, certificate_ref)`. Aucun guide n'est lu pendant
l'ouverture d'Atlas.

À la sélection explicite, le chargeur vérifie le fichier JSON avec une limite
de 16 Mio, refuse les chemins de traversée, liens symboliques et jonctions
Windows, exige l'empreinte SHA-256 **exacte des octets installés**, refuse
les clés JSON dupliquées et NaN/Infinity, contrôle l'identité canonique et
impose `source_compliance=NOT_CERTIFIED` dans le contenu. Une **preuve externe**
est impérative via
`witness(guide_id, file_sha256, source_sha256, build_head_sha,
certificate_ref) is True`.
Cette fonction doit appartenir à la composition de confiance, reconnaître
les justificatifs indépendants de droits/provenance, la source exacte et les
preuves complètes (Windows/DOFUS) avant d'accepter une certification réelle.
Ni le JSON ni son SHA seul ne peuvent fabriquer cette preuve.

Le composition owner peut ensuite transmettre
`imported_source_factories=package.factories(quest_progress,
achievement_progress, guide_progress)` et
`imported_source_authorizer=package.authorize` à `EncyclopediaPage`.
Le callback d'autorisation vérifie le contenu mémorisé contre l'instantané
approuvé et reconsulte l'attestation indépendante à chaque écriture, pour
refuser une révocation ou une modification de route entre deux clics.
Les fixtures de tests utilisant un témoin booléen ne constituent PAS une
vraie certification et ne doivent pas être copiées dans la composition
production. Le registre de certificats, la signature, la livraison réelle,
le catalogue public et la qualification de Cawotte restent **PENDING**.

Régression ciblée : `tests.test_guide_trusted_source_package` (faux exports
uniquement), plus le test Qt sur la révocation de l'attestation dans
`tests.test_guide_imported_manual_runtime_ui`. Ces suites sont ajoutées
au workflow Phase 0 Windows avec rapport exact-SHA ; une PR non fusionnée
ne constitue pas une preuve d'exécution.

### Conservation fidèle des actions à l'ouverture

Le chargeur reconstruit aussi chaque fiche via
`project_authorized_guide` à partir des étapes originales embarquées,
puis exige une égalité de tous les champs du JSON projeté. Un dossier
authentifié avec une fiche modifiée (texte, ordre, sections, prérequis,
actions ou coordonnées cachées) est refusé, même si l'attestation
synthétique accepte son empreinte. Cette comparaison structurelle ne
remplace pas la vérification humaine indépendante contre Ganymède.

## Empreintes de source, HEAD exact et remplacement de fichier

L'entrée externe `GuidePackageEntry` porte obligatoirement deux autres
empreintes : `source_sha256` (export autorisé) et `head_sha` (code exact
ayant fait l'objet des preuves). L'application fournit séparément le
`build_head_sha` issu de ses métadonnées de livraison **de confiance** :
une différence bloque la construction du chargeur, avant la lecture du guide.
Le témoin indépendant reçoit le quintuplet
`(guide_id, file_sha256, source_sha256, build_head_sha, certificate_ref)`.
La source, le code et le paquet doivent tous être vérifiés par l'autorité
externe ; un SHA-256 en lui-même ne prouve aucune autorisation. Les empreintes
nulles du paquet, de la source et du code sont refusées dès le registre.

Le lecteur réévalue désormais l'empreinte des octets installés à chaque
autorisation. Un fichier modifié ou remplacé après son ouverture bloque
également l'écriture de progression, sans relancer la route ou importer
un autre guide. Cette lecture bornée peut avoir un coût I/O et doit être
mesurée sur une vraie installation avant certification. La fonction témoin
de tests est synthétique : son retour `True` ne certifie jamais la source.

### Révocation pendant la construction du lecteur

Un contrôle d'autorisation peut réussir avant de créer une vue Qt puis être
révoqué avant l'affichage effectif. Le routeur recontrôle donc **le service
associé à la vue réellement créée** et détruit uniquement ce lecteur si le
second contrôle refuse. Un guide source différent, déjà actif et autorisé,
reste affiché ; aucun lecteur refusé ne persiste en cache. Si une factory
échoue, elle est appelée une seule fois par tentative de sélection : on
ne relit pas le même paquet en échec pendant le traitement de l'erreur.
Des tests Qt fictifs couvrent les trois scénarios.

### Retrait irréversible des services créés à la demande

Lorsque le routeur libère une instance de service issue d'une factory,
il la marque `retired` et coupe définitivement son callback
d'autorisation. Même si un composant Qt détient temporairement une
ancienne référence avant `deleteLater()`, les clics tardifs ne peuvent
plus enregistrer d'étape. La même instance ne peut pas être réautorisée :
la factory de confiance doit créer un **nouveau service** lors d'une
réouverture. Les services injectés explicitement par l'appelant conservent
leur propre cycle de vie et ne sont pas retirés par cette règle.

### Correction du workflow Phase 0 au SHA exact

Les journaux de la CI du commit `7fdfc04` ont révélé deux défauts
de **montage des tests**, pas de preuve que les données réelles sont
validées :

- Linux : le test pure Python était lancé par
  `-m unittest tests.test_guide_trusted_source_package`, ce qui importe
  `tests/__init__.py` et donc PySide6, volontairement absent du job
  stdlib. La fixture est maintenant autonome et lancée via
  `unittest discover -s tests -p 'test_guide_trusted_source_package.py'`.
- Windows : trois tests du cycle de vie des routes source appelaient
  `show_home()`, qui déclenchait aussi le chargement réel du catalogue
  Quest (fichier `quest_categories.json` absent sur le runner).
  Ces tests conservent la transition Home et la libération réelle des
  lecteurs ; ils isolent uniquement `refresh_home()` via un mock dont
  l'appel est vérifié. Ils ne prétendent pas tester le catalogue Quest.

Les tests de la véritable intégration des données, du rendu Windows et
du jeu DOFUS restent des preuves distinctes et bloquantes.

### Injection des évaluateurs propres à chaque guide

Le paquet de confiance accepte maintenant une table explicite
`gate_evaluators={guide_id: callback}` dans `factories(...)`.
Elle est fournie **par la composition de confiance**, jamais par l'export
JSON, et chaque ID doit appartenir au registre de guides attestés.
Une valeur non callable ou un guide étranger est rejeté avant toute
lecture. Les callbacks reçoivent `(character_key, canonical_card_copy)`
et ne peuvent satisfaire un prérequis qu'en renvoyant exactement
`True`. Sans évaluateur qualifié, tout `hard_runtime_gates` reste
bloquant, y compris après ouverture du guide. L'autorisation
indépendante est reconsultée au moment de l'écriture et peut encore
révoquer une progression dont les prérequis seraient satisfaits.

Ce raccordement **ne fournit pas** un évaluateur métier Ganymède
certifié et n'active aucun guide. Les politiques de prérequis spécifiques,
leurs sources de vérité, et leur recette Windows/DOFUS restent à
implémenter et qualifier guide par guide. Des fixtures fictives
vérifient le raccordement et l'isolation par personnage.

## Préparation transactionnelle d’un paquet par guide (GIMP-004, Phase 0)

Le module `tools.atlas_guide_package_publisher.prepare_attested_guide_package`
est une API **réservée à l’hôte de confiance**, sans commande CLI et sans
intégration automatique dans l’application. Il exige une sélection CAS
`expected_selected` encore valide, **un seul guide complet**, une identité
`source_guide:<id>` explicite et le témoin de certificat final indépendant
`witness(guide_id, file_sha256, source_sha256, build_head_sha, certificate_ref)
is True`. Le témoin est reconsulté avant et après la préparation.

Le fichier JSON est borné à 16 Mio et recontrôlé avec
`GuideTrustedSourcePackage`, qui reconstruit les fiches depuis les actions
sources originales : une modification de rendu ne peut pas être masquée par
l'empreinte seule. La sortie est **un nouveau répertoire dédié uniquement**,
avec création exclusive, publication du fichier via remplacement atomique,
relecture et suppression sur échec contrôlé. La sortie ne peut écraser ni
un paquet préexistant, ni le magasin des candidats, ni les sources Git, ni
les sauvegardes. Le code rejette les chemins redirigés ou les jonctions.

Le retour `PACKAGE_PREPARED_NOT_INSTALLED` conserve expressément
`certified=false` et `runtime_activation=false` : **aucun guide n'est
installé ou enregistré dans le catalogue**. Un vrai propriétaire de
publication devra fournir la racine de confiance indépendante, les reçus
révocables, les métadonnées de version du build et la procédure Windows
avec rollback avant toute mise en service. Les tests utilisent un témoin
synthétique explicitement fictif et ne certifient aucune source Ganymède.

Une génération installée complète peut être resélectionnée après rollback
ou interruption contrôlée uniquement si son identité, ses métadonnées,
ses octets, le témoin indépendant et la sélection CAS actuelle concordent.
Une génération existante corrompue est refusée et jamais écrasée ; un verrou
abandonné après arrêt brutal exige toujours une revue manuelle. Les lectures
de métadonnées sont bornées et les sélections revérifiées après les callbacks.
Le test de pipeline synthétique traverse staging, préparation, installation,
lecteur canonique et rollback, sans activation ni progression réelle.

Régressions ciblées : `tests/test_atlas_guide_package_publisher.py`,
`tests/test_atlas_guide_candidate_store.py` et
`tests/test_guide_trusted_source_package.py`. Le workflow Guides Phase 0
collecte les tests `test_atlas_guide_*.py` sur Linux au SHA exact ; la
qualification Windows/DOFUS réelle reste `NOT_RUN`.

### Catalogue Home des guides attestés : métadonnées uniquement

Le paquet de confiance expose `catalog_guides({guide_id: summary})` :
les titres, catégories (`dofus`, `alignements`, `iles`, `dimensions`,
`evenements`), descriptions et nombres d'étapes proviennent **du
registre de composition de confiance**, distinct du contenu JSON des
guides. Chaque fiche affichée correspond à un ID déclaré dans le paquet
et à un témoin indépendant encore valable. Un témoin retiré fait
disparaître la fiche lors du prochain rafraîchissement. Le catalogue ne
lit **aucune étape** ni ne crée de service Qt : seules les métadonnées et
le témoin sont consultés ; l'ouverture du guide reste soumise au
contrôle intégral du fichier et du certificat.

`EncyclopediaPage(imported_source_catalog_provider=package_catalog)`
transmet la fabrique au même `ManualRouteGuidesView`. Le catalogue
réutilise les modèles existants et les mêmes cartes de sélection ; les
nouvelles catégories ne changent pas la grille Dofus historique quand
aucun guide externe n'est déclaré. La recherche, la révocation et
l'isolation des identités sont couvertes par tests synthétiques.
Aucune donnée réelle Ganymède n'est déclarée par défaut. Un fournisseur
de métadonnées non raccordé ou défaillant produit une liste vide.

### Injection du registre épinglé par l'éditeur de confiance

Le propriétaire de composition peut fournir le registre **sans lire de route**
via `GuideTrustedSourcePackage.from_pinned_registry(root, raw,
expected_registry_sha256=..., build_head_sha=..., witness=...)`.
Les octets JSON (256 Kio max., 95 guides max.) contiennent uniquement
`schema_version: 1`, `head_sha` et une liste `guides` ; chaque entrée associe
le contrat existant `GuidePackageEntry` sous `entry` à un `summary` (titre,
catégorie, nombre de fiches, description facultative et liste facultative
`source_step_ids`). Les doublons, champs inconnus, versions périmées,
empreintes divergentes et alias de fichiers Windows sont refusés. À
l'ouverture, le nombre de fiches et, si fournie, la liste ordonnée des
identifiants doivent correspondre à la projection canonique du registre
épinglé.

La liste `source_step_ids` contient exactement `total_steps` identifiants
sources canoniques, distincts et non vides (chaînes), dans l'ordre auteur.
Elle est figée dans le registre et transportée comme métadonnée légère du
modèle Guide, sans hydrater les fiches. Le catalogue calcule la progression
par intersection avec les clés persistées du personnage et du guide ; les
identifiants retirés et les autres états ne sont jamais comptés. Un ancien
résumé sans inventaire exact reste navigable avec progression inconnue, et
ne peut pas afficher un faux 100 %. Aucun effacement ni migration des
sauvegardes. Une différence d'identités à nombre de fiches égal invalide
également le rendu du catalogue.

`EncyclopediaPage(..., **package.encyclopedia_arguments(quest_progress,
achievement_progress, guide_progress, gate_evaluators=...))` réutilise les
trois points d'injection existants (catalogue, factories, autorisation).
Le registre est détaché et immuable. Les routes restent chargées au clic,
le témoin reste révocable et un registre vide ne branche rien. Les tests
synthétiques traversent cette composition jusqu'au lecteur Qt puis à la
révocation, sans écrire de progression non autorisée.

Pour un déploiement transactionnel, l'hôte de confiance obtient le paquet
par `tools.atlas_guide_package_publisher.open_selected_guide_package(
install_root=..., registry=..., expected_registry_sha256=...,
build_head_sha=..., witness=...)`. Cette ouverture relie le registre épinglé
à la génération installée actuellement sélectionnée et charge uniquement
ses métadonnées. L'hôte injecte ensuite `package.encyclopedia_arguments(...)`.
Chaque autorisation revérifie la racine gérée et la génération sélectionnée
avant et après le retour du témoin indépendant. Un remplacement, un rollback
ou une installation incohérente
révoque l'accès à la génération antérieure, y compris pour les nouvelles
lectures et écritures de progression.

**Limite :** le digest du registre doit être fourni indépendamment de ses
octets par l'éditeur de confiance ; il ne remplace jamais le témoin
indépendant des certificats. Aucun registre réel, clé, reçu de droits,
autorité de production ni activation dans `main.py` n'est créé par cette
API. L'éditeur et les preuves natives restent nécessaires avant toute
certification et livraison.


### Live Cawotte source parser diagnostic (read-only; NOT a certificate)

This diagnostic has a manual trigger only. The read-only parser can run before the independent B4 receipts or an external licensing document are available; it is not staging, installation, or certification. Use the local parser-only command in the active conformity plan. The Windows Qt diagnostic keeps its screenshots on the ephemeral runner, alongside the transient source pages and media.

Run locally, with `ATLAS_LIVE_CAWOTTE=1`, it makes
one transient public request per source page (7) and fetches only authored
guide images needed by the parser. It verifies all 64 article boundaries,
candidate coordinates, rich content parsing and the canonical route
projector. The parser-only run keeps source pages and media transient and does not upload content artifacts. Neither run sets rights_verified/reference_verified, writes progress or installs a route; neither **can** authorize publication.

A PASS here demonstrates the technical parser can consume the currently
public source shape. Version selection (2205 English vs 24 French), semantic prerequisite review, independent source comparison, UI visual parity and Windows/DOFUS validation remain distinct technical checks. Rights/licensing concerns apply to content distribution, not this parser-only diagnostic. A FAILED job
identifies a real parser/source incompatibility; fix its cause rather than
lowering source fidelity checks or certifying the 191 summaries.

### Déplacements explicites dans une liste de préparation

Les variantes impératives de déplacement et de continuation (FR/EN), ainsi que les injonctions modales explicites avec « maintenant » / « now » et « il faudra », conservent les instructions dans la route, y compris après un objet typé ou une transition. Les notes de préparation sans action restent conservées. Aucun texte source ni quantité n'est réécrit.

### Prérequis alternatifs et conditionnels

L'aperçu partiel conserve le texte, les liens et l'ordre des conditions
« ou », « au moins une des quêtes suivantes » et de leurs équivalents anglais.
Une condition conservée dans la route reste visible même si le même guide
est aussi cité dans un prérequis obligatoire. La détection FR/EN conserve
le texte des liens ordinaires, y compris les conditions partageant un lien
avec un titre de guide. Seuls les libellés d'entités typées sont masqués
lors de l'analyse ; un titre n'est pas interprété comme une condition. L'export complet ou vérifié
refuse les conditions que les prérequis cumulatifs ne savent pas exprimer.
Les prérequis explicites simples « You must have completed… » sont reconnus.
