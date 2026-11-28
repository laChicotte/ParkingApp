"""Affichage des photos d'usagers, avec repli sur l'image par défaut."""
from io import BytesIO

from PIL import Image, ImageOps, ImageTk

from app.config import paths


def _vignette(source, size, master):
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail(size, Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(image, master=master)


def afficher_photo(label, path=None, size=(200, 200), content=None):
    """Montrer une photo (fichier ou octets) dans un Label ; sinon l'image par défaut.

    Retourne True si la photo demandée a pu être affichée.
    """
    sources = []
    if content is not None:
        sources.append(BytesIO(content))
    if path is not None:
        sources.append(path)
    for index, source in enumerate(sources + [paths.PROFIL_PATH]):
        try:
            rendered = _vignette(source, size, label)
        except (OSError, ValueError):
            continue
        label.config(image=rendered, text="")
        label.image = rendered  # Garder une référence, sinon Tk efface l'image.
        return index < len(sources)
    label.config(image="", text="Aucune photo")
    label.image = None
    return False
