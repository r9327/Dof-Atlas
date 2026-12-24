# Organizer : sessions, macros, Miroir et roue

Gère les fenêtres Dofus d'une équipe, de 1 à 8 personnages. Tout ce qui agit sur une
fenêtre vérifie d'abord que c'est la bonne.

## À trancher en premier

Compatibilité des macros et du Miroir avec les règles d'Ankama : #586. Les essais réels
sous Windows avec Dofus (#322) ne sont pas faits. Les tests simulés ne prouvent ni la
réception par le jeu, ni l'absence de perte.

## Règles de sécurité

- Une fenêtre est acceptée si son programme est un chemin absolu `Dofus.exe`; la classe
  Unity seule ne suffit pas. HWND et PID sont revérifiés avant chaque envoi.
- Aucun envoi vers une autre application, une fenêtre recyclée ou un ancien réglage. Si
  profil, favori, équipe ou mode change, l'action en cours est abandonnée.
- **Stop urgence** est toujours prioritaire et jamais partagé avec un autre raccourci.
  Après un Stop : plus d'envoi, plus de retour au favori.
- Un appui et son relâchement vont ensemble. Aucune touche ne reste enfoncée.
- Un seul moteur d'envoi (`SendInput`), un seul verrou (`MacroLock`), une seule action à
  la fois. Pas de deuxième moteur, pas de `PostMessage`.
- Le presse-papiers est rendu tel quel; s'il change pendant un envoi, on s'arrête.
- Le focus pris par l'utilisateur n'est jamais repris.
- Les événements synthétiques ne redéclenchent rien.
- En cas de doute, refuser et le dire. L'interface écrit « commandes transmises », jamais
  « reçues par Dofus ».

## Macros

- **Switch clic** : rejoue un clic dans chaque fenêtre, l'une après l'autre.
- **Direction**, **Personnage suivant**, **Auto-groupe**, **Zaap**.
- Auto-groupe exclut le lanceur, les noms vides et les doublons, garde l'ordre
  Organizer, n'attend pas après la dernière invitation.
- Zaap ferme son menu avant l'envoi, et l'interface dit accepté, refusé ou non confirmé.
- Vitesses : Classique, Normal, Rapide, Instantané. Un ancien profil n'est jamais accéléré
  sans choix du joueur. Rapide et Instantané restent à éprouver en jeu.

## Miroir

Mode exclusif : il grise les macros classiques. Mémorisé dans le profil.

- Source : le favori étoilé, au premier plan. Sans favori, rien n'est intercepté.
- Cibles : les autres fenêtres de l'équipe, dans l'ordre, l'une après l'autre.
- Pris en charge : clics gauche et droit, touches brèves sans modificateur, crans de
  molette. Position relative à la fenêtre.
- Non pris en charge : touche maintenue, combinaison, glisser-déposer, mouvement continu,
  envoi simultané ou en arrière-plan.
- Un geste fait pendant une diffusion attend son tour : quatre au plus, deux secondes au
  plus. Au-delà, changé de contexte ou ambigu, il est refusé et compté.
- Pendant le Miroir clavier, la souris reste libre. Elle n'est bloquée que lorsque le
  pointeur est réellement déplacé.
- Ces durées mesurent l'envoi, pas l'affichage dans Dofus.

## Roue de sélection

- Maintenir la touche l'affiche au centre de l'écran où se trouve la souris. Relâcher
  sur une part active le personnage; au centre, ramène Atlas; Échap ou sans mouvement,
  annule.
- La roue ne prend ni le focus ni les clics de Dofus.
- Parts égales dans l'ordre Organizer, sans emplacement vide. Une fenêtre détectée est
  ajoutée; un personnage retiré à la main le reste.
- Raccourci partagé avec un slot : la roue gagne quand elle est activée. La touche n'est
  pas bloquée dans Dofus.

## Essai réel à faire

1, 2, 4, 6 et 8 fenêtres; fenêtré et sans bordure; plusieurs écrans; 100 à 200 % de
DPI; Stop pendant un envoi; fenêtre fermée pendant un envoi; changement de favori;
rafale de clics. Noter version, SHA, pertes et durées.

## Où c'est dans le code

- `app/macros/` : une macro par fichier; plan du Miroir dans `mirror_plan.py`.
- `app/input/` : hooks clavier et souris, état et file (`input_state.py`).
- `app/core/runtime_state.py` (exécution), `macro_lock.py` (verrou et Stop).
- `app/pages/organizer_page.py`, `app/pages/organizer/` : interface et roue.
- `app/windows/` : focus, clics, fenêtres Unity.
- Tests : `tests/test_organizer_*.py`.
