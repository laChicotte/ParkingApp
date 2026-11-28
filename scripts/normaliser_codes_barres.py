"""Retire les zéros en tête des codes-barres usagers et renomme leurs photos.

Sans --apply : analyse seule, aucune écriture (ni base, ni photos).
Avec --apply : demande confirmation, écrit un fichier de sauvegarde CSV,
renomme les photos, met à jour la base dans une transaction, puis vérifie.
En cas d'échec de la base, les photos déjà renommées reprennent leur nom.

Le script peut être relancé sans risque : s'il n'y a rien à corriger,
il le dit et s'arrête.
"""
import argparse
import csv
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import paths  # noqa: E402
from app.utils.codes import normaliser_code_barre  # noqa: E402


def anciens_noms_photo(brut, code):
    """Noms qu'une photo a pu porter avec les versions précédentes."""
    brut = str(brut).strip()
    # L'ancienne version complétait à 6 chiffres le code saisi ou le code converti.
    noms = dict.fromkeys((brut, brut.zfill(6), code.zfill(6)))
    # Seuls des noms en chiffres peuvent désigner un fichier du dossier photos.
    return [nom for nom in noms if nom.isascii() and nom.isdigit() and nom != code]


def analyser(owners, images_dir):
    """Construit le plan sans rien modifier. Retourne (plan, blocages)."""
    blocages, par_code = [], {}
    changements, photos = [], []
    for owner in owners:
        brut = owner["code_barre"]
        code = normaliser_code_barre(brut)
        ident = f"usager {owner['id']} ({owner['prenom']} {owner['nom']})"
        if code is None:
            blocages.append(f"Code invalide pour {ident} : {brut!r}. Corrigez-le dans l'application.")
            continue
        par_code.setdefault(code, []).append((owner, brut))
        if str(brut) != code:
            changements.append((owner["id"], brut, code))

        cible = images_dir / f"{code}.png"
        sources = [images_dir / f"{nom}.png" for nom in anciens_noms_photo(brut, code)]
        sources = [source for source in sources if source.is_file()]
        if not sources:
            continue
        if cible.exists():
            blocages.append(f"Photos en conflit pour {ident} : {cible.name} existe déjà, ainsi que "
                            + ", ".join(s.name for s in sources) + ". Gardez la bonne et supprimez l'autre.")
        elif len(sources) > 1:
            blocages.append(f"Plusieurs anciennes photos pour {ident} : "
                            + ", ".join(s.name for s in sources) + ". Gardez la bonne et supprimez l'autre.")
        else:
            photos.append((sources[0], cible))

    for code, lignes in par_code.items():
        if len(lignes) > 1:
            detail = ", ".join(f"usager {o['id']} ({o['prenom']} {o['nom']}) = {b!r}" for o, b in lignes)
            blocages.append(f"Code {code} en double après retrait des zéros : {detail}. "
                            "Attribuez un autre code à l'un d'eux dans l'application.")
    return {"changements": changements, "photos": photos}, blocages


def afficher(plan, blocages):
    print(f"Codes à corriger en base : {len(plan['changements'])}")
    for owner_id, brut, code in plan["changements"]:
        print(f"  usager {owner_id} : {brut!r} -> {code!r}")
    print(f"Photos à renommer : {len(plan['photos'])}")
    for source, cible in plan["photos"]:
        print(f"  {source.name} -> {cible.name}")
    if blocages:
        print(f"\nBLOCAGES ({len(blocages)}) : rien ne sera modifié tant qu'ils existent.")
        for message in blocages:
            print(f"  - {message}")


