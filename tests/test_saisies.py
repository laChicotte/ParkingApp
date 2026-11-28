"""Contrôle des saisies : téléphone guinéen, champs nettoyés, rôles protégés."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.utils.photos import photo_path
from app.utils.telephone import format_telephone, normaliser_telephone
from app.utils.validation import valider_compte, valider_usager
from app.views.user_management_view import (UserManagementView, refus_modification, refus_suppression,
                                            roles_attribuables)


class TelephoneTests(unittest.TestCase):
    def test_guinean_numbers_in_usual_forms(self):
        for saisie in ('+224 622 12 34 56', '+224622123456', '622123456', '622 12 34 56',
                       '00224 622 12 34 56', '224622123456', '+224-622.12.34.56', '(+224) 622123456'):
            with self.subTest(saisie=saisie):
                self.assertEqual(normaliser_telephone(saisie), '+224622123456')

    def test_fixed_line_prefix_is_accepted(self):
        self.assertEqual(normaliser_telephone('+224 300 12 34 56'), '+224300123456')

    def test_invalid_or_foreign_numbers_are_refused(self):
        for saisie in ('', '+224', '+224 62212345', '+224 6221234567', '+224 122 12 34 56',
                       '+33 6 12 34 56 78', '+221 771234567', '62212345a', '622+123456',
                       None, '+224 ٦٢٢١٢٣٤٥٦'):
            with self.subTest(saisie=saisie):
                self.assertIsNone(normaliser_telephone(saisie))

    def test_display_format_and_legacy_values(self):
        self.assertEqual(format_telephone('622123456'), '+224 622 12 34 56')
        self.assertEqual(format_telephone('+224622123456'), '+224 622 12 34 56')
        self.assertEqual(format_telephone('12'), '12')  # Ancienne valeur invalide, affichée telle quelle.

    def test_account_photo_keeps_its_name_whatever_the_format(self):
        self.assertEqual(photo_path('users', '+224 622 12 34 56').name, '622123456.png')
        self.assertEqual(photo_path('users', '622123456').name, '622123456.png')


def usager(**changes):
    values = dict(nom='Diallo', prenom='Mamadou Aliou', matricule='UKAG-2024/017', telephone='+224 622123456',
                  plaque='rc  1234 a', code_barre='012345', marque='TVS', couleur='Bleue', statut='Etudiant')
    values.update(changes)
    return values


class UsagerValidationTests(unittest.TestCase):
    def test_values_are_cleaned_before_saving(self):
        propres, erreurs = valider_usager(usager(nom='  Diallo  ', prenom="N'Faly  Kéïta"))
        self.assertEqual(erreurs, {})
        self.assertEqual(propres['nom'], 'Diallo')
        self.assertEqual(propres['prenom'], "N'Faly Kéïta")
        self.assertEqual(propres['plaque'], 'RC 1234 A')       # majuscules, espaces simples
        self.assertEqual(propres['telephone'], '+224622123456')
        self.assertEqual(propres['code_barre'], '12345')

    def test_dangerous_or_malformed_values_are_refused(self):
        cas = {
            'nom': ('<script>', 'Diallo1', 'a' * 101, 'Diallo\nBarry', "'; DROP TABLE owners;--"),
            'plaque': ('RC_1234', 'RC<1234>', 'A' * 21),
            'telephone': ('+224', '12345', '+33612345678', '+224 622\n123456'),
            'matricule': ('A' * 51, 'UK@G'),
            'couleur': ('Violette',),
            'statut': ('Admin',),
            'code_barre': ('', 'abc', '0000'),
        }
        for champ, saisies in cas.items():
            for saisie in saisies:
                with self.subTest(champ=champ, saisie=saisie):
                    _, erreurs = valider_usager(usager(**{champ: saisie}))
                    self.assertIn(champ, erreurs)

    def test_optional_fields_may_stay_empty(self):
        propres, erreurs = valider_usager(usager(matricule='', marque=''))
        self.assertEqual(erreurs, {})
        self.assertEqual((propres['matricule'], propres['marque']), ('', ''))

    def test_prefilled_country_code_alone_counts_as_empty(self):
        _, erreurs = valider_usager(usager(telephone='+224 '))
        self.assertEqual(erreurs['telephone'], 'Ce champ est obligatoire.')


def compte(**changes):
    values = dict(username='a.diallo', nom='Diallo', prenom='Alpha', telephone='622123456',
                  email='A.Diallo@UKAG.edu.gn', password='motdepasse')
    values.update(changes)
    return values


class CompteValidationTests(unittest.TestCase):
    def test_valid_account_is_cleaned(self):
        propres, erreurs = valider_compte(compte(), nouveau=True)
        self.assertEqual(erreurs, {})
        self.assertEqual(propres['email'], 'a.diallo@ukag.edu.gn')
        self.assertEqual(propres['telephone'], '+224622123456')

    def test_password_rules_apply_only_on_creation(self):
        for mot_de_passe in ('', 'court', 'é' * 40, 'abc\x00defgh'):
            with self.subTest(mot_de_passe=mot_de_passe):
                self.assertIn('password', valider_compte(compte(password=mot_de_passe), nouveau=True)[1])
        self.assertNotIn('password', valider_compte(compte(password=''), nouveau=False)[1])

    def test_password_spaces_are_kept(self):
        self.assertEqual(valider_compte(compte(password='  avec espaces  '), nouveau=True)[0]['password'],
                         '  avec espaces  ')

    def test_bad_usernames_and_emails_are_refused(self):
        for champ, saisie in (('username', 'ab'), ('username', 'a diallo'), ('username', 'x' * 51),
                              ('username', '<admin>'), ('email', 'diallo@'), ('email', 'a@b'),
                              ('email', 'a b@ukag.gn')):
            with self.subTest(champ=champ, saisie=saisie):
                self.assertIn(champ, valider_compte(compte(**{champ: saisie}), nouveau=False)[1])


class RoleRulesTests(unittest.TestCase):
    admin = SimpleNamespace(id=1, role=1)
    super_admin = SimpleNamespace(id=9, role=2)

    def test_admin_cannot_touch_super_admin_or_grant_higher_role(self):
        self.assertIn('supérieur', refus_modification(self.admin, {'id': 9, 'role': 2}, 2, 3))
        self.assertIn('supérieur', refus_modification(self.admin, {'id': 5, 'role': 0}, 2, 3))
        self.assertIn('supérieur', refus_suppression(self.admin, {'id': 9, 'role': 2}, 3))

    def test_nobody_changes_own_role_or_deletes_own_account(self):
        self.assertIn('propre rôle', refus_modification(self.admin, {'id': 1, 'role': 1}, 0, 3))
        self.assertIn('propre compte', refus_suppression(self.admin, {'id': 1, 'role': 1}, 3))
        self.assertEqual(refus_modification(self.admin, {'id': 1, 'role': 1}, 1, 3), '')

    def test_last_administrator_is_protected(self):
        self.assertIn('dernier', refus_modification(self.super_admin, {'id': 2, 'role': 1}, 0, 1))
        self.assertIn('dernier', refus_suppression(self.super_admin, {'id': 2, 'role': 1}, 1))
        self.assertEqual(refus_suppression(self.admin, {'id': 5, 'role': 0}, 1), '')

    def test_role_list_never_exceeds_own_role(self):
        self.assertEqual(roles_attribuables(self.admin), ['Agent de parking', 'Administrateur'])
        self.assertIn('Super Admin', roles_attribuables(self.super_admin))


class SaveAccountTests(unittest.TestCase):
    def save(self, values, user_data=None, username_taken=False):
        view = SimpleNamespace(load_users=MagicMock(), main_window=MagicMock(),
                               _report_user_error=UserManagementView._report_user_error)
        dialog = MagicMock()
        with patch('app.config.permissions.has_permission', return_value=True), \
                patch('app.views.user_management_view.settings.current_user', SimpleNamespace(id=1, role=1)), \
                patch('app.views.user_management_view.report_form_error') as report, \
                patch('app.views.user_management_view.Bdonnee') as factory:
            database = factory.return_value
            database.nom_utilisateur_pris.return_value = username_taken
            database.compter_administrateurs.return_value = 2
            database.ajouter.return_value = database.modifier.return_value = True
            UserManagementView._save_user(view, values, user_data, dialog)
        return database, report

    def test_new_account_is_saved_with_clean_values(self):
        database, report = self.save(compte(role='Agent de parking'))
        report.assert_not_called()
        saved = database.ajouter.call_args.args[1]
        self.assertEqual(saved[3], '+224622123456')
        self.assertEqual(saved[-1], 0)

    def test_taken_username_is_reported_on_field(self):
        database, report = self.save(compte(role='Agent de parking'), username_taken=True)
        database.ajouter.assert_not_called()
        self.assertIn('username', report.call_args.args[2])

    def test_admin_cannot_create_super_admin(self):
        database, report = self.save(compte(role='Super Admin'))
        database.ajouter.assert_not_called()
        self.assertIn('supérieur', report.call_args.args[1])

    def test_invalid_phone_never_reaches_database(self):
        database, report = self.save(compte(role='Agent de parking', telephone='+224 12'))
        factory_used = database.nom_utilisateur_pris.called
        self.assertFalse(factory_used)
        self.assertIn('telephone', report.call_args.args[2])


if __name__ == '__main__':
    unittest.main()
