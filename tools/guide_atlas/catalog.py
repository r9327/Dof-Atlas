"""French title and category of the 95 guides, written by Atlas.

The number is the source guide ID; the Atlas ID keeps it so progress stays tied
to the same guide whatever its title becomes.
"""
from __future__ import annotations

CATEGORIES = {"dofus": "Dofus", "alignements": "Alignements", "regions": "Zones et régions",
              "iles": "Îles et territoires", "dimensions": "Dimensions divines", "eliocalypse": "Éliocalypse",
              "evenements": "Événements", "aventures": "Autres aventures"}
_TITLES = {
    "dofus": """2203 Dofus Argenté|2204 Mais où sont les Dofus ?|2205 Dofus Cawotte|2208 Dokoko|2209 Dofus des Veilleurs
2211 Dofus Émeraude|2212 Domakuro|2214 Ocre d'ambre|2216 Frigost 3 et Dofus des Glaces|2217 Dofus Turquoise|2218 Dofus Ocre
2221 Dorigami|2247 Dofus Nébuleux|2248 Dolmanax|2256 Dofus Ivoire|2260 Dofus Vulbis|2261 Dofus Ébène|2269 Dofus Abyssal
2271 Dofus Tacheté|2272 Six sur six|2273 Dofus Argenté Scintillant|2276 Dofus Pourpre|2283 Dofus du Cauchemar
2285 Dom de Pin|2287 Dofus Forgelave|2290 Dofus Sylvestre""",
    "alignements": "2226 Bonta et Brâkmar|2249 Alignement Bonta|2263 Alignement Brâkmar",
    "dimensions": """2237 Enutrosor 1|2238 Enutrosor 2|2239 Enutrosor 3|2240 Xélorium 1|2241 Xélorium 2|2243 Xélorium 3
2244 Srambad 1|2245 Srambad 2|2246 Srambad 3|2250 Ecaflipus 1|2257 Ecaflipus 2|2258 Ecaflipus 3""",
    "eliocalypse": """2268 Eliocalypse : résonance|2275 L'avenir du futur|2277 Guerre|2278 Servitude|2279 Misère|2280 Corruption
2281 Après la pluie|2282 Ravagés|2286 Aurore Pourpre""",
    "evenements": "2590 Halouine|2595 Pwâk|3737 Vulkania|3795 Nowel",
    "aventures": """2230 Krosmoz|2233 Fratrie des Oubliés|2236 Justiciers|2251 Guide complet|2270 Quatre sur cinq
2284 Le secret des Dofus : prologue|2289 L'arbre qui cache la forêt""",
    "regions": """2206 Valonia 1|2207 Camps des Bworks et des Gobelins|2210 Saharach 1|2213 Frigost 1|2215 Frigost 2
2222 Saharach 2|2223 Cania 1|2224 Sidimote 1|2225 Sidimote 2|2227 Koalaks|2231 Royaume d'Amakna|2232 Cania 2|2235 Sidimote 3
2254 Sidimote 4|2255 Forêt maléfique|2259 Sidimote 5|2262 Cania 3|2265 Valonia 2|2266 Saharach 3|2274 Roc des Salbatroces
2288 Valonia 3|3794 Frigost : compléments""",
    "iles": """2219 Otomaï 1|2220 Otomaï 2|2228 Sufokia|2229 Nimotopia|2234 Pandala 1|2252 Otomaï 3|2253 Pandala 2
2264 Crocuzko|2291 Atoll des Possédés|2292 Royaume des Martegel|2293 Pandala 3|3738 Osavora""",
}
GUIDES: dict[int, tuple[str, str]] = {
    int(number): (title, category)
    for category, block in _TITLES.items()
    for entry in block.replace("\n", "|").split("|")
    for number, title in [entry.split(" ", 1)]
}


def atlas_id(source_id: int) -> str:
    """The reader already names an imported guide ``source_guide:<number>``: same number here."""
    return str(source_id)


def title(source_id: int) -> str:
    return GUIDES[source_id][0]


# World of a source position -> its French name (the World of Twelve needs none).
WORLDS = {"Canaux Mephitiques": "Canaux Méphitiques", "Egouts Brakmar": "Égouts de Brâkmar", "Ecaflipus": "Ecaflipus",
          "Harebourg": "Château de Harebourg", "Maitre Corbac": "Maître Corbac", "Misere": "Misère"}
