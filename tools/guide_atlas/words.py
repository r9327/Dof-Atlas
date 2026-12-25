"""French words of the Atlas guides: places, sides, directions and conditions."""
from __future__ import annotations

import re

# Objects a way names on their own: the two watches of Xélorium, one uses them there.
WATCHES = frozenset({15909, 15910})
SKIS = frozenset({11994, 11995, 11996, 11997})  # skis of Frigost: they take one to a zone
SKIS = frozenset({11994, 11995, 11996, 11997, 12003})
# Key of tools.ganymede_guides.places -> noun with its article.
PLACES = {
    "algues": "les algues", "arbre": "l'arbre", "arbre_a_lanternes": "l'arbre à lanternes", "arche": "l'arche",
    "arene": "l'arène", "armoire": "l'armoire", "ascenseur": "l'ascenseur", "atelier": "l'atelier",
    "atelier_des_alchimistes": "l'atelier des alchimistes", "atelier_des_bijoutiers": "l'atelier des bijoutiers",
    "atelier_des_bricoleurs": "l'atelier des bricoleurs", "atelier_des_bucherons": "l'atelier des bûcherons",
    "atelier_des_chasseurs": "l'atelier des chasseurs", "atelier_des_cordonniers": "l'atelier des cordonniers",
    "atelier_des_faconneurs": "l'atelier des façonneurs", "atelier_des_forgemages": "l'atelier des forgemages",
    "atelier_des_forgerons": "l'atelier des forgerons", "atelier_des_mineurs": "l'atelier des mineurs",
    "atelier_des_paysans": "l'atelier des paysans", "atelier_des_pecheurs": "l'atelier des pêcheurs",
    "atelier_des_sculpteurs": "l'atelier des sculpteurs", "atelier_des_tailleurs": "l'atelier des tailleurs",
    "auberge": "l'auberge", "autel": "l'autel", "avant_poste_des_voyageurs": "l'avant-poste des voyageurs",
    "bambouseraie": "la bambouseraie", "banque": "la banque", "barge": "la barge", "base": "la base",
    "bassin": "le bassin", "bateau": "le bateau", "batiment": "le bâtiment", "bibliotheque": "la bibliothèque",
    "boite": "la boîte", "bouche_d_egout": "la bouche d'égout", "bougie": "la bougie", "bouteille": "la bouteille",
    "boutique": "la boutique", "bouton": "le bouton", "buisson": "le buisson", "bureau": "le bureau",
    "cabane": "la cabane", "cabinet_du_docteur": "le cabinet du docteur", "cage": "la cage", "caisse": "la caisse",
    "cale": "la cale", "campement": "le campement", "canon": "le canon", "carte": "la carte",
    "cascade": "la cascade", "cathedrale": "la cathédrale", "cawotte": "la cawotte", "cercueil": "le cercueil",
    "chaine": "la chaîne", "chambre_forte": "la chambre forte", "champ": "le champ", "champignon": "le champignon",
    "champs": "les champs", "char_a_voile": "le char à voile", "charrette": "la charrette",
    "chateau": "le château", "chateau_de_sable": "le château de sable", "cimetiere": "le cimetière",
    "citadelle": "la citadelle", "cloche": "la cloche", "coffre": "le coffre", "coffre_fort": "le coffre-fort",
    "concombre_sauvage": "le concombre sauvage", "coquillage": "le coquillage", "corde": "la corde",
    "crane": "le crâne", "cratere": "le cratère", "cristal": "le cristal", "crochet": "le crochet",
    "crotte": "la crotte", "crypte": "la crypte", "dalle": "la dalle", "debris": "les débris",
    "diligence": "la diligence", "dimension": "la dimension", "distillerie": "la distillerie",
    "document": "le document", "dojo": "le dojo", "drapeau": "le drapeau", "echelle": "l'échelle",
    "eglise": "l'église", "egouts": "les égouts", "elements": "les éléments", "epave": "l'épave",
    "epicerie": "l'épicerie", "escalier": "l'escalier", "etable": "l'étable", "etabli": "l'établi",
    "etoile": "l'étoile", "faille": "la faille", "ferme": "la ferme", "feu_de_camp": "le feu de camp",
    "flamme": "la flamme", "fleur": "la fleur", "foret": "la forêt", "forge": "la forge", "four": "le four",
    "galerie": "la galerie", "gobelet": "le gobelet", "grenier": "le grenier",
    "grille_d_entree": "la grille d'entrée", "grotte": "la grotte", "gueule": "la gueule", "hall": "le hall",
    "hotel_de_vente": "l'hôtel de vente", "hotel_de_ville": "l'hôtel de ville", "idole": "l'idole",
    "kart": "le kart", "laboratoire": "le laboratoire", "labyrinthe": "le labyrinthe", "lanterne": "la lanterne",
    "latrines": "les latrines", "lave": "la lave", "levier": "le levier", "livre": "le livre",
    "machine": "la machine", "maison": "la maison", "mecanisme": "le mécanisme", "miausolee": "le miausolée",
    "milice": "la milice", "mine": "la mine", "minerai": "le minerai", "module": "le module", "musee": "le musée",
    "nid": "le nid", "noix_de_coco": "la noix de coco", "oeuf": "l'œuf", "os": "l'os",
    "outil_de_chasse_au_tresor": "l'outil de chasse au trésor", "palais": "le palais",
    "palais_de_bambou": "le palais de bambou", "panier": "le panier", "panneau": "le panneau",
    "passage": "le passage", "passage_secret": "le passage secret", "phare": "le phare", "piano": "le piano",
    "piege": "le piège", "pilier": "le pilier", "planches": "les planches", "plante": "la plante",
    "plateforme": "la plateforme", "point_d_eau": "le point d'eau", "pont": "le pont", "portail": "le portail",
    "porte": "la porte", "pot": "le pot", "poterie": "la poterie", "potion": "la potion",
    "poubelle": "la poubelle", "prison": "la prison", "puits": "le puits", "pyramide": "la pyramide",
    "quai": "le quai", "racine": "la racine", "refuge": "le refuge", "relais_routier": "le relais routier",
    "robinet": "le robinet", "rocher": "le rocher", "roue": "la roue", "ruche": "la ruche", "ruines": "les ruines",
    "sabloon": "le sabloon", "sacoche": "la sacoche", "salle": "la salle", "sanctuaire": "le sanctuaire",
    "seau": "le seau", "serre": "la serre", "serrure": "la serrure", "songe": "le songe",
    "sortie_est": "la sortie est", "sortie_nord": "la sortie nord", "sortie_ouest": "la sortie ouest",
    "sortie_sud": "la sortie sud", "sous_marin": "le sous-marin", "sous_sol": "le sous-sol",
    "souterrain": "le souterrain", "squelette": "le squelette", "statue": "la statue", "stele": "la stèle",
    "tambour": "le tambour", "tamis": "le tamis", "tapis": "le tapis", "tas_de_kamas": "le tas de kamas",
    "tas_de_sable": "le tas de sable", "taverne": "la taverne", "teleporteur": "le téléporteur",
    "telescope": "le télescope", "temple": "le temple", "tente": "la tente", "toile": "la toile",
    "tombe": "la tombe", "tombeau": "le tombeau", "tonneau": "le tonneau", "totem": "le totem",
    "touffe_d_herbe": "la touffe d'herbe", "tour": "la tour", "tour_des_voyageurs": "la tour des voyageurs",
    "tour_du_conseil": "la tour du conseil", "tourbillon": "le tourbillon", "traces_de_pas": "les traces de pas",
    "traineau": "le traîneau", "transporteur_frigostien": "le transporteur frigostien", "trappe": "la trappe",
    "tronc": "le tronc", "trone": "le trône", "trou": "le trou", "tunnel": "le tunnel", "tuyau": "le tuyau",
    "tyrolienne": "la tyrolienne", "vanne": "la vanne", "vase": "le vase", "voilier": "le voilier",
    "voliere": "la volière", "zone": "la zone", "surface": "la surface", "profondeurs": "les profondeurs",
    "piedestal": "le piédestal", "falaise": "la falaise", "nacelle": "la nacelle", "sol": "le sol",
    "caisse_de_bombes": "la caisse de bombes", "bar": "le bar", "navire": "le navire", "lit": "le lit",
    "fenetre": "la fenêtre", "mur": "le mur", "coin": "le coin", "case": "la case", "pierre": "la pierre",
    "tas_de_pierres": "le tas de pierres", "sac": "le sac", "cuve": "la cuve", "urne": "l'urne", "bocal": "le bocal",
    "souche": "la souche", "parchemin": "le parchemin", "chaudron": "le chaudron", "bol": "le bol", "table": "la table",
    "alambic": "l'alambic", "enclume": "l'enclume", "concasseur": "le concasseur", "lampe": "la lampe", "brasero": "le brasero",
    "torche": "la torche", "tableau": "le tableau", "corail": "le corail", "roseaux": "les roseaux", "bambou": "le bambou",
    "sarcophage": "le sarcophage", "chaise": "la chaise", "cercle": "le cercle", "glyphe": "le glyphe", "ronces": "les ronces",
    "fougeres": "les fougères",
}
SIDES = {"top_left": "en haut à gauche", "top_right": "en haut à droite", "bottom_left": "en bas à gauche",
         "bottom_right": "en bas à droite", "left": "à gauche", "right": "à droite", "top": "en haut",
         "bottom": "en bas", "center": "au centre"}
