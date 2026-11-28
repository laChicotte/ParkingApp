"""Forme unique des codes-barres usagers : des chiffres, sans zéro en tête.

Toute valeur lue (douchette en chiffres, douchette QWERTY sur clavier AZERTY,
saisie manuelle, ancienne valeur en base) passe par normaliser_code_barre
avant d'être comparée, enregistrée ou utilisée comme nom de photo.
"""

# Touches de la rangée des chiffres d'un clavier AZERTY sans Maj.
# Une douchette réglée en QWERTY envoie ces caractères au lieu des chiffres.
AZERTY_CHIFFRES = {
    'à': '0', '&': '1', 'é': '2', '"': '3', "'": '4',
    '(': '5', '-': '6', 'è': '7', '_': '8', 'ç': '9',
}

# Même limite que la colonne owners.code_barre (VARCHAR(100)).
LONGUEUR_MAX = 100


def normaliser_code_barre(valeur):
    """Retourne le code sous sa forme canonique ('012345' -> '12345').

    Retourne None si la valeur ne donne pas un nombre strictement positif :
    vide, lettres, symboles inconnus, uniquement des zéros ou trop long.
    """
    if valeur is None or isinstance(valeur, bool):
        return None
    texte = "".join(AZERTY_CHIFFRES.get(char, char) for char in str(valeur).strip())
    # isascii écarte les chiffres Unicode (², ٣…) que isdigit accepterait.
    if not texte or not texte.isascii() or not texte.isdigit():
        return None
    texte = texte.lstrip('0')
    if not texte or len(texte) > LONGUEUR_MAX:
        return None
    return texte
