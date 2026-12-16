# Organizer — instructions de contribution

Organizer est une application Qt pour Windows. [Le README](README.md) décrit le lancement, la validation et la distribution. Garder les contrôles de focus, de destination et d’arrêt d’urgence dans le moteur canonique. Les positions dans la liste et les identifiants de fenêtre ne deviennent jamais des identités persistantes de personnage.

Avant une extraction, suppression ou modification de dépendances, examiner les relations Graphify au SHA courant et confirmer les consommateurs, ressources et chargements dynamiques dans le code. Une relation inférée est une piste à vérifier. Les changements de code nécessitent des tests ciblés. Les réglages persistants doivent conserver les transactions existantes et les tests utilisent des répertoires isolés.

Exécuter la CI Windows une fois le candidat complet. Consigner séparément les résultats des tests, de la compilation, du démarrage hors écran et de la recette Windows avec de véritables clients DOFUS. Conserver les preuves d’échec et le SHA de la vérification.