EXITS = {"left": "par la gauche", "right": "par la droite", "top": "par le haut", "bottom": "par le bas"}
DIRECTIONS = {"up": "en haut", "down": "en bas", "top": "en haut", "bottom": "en bas", "left": "à gauche", "right": "à droite", "back": "en arrière",
              "up-left": "en haut à gauche", "up-right": "en haut à droite", "down-left": "en bas à gauche",
              "down-right": "en bas à droite"}
LOOKS = {"blue": "bleu", "red": "rouge", "green": "vert", "white": "blanc",
         "yellow": "jaune", "black": "noir", "purple": "violet", "pink": "rose",
         "orange": "orange", "grey": "gris", "golden": "doré", "large": "grand",
         "small": "petit", "wooden": "en bois", "broken": "en mauvais état", "buried": "à moitié enterré",
         "glowing": "qui brille", "lit": "éclairé", "open": "ouvert", "closed": "fermé",
         "pierced": "avec un trou", "dragon": "en forme de dragon", "frozen": "pris dans la glace", "same": "(le même endroit)",
         "flaming": "en feu", "ruined": "en ruine", "temporal": "du temps", "empty": "vide",
         "abandoned": "à l'abandon", "charred": "brûlé", "just_opened": "qui vient de s'ouvrir"}
