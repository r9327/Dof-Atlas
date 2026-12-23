"""Editorial choices of the generated Guide catalogue: categories, order, sources."""
from __future__ import annotations


CATALOG_CATEGORIES = [
    {"id": "aventure", "label": "Aventure", "order": 10},
    {"id": "dofus", "label": "Dofus", "order": 20},
    {"id": "alignements", "label": "Alignements", "order": 30},
]
# This stable legacy ID now owns an Adventure presentation. Keep its existing
# route data and progression identity instead of regenerating it as a Dofus card.
ADVENTURE_GUIDE_IDS = frozenset({"dofus_sylvestre"})
DOFUS_GUIDE_ORDER = [
    "dofus_argente",
    "dofus_cawotte",
    "dokoko",
    "dofus_emeraude",
    "dolmanax",
    "dofus_pourpre",
    "domakuro",
    "dorigami",
    "dofus_turquoise",
    "dofus_des_veilleurs",
    "dofoozbz",
    "dofus_des_glaces",
    "dofus_nebuleux",
    "dofus_abyssal",
    "dofus_ivoire",
    "dofus_ebene",
    "dofus_vulbis",
    "dofus_tachete",
    "dofus_dom_de_pin",
    "dofus_sylvestre",
    "dofus_du_cauchemar",
    "dokille",
]
VERIFIED_GUIDE_SOURCES = {
    19629: {
        "url": "https://www.dofuspourlesnoobs.com/quetes-du-dofus-argente.html",
        "expected_quests": 58,
        "prepend_quests": ("L'anneau de tous les dangers", "Sous le regard des dieux"),
    },
    972: {
        "url": "https://www.dofuspourlesnoobs.com/dofus-cawotte.html",
        "expected_quests": 11,
        "achievement_ids": (989, 991),
        "external_prerequisite": "Un sage parmi les sages",
    },
    16061: {
        "url": "https://www.dofuspourlesnoobs.com/dofus-des-veilleurs.html",
        "expected_quests": 15,
    },
    18043: {
        "url": "https://www.dofuspourlesnoobs.com/quetes-du-dofus-abyssal.html",
        "expected_quests": 40,
    },
    7043: {
        "url": "https://www.dofuspourlesnoobs.com/dofus-des-glaces.html",
        "expected_quests": 72,
    },
}
AUDITED_GUIDE_IDS = frozenset(
    {
        "guide_complet",
        "alignement_bonta",
        "alignement_brakmar",
        *DOFUS_GUIDE_ORDER,
    }
)
AVENTURE_BLOCKS = [
    {
        "id": "premiers_pas",
        "title": "Premiers pas",
        "description": "Tutoriel local et premières actions du personnage.",
        "quests": [2502, 2545, 2511, 1629],
        "achievements": [8518],
    },
    {
        "id": "incarnam_depart",
        "title": "Incarnam : départ",
        "description": "Premier fil de quêtes menant vers Astrub.",
        "quests": [1631, 1632, 1634, 1635, 2004],
        "achievements": [1378],
    },
    {
        "id": "incarnam_services",
        "title": "Incarnam : services et milice",
        "description": "Branches parallèles utiles avant de quitter Incarnam.",
        "quests": [1639, 1640, 1641, 1642, 1643, 1644, 1645, 1646, 1647, 1648, 1649, 2512, 1650, 1651, 2513, 1637, 1633, 1638, 1655],
        "achievements": [1379, 1380, 649, 1381],
    },
    {
        "id": "astrub_citoyen",
        "title": "Astrub : bases du continent",
        "description": "Premiers succès de quêtes Astrub avec relations Doduda.",
        "quests": [1958, 1959, 2009, 1841, 1960, 1962, 1975, 1976, 1977, 1978, 1979, 1980, 1981, 1982, 1983],
        "achievements": [1678, 1671, 1673],
    },
    {
        "id": "astrub_branches",
        "title": "Astrub : branches complémentaires",
        "description": "Quêtes locales d'Astrub organisées par succès.",
        "quests": [1984, 1985, 1986, 1987, 1988, 1989, 1990, 1991, 1992, 1994, 718, 1996, 1998, 2000, 1999, 2007, 2008],
        "achievements": [1674, 1672, 1675, 1676],
    },
    {
        "id": "premiers_dofus",
        "title": "Premiers Dofus",
        "description": "Jalons locaux menant au Dofus Argenté et aux premières recherches de Dofus.",
        "quests": [2192, 2193, 2194, 2195, 1462],
        "achievements": [1036, 1679],
    },
    {
        "id": "tour_du_monde",
        "title": "Tour du Monde intégré",
        "description": "Chaîne de donjons conservée comme section du parcours complet.",
        "quests": [2005, 2006, 153, 154, 155, 156, 157, 893],
        "achievements": [559],
    },
]
