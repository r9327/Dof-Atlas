"""Closed vocabulary of the generic things a guide line names: a door, a library, a lever.

A source word is only compared with this list and replaced by its key. A word
that is not listed leaves no key, so nothing written by the source is kept.
"""
from __future__ import annotations

import re

# Atlas key (French): source spellings. The longest spelling wins ("treasure chest" before "chest").
_WORDS: dict[str, str] = {
    # buildings and rooms
    "maison": "house|houses|home", "bibliotheque": "library", "avant_poste_des_voyageurs": "voyagers' outpost|travellers' outpost",
    "tour_des_voyageurs": "voyagers' tower|traveler's tower", "tente": "tent|big tent", "grotte": "cave|cavern|grotto|the cave",
    "palais_de_bambou": "bamboo palace", "milice": "militia|barracks", "mine": "mine|mine tunnel", "dojo": "dojo|kanojedo",
    "sabloon": "sabloon", "chateau": "castle", "tour_du_conseil": "council tower", "hotel_de_ville": "town hall",
    "temple": "temple", "batiment": "building", "epicerie": "grocery store", "taverne": "tavern|saloon|pikantina|restaurant|cafe|café",
    "auberge": "inn", "palais": "palace", "cabinet_du_docteur": "frigost's doctor", "distillerie": "distillery|brewery|meadery",
    "banque": "bank", "cabane": "cabin|hut", "phare": "lighthouse", "crypte": "crypt|crypts", "tombeau": "tomb|tombs",
    "crane": "skull", "epave": "wreck|shipwreck", "salle": "room", "forge": "forge", "egouts": "sewers|sewer",
    "cascade": "waterfall", "cale": "ship's hold|hold", "grenier": "attic", "sous_sol": "basement|cellar",
    "sanctuaire": "sanctuary", "bureau": "sheriff's office|office", "hotel_de_vente": "marketplace", "musee": "museum",
    "labyrinthe": "labyrinth|maze", "boutique": "chocolate shop|shop|store|ski maker", "ruche": "hive", "prison": "prison|jail",
    "tour": "tower", "ferme": "farm", "relais_routier": "road relay", "campement": "camp|camp area", "refuge": "refuge",
    "laboratoire": "laboratory|lab", "etable": "stable|stables", "eglise": "church", "voliere": "aviary",
    "dimension": "dimension", "foret": "forest", "bambouseraie": "bamboo grove", "souterrain": "underground",
    "arene": "arena", "hall": "hall|main hall", "latrines": "latrines", "miausolee": "meowsoleum|miauzoleum|mausoleum",
    "galerie": "gallery", "base": "vigilante base|base", "zone": "area|zone", "carte": "map",
    "serre": "greenhouse", "cathedrale": "cathedral", "pyramide": "pyramid", "gueule": "mouth|open mouth", "chambre_forte": "vault",
    "songe": "infinite dreams|dream", "sortie_nord": "north exit", "sortie_sud": "south exit", "sortie_est": "east exit",
    "sortie_ouest": "west exit", "quai": "quay|wharf", "cimetiere": "cemetery", "champs": "fields",
    # workshops
    "atelier_des_alchimistes": "alchemists' workshop|alchemist's workshop", "atelier_des_bricoleurs": "handymen's workshop|handymens' workshop|tinkerer's workshop",
    "atelier_des_paysans": "farmers' workshop", "atelier_des_tailleurs": "tailors' workshop|tailor's workshop",
    "atelier_des_pecheurs": "fishermen's workshop", "atelier_des_bijoutiers": "jewellers' workshop|jeweler's workshop",
    "atelier_des_faconneurs": "artificers' workshop", "atelier_des_forgerons": "smiths' workshop|blacksmith workshop",
    "atelier_des_cordonniers": "shoemakers' workshop", "atelier_des_bucherons": "lumberjacks' workshop|lumberjacks'",
    "atelier_des_forgemages": "smithmagi's workshop", "atelier_des_sculpteurs": "carvers' workshop|sculptors' workshop",
    "atelier_des_chasseurs": "hunters' workshop|hunter's workshop", "atelier_des_mineurs": "miners' workshop",
    "atelier": "workshop|worshop|station",
    # ways through
    "porte": "door|doors", "grille_d_entree": "gate|iron gate", "passage": "passage|corridor|path|way|entrance", "passage_secret": "secret passage|hidden passage",
    "escalier": "stairs|staircase|steps", "echelle": "ladder", "teleporteur": "teleporter", "portail": "portal", "tunnel": "tunnel",
    "trou": "hole", "trappe": "trapdoor|trap door|hatch", "ascenseur": "elevator|lift", "racine": "root|roots",
    "transporteur_frigostien": "frigostian carrier|carrier", "kart": "satanass's kart|kart", "char_a_voile": "sand yacht", "bateau": "boat|ship",
    "barge": "barge", "diligence": "stagecoach", "voilier": "sailboat", "sous_marin": "submarine", "plateforme": "platform",
    "tyrolienne": "zip line", "faille": "crack|rift|fissure|crevasse|anomaly",
    "tourbillon": "whirlpool", "bouche_d_egout": "sewer grate|manhole|grate|grid", "pont": "bridge", "corde": "rope", "canon": "cannon",
    # things to click or use
    "plante": "plant|plants|hemp|flax", "levier": "lever|levers", "livre": "book|books|pile of books", "caisse": "crate|crates|crate of bottles|crate of apis",
    "os": "bone|bones", "cawotte": "cawwot|cawwots", "squelette": "skeleton|carcass", "rocher": "rock|rocks|boulder", "pierre": "stone|stones", "tas_de_pierres": "pile of stones",
    "sacoche": "satchel", "sac": "bag", "fleur": "flower|flowers", "tombe": "grave|graves", "idole": "idol|idols", "puits": "well",
    "tuyau": "pipe|pipes|tube|tubes", "oeuf": "egg|eggs", "seau": "bucket", "concombre_sauvage": "wild cucumber", "arbre_a_lanternes": "lantern-tree|lantern tree",
    "bougie": "candle|candles", "champ": "field", "champignon": "mushroom|mushrooms", "potion": "potion|potions|vial",
    "tas_de_sable": "pile of sand|sand", "tonneau": "barrel|barrels", "cuve": "vat", "coffre": "treasure chest|chest", "machine": "console|panel|machine|digicode",
    "cristal": "crystal|crystals", "buisson": "bush|berry bush|bushes", "ronces": "thorns", "fougeres": "ferns", "statue": "statue|statues|statuette|sculpture|sculptures",
    "surface": "surface", "profondeurs": "depths", "piedestal": "pedestal", "falaise": "cliff", "nacelle": "nacelle", "sol": "ground|floor",
    "caisse_de_bombes": "bomb crate", "bar": "bar", "navire": "airship|scaeroplane", "lit": "bed", "fenetre": "window", "mur": "wall", "coin": "corner",
    "coffre_fort": "strongboxer|safe", "piege": "mouse trap|trap", "coquillage": "shell|shells|clam", "vase": "vase", "urne": "urn|funeral urn", "bocal": "jar",
    "bassin": "basin|fountain", "bouton": "button", "stele": "stele|steles", "autel": "altar", "cage": "cage", "case": "cell", "touffe_d_herbe": "tuft of grass|grass|clover|clovers",
    "dalle": "square|tile", "cercle": "circle", "glyphe": "glyph", "panier": "basket|banana basket", "point_d_eau": "water|puddle", "tronc": "tree trunk|trunk|log", "souche": "stump",
    "arbre": "tree", "crotte": "poop", "parchemin": "parchment|scroll", "document": "notes|note|letter|document|message|page", "pot": "pot", "chaudron": "cauldron", "bol": "bowl",
    "telescope": "telescope", "traces_de_pas": "hoof prints|hoof tracks|footprints|tracks|claw marks", "cratere": "crater", "tapis": "rug|carpet",
    "charrette": "cart|wagon", "chateau_de_sable": "sand castle", "four": "stove|oven", "pilier": "pillar|column", "poubelle": "bin",
    "etabli": "workbench|bench|desk", "table": "table", "alambic": "alembic", "enclume": "anvil", "concasseur": "crusher",
    "lanterne": "lantern|lanterns", "lampe": "lamp", "brasero": "brazier", "torche": "torch",
    "tas_de_kamas": "pile of kamas|pile of coins", "panneau": "sign|poster|wanted poster|notice|board", "tableau": "painting", "mecanisme": "gear|mechanism",
    "bouteille": "bottle|bottles", "drapeau": "flag", "flamme": "flame|fire", "elements": "elements|objects", "armoire": "locker|wardrobe|shelf|cupboard",
    "cloche": "bell", "feu_de_camp": "campfire|bonfire", "algues": "seaweed", "corail": "coral", "roseaux": "reeds", "bambou": "bamboo", "robinet": "tap", "tamis": "siever|sieve",
    "poterie": "pottery", "minerai": "ore|gold ore|gemstones|ruby|flints", "toile": "web", "debris": "debris|wreckage", "lave": "lava",
    "tambour": "drum", "noix_de_coco": "coconut", "crochet": "hook", "gobelet": "goblet|cup", "module": "module", "roue": "wheel",
    "serrure": "lock|padlock", "piano": "piano", "boite": "box", "vanne": "valve", "traineau": "sleigh", "chaine": "chain|chains",
    "totem": "totem", "cercueil": "coffin", "sarcophage": "sarcophagus", "arche": "arch", "nid": "nest", "citadelle": "citadel", "ruines": "ruins",
    "trone": "throne", "chaise": "chair", "planches": "planks|wood|wood pile", "etoile": "star", "outil_de_chasse_au_tresor": "treasure hunt tool|hunt tool",
}
_SPELLINGS = sorted(((spelling, key) for key, words in _WORDS.items() for spelling in words.split("|")),
                    key=lambda pair: (-len(pair[0]), pair[0]))