_FEMININE = {"blanc": "blanche", "violet": "violette", "gris": "grise", "vert": "verte"}
_AGREES = frozenset(LOOKS[key] for key in ("blue", "red", "green", "white", "yellow", "black", "purple", "pink", "grey", "golden", "open", "closed", "buried",
                                           "lit", "empty", "charred", "large", "small"))
_SHE = frozenset({"étoile", "armoire", "épave", "église", "échelle", "étable", "île", "arche", "idole", "auberge", "épicerie", "arène",
                  "algues", "archives", "catacombes", "fougères", "latrines", "planches", "racines", "ronces", "ruines", "traces"})
RELATIONS = {"behind": "derrière", "beside": "à côté de", "front": "devant", "under": "sous", "near": "près de", "in": "dans",
             "on": "sur", "with": "avec", "between": "entre", "left": "à gauche de", "right": "à droite de"}
RANKS = {"first": "la première salle", "second": "la deuxième salle", "third": "la troisième salle",
         "fourth": "la quatrième salle", "fifth": "la cinquième salle", "next": "la salle suivante",
         "last": "la dernière salle", "previous": "la salle précédente", "left": "la salle de gauche",
         "right": "la salle de droite", "boss": "la salle du boss", "throne": "la salle du trône"}
BAGS = {"quest_items": "dans vos objets de quête", "consumables": "dans vos consommables",
        "equipment": "dans vos équipements", "inventory": "dans votre inventaire", "resources": "dans vos ressources"}
