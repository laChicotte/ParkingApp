"""
Point d'entrée principal de l'application ParkingApp
"""
import os

# Supprimer l'avertissement Qt/Wayland d'OpenCV
os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = ''

from app.core.main_window import MainWindow
from app.config import branding, paths
from app.database import Bdonnee
from pymysql import MySQLError
from app.config.installation import configure_database, create_first_admin


def avertir_codes_a_normaliser(database):
    """Signaler une base pas encore passée au format sans zéro en tête."""
    restants = database.compter_codes_a_normaliser()
    if not restants:
        return
    from tkinter import Tk, messagebox
    outil = ("« Mettre à jour les codes-barres » dans le menu Démarrer > UKAG Parking"
             if paths.IS_FROZEN else "scripts\\normaliser_codes_barres.py")
    window = Tk()
    branding.appliquer_icone(window)
    window.withdraw()
    messagebox.showwarning(
        "Codes-barres à mettre à jour",
        f"{restants} code(s)-barres commencent encore par un zéro.\n"
        "Ces usagers seront refusés au scan tant que la base n'est pas mise à jour.\n\n"
        f"Fermez UKAG Parking et lancez {outil}.",
        parent=window)
    window.destroy()


def main():
    """Fonction principale de l'application"""
    # Avant toute fenêtre : la barre des tâches affiche alors le logo, pas Python.
    branding.declarer_application_windows()
    # S'assurer que les répertoires existent
    paths.ensure_directories()

    if paths.IS_FROZEN and not paths.CONFIG_FILE.exists():
        if not configure_database():
            return
    # Préparer MySQL avant d'ouvrir l'accueil, qui n'effectue aucune requête.
    while True:
        try:
            database = Bdonnee()
            break
        except (OSError, ValueError, TypeError, MySQLError, RuntimeError) as error:
            if paths.IS_FROZEN:
                if configure_database(error=error):
                    continue
                return
            print(f"Démarrage impossible : {error}")
            print("Vérifiez MySQL et resources/config/config.json.")
            raise SystemExit(1) from None
    if paths.IS_FROZEN and not create_first_admin(database):
        return
    avertir_codes_a_normaliser(database)

    # Créer et lancer la fenêtre principale
    app = MainWindow()
    app.run()


if __name__ == "__main__":
    main()