_THING = re.compile(r"\b(" + "|".join(re.escape(spelling) for spelling, _ in _SPELLINGS) + r")(?![\w'’-])")
_KEYS = dict(_SPELLINGS)
_SIDES = (("top_left", r"top[- ]left|upper[- ]left"), ("top_right", r"top[- ]right|upper[- ]right"),
          ("bottom_left", r"bottom[- ]left|lower[- ]left"), ("bottom_right", r"bottom[- ]right|lower[- ]right"),
          ("left", r"left"), ("right", r"right"), ("top", r"top|upper|upwards"), ("bottom", r"bottom|lower|downwards"),
          ("center", r"cent(?:er|re|ral)|middle"))
_SIDE = tuple((key, re.compile(rf"\b(?:{words})\b")) for key, words in _SIDES)
KEYS = frozenset(_WORDS)
# Named alone, these are a way to take; any other noun only says where one is.
WAYS_THROUGH = frozenset({"porte", "grille_d_entree", "passage", "passage_secret", "escalier", "echelle", "teleporteur", "portail", "tunnel",
                          "trou", "trappe", "ascenseur", "transporteur_frigostien", "kart", "char_a_voile", "bateau", "barge", "diligence",
                          "voilier", "sous_marin", "plateforme", "tyrolienne", "faille", "tourbillon", "bouche_d_egout", "pont", "corde",
                          "canon", "navire", "nacelle", "tuyau", "sortie_nord", "sortie_sud", "sortie_est", "sortie_ouest"})