UNITS = {"hour": "heure", "minute": "minute", "day": "jour", "turn": "tour", "second": "seconde"}
# Circumstance written before the gesture.
CONDITIONS = {
    "fight_won": "une fois le combat gagné", "everyone_done": "une fois que tous les personnages ont fini",
    "teleported": "une fois téléporté", "dungeon_done": "une fois le donjon terminé", "quest_done": "une fois la quête terminée",
    "arrived": "en arrivant", "done": "une fois terminé", "obtained": "une fois obtenu", "found": "une fois trouvé", "transformed": "une fois transformé",
    "for_success": "pour ce succès", "goal": "but", "objective": "objectif",
    "if_bontarian": "si vous êtes bontarien", "if_brakmarian": "si vous êtes brâkmarien", "if_neutral": "si vous êtes neutre",
    "if_alchemist": "si vous êtes alchimiste", "if_farmer": "si vous êtes paysan", "if_miner": "si vous êtes mineur",
    "if_lumberjack": "si vous êtes bûcheron", "if_hunter": "si vous êtes chasseur", "if_fisherman": "si vous êtes pêcheur",
    "for_quest": "pour commencer la quête", "optional": "facultatif", "if_needed": "si besoin", "if_fail": "en cas d'échec",
    "in_parallel": "en parallèle", "night": "la nuit", "day": "le jour", "end_of_dungeon": "à la fin du donjon",
    "last_room": "dans la dernière salle", "before_boss": "avant le boss", "before_fight": "avant le combat",
    "every_character": "avec tous les personnages", "otherwise": "sinon"}
JOBS = {"hunter": "chasseur", "farmer": "paysan", "alchemist": "alchimiste", "miner": "mineur", "lumberjack": "bûcheron",
        "fisherman": "pêcheur"}
# {0}, {1}: the numbers of the phrase; {job}: its jobs.
PHRASES = {
    "read_all": "Lire toute l'étape avant de commencer", "bonus_step": "Étape bonus", "gear": "Améliorer l'équipement",
    "profession": "Métier {job}, du niveau {0} au niveau {1}", "profession_up": "Monter le métier jusqu'au niveau {0}",
    "level_job": "Pour monter le métier {job} au niveau {0}, prévoir", "not_exit": "Ne pas sortir à la fin du donjon",
    "have_list": "Vérifier que vous avez", "prepare_list": "Préparer", "obtain_list": "Obtenir", "craft_list": "Fabriquer",
    "prerequisites": "Prérequis", "prerequisites_optional": "Prérequis facultatifs", "recipe": "Recette",
    "objectives": "Objectifs", "fight_steps": "Déroulement du combat", "possibilities": "{0} cas possibles",
    "nothing": "Vous n'obtenez rien", "attacked": "{0} à {1} monstres vous attaquent", "path_below": "Suivre le chemin de la capture",
    "place_below": "Se placer comme sur la capture", "positions": "Positions possibles", "positions_in_order": "Passer par ces positions, dans l'ordre", "kill_list": "Vaincre les monstres suivants",
    "talk_list": "Parler aux PNJ suivants", "levers_together": "Tous les personnages activent leur levier en même temps",
    "pass_map": "Passer par la carte pour faire avancer la quête", "quest_updated": "La quête avance",
    "dialogue": "Choisir les réponses suivantes", "capture_list": "À capturer", "consists": "Contenu : {0} quêtes, {1} donjon",
    "next_list": "La liste est plus bas", "one_order": "Un seul ordre suffit, voir la liste",
    "skip_step": "Si vous l'avez déjà, aller à la position donnée à la fin de l'étape suivante", "example": "Exemple", "boss_unlock": "Débloquer le boss",
    "level_advised": "Niveau conseillé : {0}", "world_tour": "Tour du monde", "daily": "Quête à refaire chaque jour",
    "tomorrow": "Revenir le lendemain", "next_step": "Passer à l'étape suivante", "summary": "Sommaire", "tips": "Conseils",
    "congratulations": "Fin de cette partie", "step": "Étape {0}", "legend": "Légende"}
