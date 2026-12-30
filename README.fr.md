# Passerelle pour Dropbox

[English version](README.md)

Une application graphique simple pour utiliser Dropbox sous Linux sans jamais ouvrir de terminal. Elle repose sur [rclone](https://rclone.org), inclus dans le paquet.

![Mes fichiers](docs/files-fr.png)

## Ce qu'elle fait

- **Mes fichiers :** parcourir, envoyer (glisser-déposer possible), télécharger, renommer, supprimer, créer des liens de partage.
- **Un seul dossier Dropbox :** tout Dropbox apparaît dans le gestionnaire de fichiers. Les fichiers sont en streaming, c'est-à-dire téléchargés seulement quand on les ouvre.
- **Dossiers en local :** les dossiers choisis sont gardés en entier sur l'ordinateur et synchronisés dans les deux sens. Ils restent à leur place dans le dossier Dropbox, marqués d'une flèche, et marchent sans Internet.
- **Icône près de l'horloge :** elle montre si tout est à jour, en cours de synchronisation ou à vérifier.
- **Copies de dossiers :** vers Dropbox ou l'inverse, à la demande ou automatiquement. Une copie ne supprime jamais rien.
- **Réglages d'espace disque :** taille et durée du cache, espace à laisser libre, que faire quand la place manque.
- **Français et anglais,** selon la langue du système ou au choix dans le menu.

![Sur cet ordinateur](docs/computer-fr.png)

## Installation

1. Télécharger le fichier `.deb` depuis la page Releases.
2. Double-cliquer dessus, puis choisir Installer.
3. Ouvrir **Passerelle pour Dropbox** et connecter son compte.

Il faut un PC 64 bits (amd64) avec Ubuntu 22.04, Debian 12, Linux Mint 21 ou plus récent. Les quelques dépendances (Python 3, GTK 3, FUSE, AppIndicator) sont déjà présentes sur la plupart des bureaux.

## État du projet

Les tests utilisent un Dropbox simulé (connexion, transferts, streaming, conflits, synchronisations coupées, disque plein). L'usage avec un vrai compte Dropbox a encore été peu testé : commencez par un dossier sans importance, car dans les dossiers en local les suppressions partent aussi vers Dropbox.

## Bon à savoir

- Les comptes sont enregistrés dans la configuration habituelle de rclone (`~/.config/rclone/rclone.conf`). Toute personne qui peut lire ce fichier a accès au compte.
- Les fichiers en local sont rangés dans `~/.local/share/passerelle-dropbox/local` (modifiable) et apparaissent dans le dossier Dropbox sous forme de raccourcis. Désinstaller l'application ne les supprime pas.
- GNOME sans modification, comme sur Debian, cache ces icônes tant que l'extension AppIndicator n'est pas activée. Ubuntu, KDE, Cinnamon et Xfce les affichent.
- Si un rclone plus récent est installé sur le système, l'application l'utilise.
- Si plus de la moitié d'un dossier en local disparaît d'un côté, la synchronisation s'arrête et demande votre accord avant de supprimer quoi que ce soit.

## Construire le paquet

```sh
./build.sh        # télécharge rclone, vérifie son SHA-256, écrit dist/*.deb
sudo ./tests/run.sh
```

Créer une version sur GitHub avec une étiquette comme `v1.4.1` (ou pousser cette étiquette) construit le paquet, le teste et l'ajoute à la version.

## Ajouter une langue

Copier `src/lang/en.json` vers `src/lang/<code>.json` (par exemple `de.json`), traduire les valeurs et renseigner `_name`. Les clés sont les textes français du code. `python3 tests/test_langue.py` signale ce qui manque.

## Licence

[MIT](LICENSE). rclone est aussi sous licence MIT. Projet indépendant, sans lien avec Dropbox, Inc.
