# Réglages dmgbuild pour la fenêtre d'installation macOS de Stockage.
# Appelé par scripts/build_macos.sh :
#   dmgbuild -s packaging/dmg_settings.py -D root=... -D app=... -D readme=... "Stockage" <sortie.dmg>
# Le fond (background.png + background@2x.png) est rendu à partir de
# packaging/dmg/background.html. Finder dessine les noms en noir : fond clair.
import os

ROOT = os.path.abspath(defines["root"])
APP = defines["app"]
README = defines["readme"]

volume_name = "Stockage"
format = "UDZO"
filesystem = "HFS+"
files = [APP, README]
symlinks = {"Applications": "/Applications"}
icon = os.path.join(ROOT, "packaging", "assets", "Stockage.icns")  # icône du volume monté

# Fenêtre : 660 × 576 pt. Le fond fait 660 × 536 pt et Finder l'affiche à
# partir du haut de la zone de contenu. Sur macOS 27, la barre d'onglets et
# les barres du bas prennent 146 pt (67 en haut, 79 en bas) : le bas de
# l'image est rogné et tout le contenu utile tient dans les 430 premiers
# points. (La barre de titre seule sur les anciens macOS : non vérifié.)
# y est mesuré depuis le bas de l'écran : une grande valeur fait ouvrir la
# fenêtre près du haut de l'écran, quelle que soit la taille de celui-ci.
window_rect = ((310, 100000), (660, 576))
background = os.path.join(ROOT, "packaging", "dmg", "background.png")
default_view = "icon-view"
icon_size = 104.0
text_size = 13.0
label_pos = "bottom"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
hide_extensions = ["LISEZ-MOI - Ouvrir Stockage.txt"]
# macOS 26+ affiche les fichiers cachés du volume : on marque les fichiers
# techniques comme invisibles.
hide = [".background.tiff", ".VolumeIcon.icns"]

# Positions (en points, depuis le coin haut gauche de la zone de contenu).
# À garder en phase avec packaging/dmg/background.html (flèche, encart).
icon_locations = {
    "Stockage.app": (178, 222),
    "Applications": (482, 222),
    "LISEZ-MOI - Ouvrir Stockage.txt": (88, 338),
    # Fichiers techniques : garés sous la fenêtre pour ceux dont le Finder
    # affiche les fichiers cachés (⌘⇧.) ; la barre d'état indique alors
    # « 5 items » au lieu de 3, sans rien afficher sur le fond.
    ".background.tiff": (330, 700),
    ".VolumeIcon.icns": (430, 700),
}