SILENT = frozenset({"next_step", "congratulations", "tips", "step", "legend", "bonus_step", "summary"})
_NOUNS = {noun.split("'")[-1].split(" ")[-1] if "'" in noun else noun.split(" ", 1)[1]: noun for noun in PLACES.values()}
_MORE_NOUNS = {"quai": "le quai", "caverne": "la caverne", "île": "l'île", "village": "le village", "marché": "le marché",
               "monde": "le monde", "royaume": "le royaume", "territoire": "le territoire", "port": "le port",
               "plage": "la plage", "avant-poste": "l'avant-poste", "gare": "la gare", "donjon": "le donjon",
               "entrée": "l'entrée", "entrepôt": "l'entrepôt", "hôtel": "l'hôtel", "atelier": "l'atelier",
               "cité": "la cité", "station": "la station", "repaire": "le repaire", "antre": "l'antre",
               "manoir": "le manoir", "monastère": "le monastère", "théâtre": "le théâtre", "archives": "les archives",
               "catacombes": "les catacombes", "jardins": "les jardins", "jardin": "le jardin", "plaine": "la plaine",
               "plaines": "les plaines", "racines": "les racines", "racine": "la racine", "coin": "le coin", "mont": "le mont"}


def looked(noun: str, looks: tuple[str, ...] | list[str]) -> str:
    """"la porte" that is red, or small: "la porte rouge", "la petite porte"."""
    first = re.sub(r"^(?:l'|les |la |le )", "", noun).split(" ")[0]
    she, many = noun.startswith("la ") or first in _SHE, noun.startswith("les ")
    before, after = "", []
    for key in (LOOKS[name] for name in looks):
        look = key
        if look == "éclairé" and first in {"bougie", "lanterne"}:
            look = "allumé"
        if key in _AGREES or look == "allumé":
            look = (_FEMININE.get(look) or look + "e" * (look[-1] != "e")) if she else look
        if look.startswith(("grand", "petit")) and not many:
            before += look + " "
        else:
            after.append("de grande taille" if look == "grand" else "de petite taille" if look == "petit" else look + "s" * (many and look[-1] != "s" and key in _AGREES))
    if before:
        noun = re.sub(r"^(?:l'|la |le )", "la " if she else "le ", noun).replace(" ", f" {before}", 1)
    return " ".join([noun, *after])


def bare(noun: str) -> str:
    """"la porte" -> "porte"."""
    return noun[2:] if noun.startswith("l'") else noun.split(" ", 1)[1]


def with_article(name: str) -> str:
    """"Tour des ordres" -> "la Tour des ordres"; a name of unknown gender stays between quotes."""
    name = name.strip(" .")
    first = name.split(" ", 1)[0].lower()
    if first in ("le", "la", "les") or first.startswith("l'"):
        return name[0].lower() + name[1:]
    noun = _MORE_NOUNS.get(first) or _NOUNS.get(first)
    if noun is None:
        return f"« {name} »"
    return f"l'{name}" if noun.startswith("l'") else f"{noun.split(' ', 1)[0]} {name}"


def of(noun: str) -> str:
    """"de" contracted with the article of ``noun``."""
    if noun.startswith("le "):
        return "du " + noun[3:]
    if noun.startswith("les "):
        return "des " + noun[4:]
    return "de " + noun


def to(noun: str) -> str:
    if noun.startswith("le "):
        return "au " + noun[3:]
    if noun.startswith("les "):
        return "aux " + noun[4:]
    return "à " + noun


def times(fact: dict) -> str:
    return f" {fact['times']} fois" if fact.get("times", 1) > 1 else ""