def sauvegarder(plan, dossier):
    """Garde la trace exacte de chaque changement, pour revenir en arrière si besoin."""
    dossier.mkdir(parents=True, exist_ok=True)
    fichier = dossier / f"codes_barres_avant_migration_{datetime.now():%Y%m%d-%H%M%S}.csv"
    with fichier.open("w", newline="", encoding="utf-8-sig") as sortie:
        writer = csv.writer(sortie, delimiter=";")
        writer.writerow(["type", "id_ou_fichier", "avant", "apres"])
        for owner_id, brut, code in plan["changements"]:
            writer.writerow(["code", owner_id, brut, code])
        for source, cible in plan["photos"]:
            writer.writerow(["photo", "", source.name, cible.name])
    return fichier


def appliquer(db, plan):
    renommees = []
    try:
        for source, cible in plan["photos"]:
            if cible.exists():  # Ne jamais écraser, même si le dossier a changé depuis l'analyse.
                raise FileExistsError(f"{cible.name} est apparu depuis l'analyse.")
            source.rename(cible)
            renommees.append((source, cible))

        with db._connecter() as conn:
            try:
                conn.begin()
                with conn.cursor() as cursor:
                    for owner_id, brut, code in plan["changements"]:
                        # La condition sur l'ancienne valeur refuse une fiche modifiée entre-temps.
                        cursor.execute("UPDATE owners SET code_barre = %s WHERE id = %s AND code_barre = %s",
                                       (code, owner_id, brut))
                        if cursor.rowcount != 1:
                            raise RuntimeError(f"L'usager {owner_id} a changé depuis l'analyse.")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    except Exception:
        for source, cible in reversed(renommees):
            try:
                cible.rename(source)
            except OSError as error:
                print(f"ATTENTION : remettez à la main {cible.name} en {source.name} ({error}).")
        raise


def lire_owners(db):
    import pymysql
    with db._connecter() as conn:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT id, nom, prenom, code_barre FROM owners ORDER BY id")
            return cursor.fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Appliquer les corrections après confirmation.")
    parser.add_argument("--yes", action="store_true", help="Ne pas demander de confirmation (avec --apply).")
    args = parser.parse_args()

    from app.database import Bdonnee
    db = Bdonnee()
    print(f"Base : {db.db_name} sur {db.host}:{db.port}")
    print(f"Photos : {paths.IMAGES_DIR}\n")

    owners = lire_owners(db)
    plan, blocages = analyser(owners, paths.IMAGES_DIR)
    afficher(plan, blocages)
    if blocages:
        return 2
    if not plan["changements"] and not plan["photos"]:
        print("\nTout est déjà propre. Rien à faire.")
        return 0
    if not args.apply:
        print("\nAnalyse uniquement : rien n'a été modifié. Relancez avec --apply pour corriger.")
        return 0
    if not args.yes and input("\nTapez OUI pour appliquer : ").strip() != "OUI":
        print("Annulé : rien n'a été modifié.")
        return 1

    fichier = sauvegarder(plan, paths.EXPORTS_DIR)
    print(f"Sauvegarde des valeurs d'origine : {fichier}")
    appliquer(db, plan)
    print("Base mise à jour et photos renommées. Vérification…")

    restants, _ = analyser(lire_owners(db), paths.IMAGES_DIR)
    if restants["changements"] or restants["photos"]:
        print("ATTENTION : la vérification trouve encore des éléments à corriger. Relancez le script.")
        return 3
    print(f"Terminé : {len(plan['changements'])} code(s) corrigé(s), {len(plan['photos'])} photo(s) renommée(s).")
    return 0


def lancer():
    """Dans l'exe, garder la fenêtre ouverte pour lire le résultat ou l'erreur."""
    if not getattr(sys, "frozen", False):
        return main()
    try:
        code = main()
    except Exception as error:  # Afficher l'erreur au lieu de fermer la console.
        # Un échec dans appliquer() annule la base et remet les photos.
        print(f"\nERREUR : {error}\nSi « Base mise à jour » n'apparaît pas plus haut, rien n'a été modifié.")
        code = 1
    input("\nAppuyez sur Entrée pour fermer cette fenêtre.")
    return code


if __name__ == "__main__":
    sys.exit(lancer())
