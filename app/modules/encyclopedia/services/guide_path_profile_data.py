"""Mandatory route and Success families of each Dofus: reviewed data, no logic.

The profiles are deliberately conservative: they enumerate what is actually
mandatory for the Dofus; ``guide_path_profiles`` resolves them against the LOCAL
quest/achievement catalogue. We never invent quest IDs.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.text import normalize_key as normalize_text


@dataclass(frozen=True, slots=True)
class PathProfile:
    achievement_names: tuple[str, ...] = ()
    quest_names: tuple[str, ...] = ()
    quest_ids: tuple[int, ...] = ()
    dependency_guides: tuple[str, ...] = ()
    expected_exact: int | None = None
    expected_min: int | None = None
    expand_quest_prerequisites: bool = True
    use_enriched_prerequisites: bool = False
    external_requirements: tuple[str, ...] = ()
    source_url: str = ""


MOW_FIRST_FOUR = (
    "Le réceptacle des Dofus",
    "Un sage parmi les sages",
    "Protection divine",
    "Voir le Dark Vlad et mourir... ou pas",
)
CAUCHEMAR_QUESTS = (
    "Les sentiers de la guerre",
    "Les quatre volontés",
    "L'avis de la Mort",
    "La guerre de Cania n'aura pas lieu",
    "Prise de conscience",
    "Toute possession dépossède",
    "Le chant du Pandamonium",
    "Le début de la fin",
    "Entretemps, une renaissance",
    "Le fléau de Burin",
    "Légende d'automne",
)
SYLVESTRE_REQUIRED_IDS = (
    1618,  # C'est tout Simple
    1619,  # Arak-haï en pagaille
    1620,  # Munster lève le mystère
    1621,  # L'art de la langue de bois
    2486,  # Les derniers d'entre nous
    2487,  # Cultures et turpitudes
    2488,  # Qui nous protège du Protecteur ?
    2489,  # Flovoraison
)
# Fixed local IDs are used only when the external route contains mandatory quests
# that are not represented by Doduda's achievement criteria. They were resolved
# against data/encyclopedia/quests/source_mapping.json from this project.
DOFOOZBZ_REQUIRED_IDS = (
    2515, 2520, 2516, 2521, 2522, 2523, 2517,
    2530, 2531, 2518, 2532, 2533, 2519,
)
GLACES_HIDDEN_REQUIRED_IDS = (
    615,  # Les monologues du vaccin
    577, 578, 628, 629, 579,  # L'essentiel est dans Lac Gelé
    556, 557, 558, 559, 560, 561, 562, 563, 564, 565,  # Développement durable (voie agriculture)
    1319, 1320, 1321, 1322,  # Les derniers rescapés
    1335, 1336, 1337, 1338, 1339,  # La vie de château
    678, 1286, 375, 583, 582, 581,  # L'âme de glace / sous-prérequis
)
EBENE_BLOCKER_IDS = (894, 1869, 1938, 2010, 2011, 2450)
VULBIS_BLOCKER_IDS = (2064, 2087)
TACHETE_SIDE_CHAIN_IDS = (2204, 2169, 2199, 2203, 2205, 2158)
PROFILES: dict[str, PathProfile] = {
    "dofus_argente": PathProfile(
        expected_exact=58,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-argente.html",
    ),
    "dofus_cawotte": PathProfile(
        expected_exact=16,
        source_url="https://www.dofuspourlesnoobs.com/dofus-cawotte.html",
    ),
    "dokoko": PathProfile(expected_exact=5),
    "dofus_emeraude": PathProfile(
        expected_exact=15,
        source_url="https://www.dofuspourlesnoobs.com/dofus-emeraude.html",
    ),
    "dolmanax": PathProfile(expected_exact=1),
    "dofus_pourpre": PathProfile(
        quest_names=("Comment perdre ses plumes",),
        expected_exact=16,
        source_url="https://www.dofuspourlesnoobs.com/quecirctes-du-dofus-pourpre.html",
    ),
    "domakuro": PathProfile(expected_exact=8),
    "dorigami": PathProfile(
        quest_names=MOW_FIRST_FOUR,
        dependency_guides=("domakuro",),
        expected_exact=17,
        source_url="https://www.dofuspourlesnoobs.com/maudite-disparition.html",
    ),
    "dofus_turquoise": PathProfile(expected_exact=17),
    "dofus_des_veilleurs": PathProfile(expected_exact=15),
    "dofoozbz": PathProfile(
        quest_ids=DOFOOZBZ_REQUIRED_IDS,
        expected_exact=13,
        source_url="https://www.dofuspourlesnoobs.com/dofoozbz.html",
    ),
    "dofus_des_glaces": PathProfile(
        quest_ids=GLACES_HIDDEN_REQUIRED_IDS,
        expected_exact=72,
        expand_quest_prerequisites=True,
        source_url="https://www.dofuspourlesnoobs.com/dofus-des-glaces.html",
    ),
    "dofus_nebuleux": PathProfile(
        expected_exact=101,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-nebuleux.html",
    ),
    "dofus_abyssal": PathProfile(expected_exact=40),
    "dofus_ivoire": PathProfile(
        expected_exact=17,
        external_requirements=(
            "Alignement 100 + rang 5 d'un Ordre : terminer Bonta OU Brâkmar puis les 5 quêtes de l'Ordre choisi. Voir le guide Alignement correspondant.",
        ),
        source_url="https://www.dofuspourlesnoobs.com/quecirctes-du-dofus-ivoire.html",
    ),
    "dofus_ebene": PathProfile(
        quest_ids=EBENE_BLOCKER_IDS,
        expected_min=29,
        expand_quest_prerequisites=True,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-ebene.html",
    ),
    "dofus_vulbis": PathProfile(
        quest_ids=VULBIS_BLOCKER_IDS,
        expected_min=10,
        expand_quest_prerequisites=True,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-vulbis.html",
    ),
    "dofus_tachete": PathProfile(
        quest_ids=TACHETE_SIDE_CHAIN_IDS,
        dependency_guides=("dorigami",),
        expected_min=26,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-tachete.html",
    ),
    "dofus_dom_de_pin": PathProfile(
        expected_min=270,
        expand_quest_prerequisites=True,
        use_enriched_prerequisites=True,
        external_requirements=(
            "Alignement 100 : la branche Bonta OU Brâkmar nécessaire à l'Ivoire reste dans le guide Alignement.",
        ),
        source_url="https://www.dofuspourlesnoobs.com/dom-de-pin.html",
    ),
    "dofus_sylvestre": PathProfile(
        quest_ids=SYLVESTRE_REQUIRED_IDS,
        dependency_guides=("dofus_dom_de_pin",),
        expected_min=278,
        expand_quest_prerequisites=True,
        use_enriched_prerequisites=True,
        external_requirements=(
            "Le parcours global dépasse 400 quêtes quand la branche Alignement 1→100 du Dom de Pin est développée. Elle reste dans le guide Alignement pour ne pas dupliquer Bonta ET Brâkmar.",
        ),
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-sylvestre.html",
    ),
    "dofus_du_cauchemar": PathProfile(
        quest_names=CAUCHEMAR_QUESTS,
        dependency_guides=("dofus_argente",),
        expected_min=119,
        expand_quest_prerequisites=True,
        source_url="https://www.dofuspourlesnoobs.com/quetes-du-dofus-du-cauchemar.html",
    ),
    "dokille": PathProfile(
        quest_names=("Premier Contact", "Chasse aux Krokilles"),
        expected_exact=6,
        source_url="https://www.dofuspourlesnoobs.com/le-safari-des-acircmes.html",
    ),
}
# Simple aliases for punctuation/name drift in local data.
ACHIEVEMENT_ALIASES: dict[str, tuple[str, ...]] = {
    normalize_text("Je suis malade, complétement malade"): (
        "Je suis malade, complètement malade",
        "Je suis malade, complétement malade",
    ),
    normalize_text("Deux dragons entrent dans un bar..."): (
        "Deux dragons entrent dans un bar...",
        "Deux dragons entrent dans un bar",
    ),
}
QUEST_ALIASES: dict[str, tuple[str, ...]] = {
    normalize_text("La quête de l'oiseau du temps"): (
        "La quête de l'oiseau du temps",
        "La quete de l'oiseau du temps",
    ),
    normalize_text("Légende d'automne"): (
        "Légende d'automne",
        "Legende d'automne",
    ),
}
