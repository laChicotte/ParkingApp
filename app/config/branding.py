"""Identité commune de l'application de gestion du parking de l'UKAG."""
import base64
import mimetypes

from PIL import Image, ImageTk

from app.config import paths

APP_NAME = "UKAG Parking"
APP_VERSION = "1.2.0"
UNIVERSITY_NAME = "Université Kofi Annan de Guinée"
SERVICE_NAME = "Gestion du parking universitaire"


# Identifiant Windows de l'application : sans lui, la barre des tâches range la
# fenêtre sous python.exe et affiche l'icône de Python. Repris par l'installateur.
APP_USER_MODEL_ID = "UKAG.Parking"
TAILLES_ICONE = (16, 24, 32, 48, 64, 128, 256)


def declarer_application_windows():
    """À appeler avant la création de la première fenêtre."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass  # Hors Windows : sans effet.


def appliquer_icone(window):
    """Logo de l'UKAG pour la barre de titre, la barre des tâches et Alt+Tab.

    Plusieurs tailles : Windows choisit la plus nette pour chaque emplacement.
    Les fenêtres secondaires héritent de l'icône (option par défaut).
    """
    try:
        with Image.open(paths.LOGO_PATH) as source:
            logo = source.convert("RGBA")
    except OSError:
        return []
    images = []
    for taille in TAILLES_ICONE:
        image = logo.copy()
        image.thumbnail((taille, taille), Image.Resampling.LANCZOS)
        images.append(ImageTk.PhotoImage(image, master=window))
    window.iconphoto(True, *images)
    window._icones_ukag = images  # Garder une référence, sinon Tk efface les images.
    return images


def load_logo(master, size=(80, 80)):
    """Dimensionne le logo sans le déformer ; le widget garde sa référence."""
    try:
        with Image.open(paths.LOGO_PATH) as source:
            image = source.convert("RGBA")
            image.thumbnail(size, Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(image, master=master)
    except OSError:
        return None


def logo_data_uri():
    """Embarque le logo dans les exports pour conserver leur autonomie."""
    if not paths.LOGO_PATH.is_file():
        return ""
    mime = mimetypes.guess_type(paths.LOGO_PATH.name)[0] or "image/png"
    encoded = base64.b64encode(paths.LOGO_PATH.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"
