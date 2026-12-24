"""French words of the Atlas guides: places, sides, directions and conditions."""
from __future__ import annotations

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
    "voliere": "la volière", "zone": "la zone",
}
SIDES = {"top_left": "en haut à gauche", "top_right": "en haut à droite", "bottom_left": "en bas à gauche",
         "bottom_right": "en bas à droite", "left": "à gauche", "right": "à droite", "top": "en haut",
         "bottom": "en bas", "center": "au centre"}
EXITS = {"left": "par la gauche", "right": "par la droite", "top": "par le haut", "bottom": "par le bas"}
DIRECTIONS = {"up": "en haut", "down": "en bas", "left": "à gauche", "right": "à droite", "back": "en arrière",
              "up-left": "en haut à gauche", "up-right": "en haut à droite", "down-left": "en bas à gauche",
              "down-right": "en bas à droite"}
CONDITIONS = {"bontarian": "Bontariens", "brakmarian": "Brâkmariens", "neutral": "personnages neutres",
              "optional": "facultatif", "night": "la nuit", "day": "le jour", "end_of_dungeon": "à la fin du donjon",
              "last_room": "dernière salle", "before_boss": "avant le boss", "in_group": "en groupe"}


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