SIDES = tuple(key for key, _ in _SIDES)


def thing(text: str) -> str | None:
    """Key of the generic thing a short phrase names: its last listed noun."""
    found = None
    for match in _THING.finditer(text):
        found = _KEYS[match.group(1)]
    return found


# How the source describes a thing: Atlas key, spellings. Kept apart so "blue egg" stays an egg.
_LOOKS = {"blue": "blue", "red": "red", "green": "green", "white": "white", "yellow": "yellow", "black": "black",
          "purple": "purple|violet", "pink": "pink", "orange": "orange", "grey": "grey|gray", "golden": "golden|gold", "large": "large|big|giant|huge|enormous|tall", "small": "small|little|tiny",
          "wooden": "wooden", "broken": "broken|damaged|cracked", "buried": "buried", "glowing": "glowing|shiny|bright|luminous|phosphorescent|fluorescent|shining",
          "lit": "lit", "open": "open|opened", "closed": "closed", "pierced": "pierced", "dragon": "dragon", "frozen": "frozen",
          "same": "same", "flaming": "flaming", "ruined": "ruined|collapsed", "temporal": "temporal", "empty": "empty",
          "abandoned": "abandoned", "charred": "charred", "just_opened": "that just opened"}
_LOOK = re.compile(r"\b(" + "|".join(sorted((word for words in _LOOKS.values() for word in words.split("|")), key=len, reverse=True)) + r")\b")
_LOOK_KEYS = {word: key for key, words in _LOOKS.items() for word in words.split("|")}
LOOKS = frozenset(_LOOKS)


def look(text: str) -> tuple[list[str], str]:
    """Keys of the closed descriptions in a phrase, and the phrase without them."""
    return [_LOOK_KEYS[word] for word in _LOOK.findall(text)], _LOOK.sub(" ", text)


def unsaid(text: str) -> str:
    """What is left of a short phrase once its thing and its side are named."""
    last = None
    for last in _THING.finditer(text):
        pass
    if last is not None:
        text = f"{text[:last.start()]} {text[last.end():]}"
    for _, pattern in _SIDE:
        text = pattern.sub(" ", text)
    return text


def side(text: str) -> str | None:
    return next((key for key, pattern in _SIDE if pattern.search(text)), None)


_RIDE_KEYS = ("transporteur_frigostien", "kart", "char_a_voile", "bateau", "barge", "diligence", "voilier",
              "sous_marin", "ascenseur", "tyrolienne", "portail", "teleporteur")
RIDES = "|".join(sorted((spelling for key in _RIDE_KEYS for spelling in _WORDS[key].split("|")),
                        key=lambda spelling: (-len(spelling), spelling)))
