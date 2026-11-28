"""Numéros de téléphone guinéens : +224 suivi de 9 chiffres.

Plan de numérotation fermé à 9 chiffres (ARPT, communication à l'UIT de 2020).
Premiers chiffres acceptés : 6 (mobiles) et 3 (fixes). Ces préfixes sont à
confirmer auprès de l'ARPT ; les ajuster ici si besoin.
"""
import re

INDICATIF = "+224"
PREFIXES_ACCEPTES = ("6", "3")
LONGUEUR_NATIONALE = 9
VALEUR_PAR_DEFAUT = INDICATIF + " "

MESSAGE_INVALIDE = ("Numéro guinéen attendu : +224 suivi de 9 chiffres "
                    "commençant par 6 ou 3 (ex. +224 622 12 34 56).")


def numero_national(valeur):
    """Les 9 chiffres nationaux, ou None si la valeur n'est pas un numéro guinéen valide."""
    if valeur is None:
        return None
    texte = str(valeur).strip()
    # Séparateurs usuels tolérés : espaces, points, tirets, parenthèses.
    # Un seul « + », au début (éventuellement après une parenthèse : « (+224) »).
    debut = texte.lstrip("(")
    if not texte or re.search(r"[^\d\s.\-()+]", texte) or texte.count("+") > 1 or "+" in debut[1:]:
        return None
    texte = debut
    chiffres = re.sub(r"\D", "", texte)
    if texte.startswith("+"):
        if not chiffres.startswith("224"):
            return None  # Autre indicatif de pays.
        chiffres = chiffres[3:]
    elif chiffres.startswith("00224"):
        chiffres = chiffres[5:]
    elif chiffres.startswith("224") and len(chiffres) == 3 + LONGUEUR_NATIONALE:
        chiffres = chiffres[3:]
    if len(chiffres) != LONGUEUR_NATIONALE or not chiffres.startswith(PREFIXES_ACCEPTES):
        return None
    return chiffres


def normaliser_telephone(valeur):
    """Forme enregistrée en base : « +224622123456 », ou None si invalide."""
    national = numero_national(valeur)
    return INDICATIF + national if national else None


def format_telephone(valeur):
    """Affichage lisible : « +224 622 12 34 56 ». Une ancienne valeur invalide reste telle quelle."""
    national = numero_national(valeur)
    if not national:
        return "" if valeur is None else str(valeur)
    return f"{INDICATIF} {national[:3]} {national[3:5]} {national[5:7]} {national[7:]}"
