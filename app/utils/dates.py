"""Affichage des dates et heures de passage, et calcul des périodes de filtre."""
from datetime import date, datetime, time, timedelta

PERIODES = ("Aujourd'hui", "Hier", "7 derniers jours", "30 derniers jours", "Tout l'historique")


def bornes_periode(periode, aujourd_hui=None):
    """(début, fin) inclusifs pour une période ; (None, None) pour tout l'historique."""
    jour = aujourd_hui or date.today()
    if periode == "Aujourd'hui":
        return jour, jour
    if periode == "Hier":
        veille = jour - timedelta(days=1)
        return veille, veille
    if periode == "7 derniers jours":
        return jour - timedelta(days=6), jour
    if periode == "30 derniers jours":
        return jour - timedelta(days=29), jour
    return None, None


def _en_heure(valeur):
    """MySQL renvoie TIME sous forme de timedelta ; accepter aussi time et texte."""
    if isinstance(valeur, timedelta):
        secondes = int(valeur.total_seconds()) % 86400
        return time(secondes // 3600, secondes % 3600 // 60, secondes % 60)
    if isinstance(valeur, time):
        return valeur
    if isinstance(valeur, str):
        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                return datetime.strptime(valeur, fmt).time()
            except ValueError:
                pass
    return None


def format_date(valeur):
    if isinstance(valeur, (date, datetime)):
        return valeur.strftime("%d/%m/%Y")
    return "Date inconnue" if valeur in (None, "", "0000-00-00") else str(valeur)


def format_heure(valeur):
    heure = _en_heure(valeur)
    return heure.strftime("%H:%M") if heure else (str(valeur) if valeur else "—")


def moment(jour, heure):
    """datetime d'un passage, ou None si la date ou l'heure est inconnue."""
    heure = _en_heure(heure)
    if not isinstance(jour, date) or heure is None:
        return None
    jour = jour.date() if isinstance(jour, datetime) else jour
    return datetime.combine(jour, heure)


def format_duree(depuis, maintenant=None):
    """Durée lisible depuis un passage : « 45 min », « 2 h 05 », « 3 j 4 h »."""
    if depuis is None:
        return "—"
    secondes = max(0, int(((maintenant or datetime.now()) - depuis).total_seconds()))
    minutes = secondes // 60
    if minutes < 60:
        return f"{minutes} min"
    heures, minutes = divmod(minutes, 60)
    if heures < 24:
        return f"{heures} h {minutes:02d}"
    jours, heures = divmod(heures, 24)
    return f"{jours} j {heures} h"
