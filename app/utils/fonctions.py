# coding:utf-8
# from subprocess import *
import os
from tkinter import *
from datetime import datetime
from tkinter import messagebox
import cv2
test = False


# Verification du numero de telephone
def test_phone(a):
    try:
        a = int(a)
    except ValueError:
        return False, "Ce n'est pas un numéro que vous avez saisi"
    if int(610000000) < a < int(669999999):
        return True, ''
    else:
        return False, str(a) + " n'est pas un numéro tél valide !"


# Heures et date du 20e jour precedent
def today(n):
    presently = datetime.now()
    if n == 0:
        # Retoune l'heure sous le format d'une chaine de : 14h20min
        return str(presently.strftime('%Hh%Mmin'))
    if n == 1:
        # Retoune la date sous le format d'une chaine de : 20-07-2020
        return str(presently.strftime('%d-%m-%Y'))


TITRE_WEBCAM = "Webcam - Espace pour capturer, Q ou Echap pour annuler"


def capturer_photo():
    """Ouvre la webcam et retourne la photo en PNG (octets), sans rien écrire sur le disque.

    Retourne None si la capture est annulée ou impossible. L'appelant décide
    quand enregistrer la photo, par exemple seulement après l'enregistrement en base.
    """
    cap = cv2.VideoCapture(0)  # Première caméra
    if not cap.isOpened():
        messagebox.showerror("Webcam", "Impossible d'accéder à la webcam.")
        return None
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                messagebox.showerror("Webcam", "Impossible de lire l'image de la webcam.")
                return None
            cv2.imshow(TITRE_WEBCAM, frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord(' '):
                encoded, content = cv2.imencode('.png', cv2.resize(frame, (722, 712)))
                if not encoded:
                    messagebox.showerror("Webcam", "Impossible de préparer la photo.")
                    return None
                return content.tobytes()
            if key in (ord('q'), ord('Q'), 27):
                return None
            # Fenêtre fermée avec la croix : même effet qu'une annulation.
            if cv2.getWindowProperty(TITRE_WEBCAM, cv2.WND_PROP_VISIBLE) < 1:
                return None
    finally:
        cap.release()
        cv2.destroyAllWindows()


def capture_with_preview(image_name):
    """Prendre une photo et remplacer celle de l'usager. Retourne True si enregistrée.

    Lève OSError ou ValueError si l'écriture échoue ; l'ancienne photo est alors conservée.
    """
    content = capturer_photo()
    if content is None:
        return False
    from app.config import paths
    from app.utils.photos import save_photo_atomic
    paths.IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    save_photo_atomic(paths.get_image_save_path(f"{image_name}.png"), content)
    return True
