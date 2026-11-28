"""Contrôle et nettoyage des saisies avant tout envoi en base.

Chaque fonction de formulaire retourne (valeurs nettoyées, erreurs par champ).
Les longueurs maximales suivent les colonnes MySQL, pour ne jamais laisser
la base refuser une saisie avec un message technique.
"""
import re
import unicodedata

from app.utils.codes import normaliser_code_barre
from app.utils.telephone import MESSAGE_INVALIDE, normaliser_telephone

COULEURS = ("Rouge", "Noire", "Bleue", "Blanche", "Cendre", "Autres")
STATUTS = ("Etudiant", "Enseignant", "Personnel", "Autre")

# Lettres (accents compris), espaces, apostrophes, tirets et points : noms guinéens et étrangers.
_NOM = re.compile(r"^[^\W\d_]+(?:[ '’.\-][^\W\d_]+)*\.?$", re.UNICODE)
_PLAQUE = re.compile(r"^[A-Z0-9]+(?:[ \-][A-Z0-9]+)*$")
_MATRICULE = re.compile(r"^[A-Za-z0-9]+(?:[ /\-._][A-Za-z0-9]+)*$")
_MARQUE = re.compile(r"^[\w'’.&+\-]+(?: [\w'’.&+\-]+)*$", re.UNICODE)
_USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{2,49}$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")

MOT_DE_PASSE_MIN = 8
MOT_DE_PASSE_MAX_OCTETS = 72  # Limite de bcrypt.


def nettoyer(valeur):
    """Retirer les espaces superflus ; None si la valeur contient des caractères de contrôle."""
    texte = unicodedata.normalize("NFC", str(valeur if valeur is not None else ""))
    if any(unicodedata.category(char) in ("Cc", "Cf") for char in texte):
        return None
    return " ".join(texte.split())


def _texte(valeurs, erreurs, champ, *, obligatoire, maximum, motif=None, message="", transformer=None):
    texte = nettoyer(valeurs.get(champ, ""))
    if texte is None:
        erreurs[champ] = "Caractères non autorisés (retour à la ligne, tabulation…)."
        return ""
    if transformer:
        texte = transformer(texte)
    if not texte:
        if obligatoire:
            erreurs[champ] = "Ce champ est obligatoire."
        return ""
    if len(texte) > maximum:
        erreurs[champ] = f"{maximum} caractères au maximum."
    elif motif is not None and not motif.match(texte):
        erreurs[champ] = message
    return texte


def _telephone(valeurs, erreurs, champ="telephone"):
    brut = nettoyer(valeurs.get(champ, "")) or ""
    # Le champ est prérempli avec « +224 » : seul, il compte comme vide.
    if brut in ("", "+224", "+"):
        erreurs[champ] = "Ce champ est obligatoire."
        return ""
    numero = normaliser_telephone(brut)
    if numero is None:
        erreurs[champ] = MESSAGE_INVALIDE
        return ""
    return numero


def valider_usager(valeurs):
    """Formulaire Usagers et motos. Retourne (valeurs nettoyées, erreurs)."""
    erreurs = {}
    propres = {
        "nom": _texte(valeurs, erreurs, "nom", obligatoire=True, maximum=100, motif=_NOM,
                      message="Lettres, espaces, apostrophes et tirets uniquement."),
        "prenom": _texte(valeurs, erreurs, "prenom", obligatoire=True, maximum=100, motif=_NOM,
                         message="Lettres, espaces, apostrophes et tirets uniquement."),
        "matricule": _texte(valeurs, erreurs, "matricule", obligatoire=False, maximum=50, motif=_MATRICULE,
                            message="Lettres, chiffres et / - . _ uniquement."),
        "telephone": _telephone(valeurs, erreurs),
        "plaque": _texte(valeurs, erreurs, "plaque", obligatoire=True, maximum=20, motif=_PLAQUE,
                         message="Lettres, chiffres, espaces et tirets uniquement (ex. RC 1234 A).",
                         transformer=str.upper),
        "marque": _texte(valeurs, erreurs, "marque", obligatoire=False, maximum=100, motif=_MARQUE,
                         message="Caractères non autorisés dans la marque."),
    }
    code = normaliser_code_barre(valeurs.get("code_barre"))
    if code is None:
        erreurs["code_barre"] = ("Ce champ est obligatoire." if not str(valeurs.get("code_barre") or "").strip()
                                 else "Chiffres uniquement, et pas seulement des zéros.")
    propres["code_barre"] = code or ""
    for champ, choix in (("couleur", COULEURS), ("statut", STATUTS)):
        valeur = str(valeurs.get(champ, "")).strip()
        if valeur not in choix:
            erreurs[champ] = "Choisissez une valeur dans la liste."
        propres[champ] = valeur
    return propres, erreurs


def valider_compte(valeurs, nouveau):
    """Formulaire Comptes d'accès. Le mot de passe n'est contrôlé qu'à la création."""
    erreurs = {}
    propres = {
        "username": _texte(valeurs, erreurs, "username", obligatoire=True, maximum=50, motif=_USERNAME,
                           message="3 à 50 caractères : lettres, chiffres, point, tiret ou _, sans espace."),
        "nom": _texte(valeurs, erreurs, "nom", obligatoire=True, maximum=100, motif=_NOM,
                      message="Lettres, espaces, apostrophes et tirets uniquement."),
        "prenom": _texte(valeurs, erreurs, "prenom", obligatoire=True, maximum=100, motif=_NOM,
                         message="Lettres, espaces, apostrophes et tirets uniquement."),
        "telephone": _telephone(valeurs, erreurs),
        "email": _texte(valeurs, erreurs, "email", obligatoire=True, maximum=255, motif=_EMAIL,
                        message="Adresse email invalide.", transformer=str.lower),
    }
    if nouveau:
        # Le mot de passe n'est jamais nettoyé : les espaces en font partie.
        mot_de_passe = str(valeurs.get("password") or "")
        if not mot_de_passe:
            erreurs["password"] = "Ce champ est obligatoire."
        elif len(mot_de_passe) < MOT_DE_PASSE_MIN:
            erreurs["password"] = f"{MOT_DE_PASSE_MIN} caractères au minimum."
        elif len(mot_de_passe.encode("utf-8")) > MOT_DE_PASSE_MAX_OCTETS:
            erreurs["password"] = "Mot de passe trop long (72 octets au maximum)."
        elif any(unicodedata.category(char) == "Cc" for char in mot_de_passe):
            erreurs["password"] = "Caractères non autorisés dans le mot de passe."
        propres["password"] = mot_de_passe
    return propres, erreurs
