"""Codes-barres de toute longueur : une seule forme, sans zéro en tête."""
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pymysql

from app.database.mysql import Bdonnee
from app.utils.codes import normaliser_code_barre
from app.utils.photos import photo_path
from app.views.accueil_view import AccueilView
from app.views.owners_view import OwnersView
from scripts import normaliser_codes_barres as migration


class NormalisationTests(unittest.TestCase):
    def test_numeric_codes_of_any_length(self):
        for brut, attendu in (('12345', '12345'), ('012345', '12345'), ('123456', '123456'),
                              ('1234567', '1234567'), ('12345678', '12345678'), ('0001', '1'),
                              (' 12345\r\n', '12345'), (12345, '12345')):
            with self.subTest(brut=brut):
                self.assertEqual(normaliser_code_barre(brut), attendu)

    def test_qwerty_reader_on_azerty_keyboard(self):
        # Une douchette QWERTY tape la rangée AZERTY sans Maj.
        for brut, attendu in (('&é"\'(', '12345'), ('à&é"\'(', '12345'),
                              ('&é"\'(-è', '1234567'), ('&é"\'(-è_', '12345678'), ('ç_è-(\'"é', '98765432')):
            with self.subTest(brut=brut):
                self.assertEqual(normaliser_code_barre(brut), attendu)

    def test_invalid_values_are_refused(self):
        for brut in (None, '', '   ', '0', '00000', 'abc', '12a45', '12 345', '١٢٣', '²', '1' * 101, True):
            with self.subTest(brut=brut):
                self.assertIsNone(normaliser_code_barre(brut))

    def test_photo_name_follows_canonical_code(self):
        with patch('app.config.paths.IMAGES_DIR', Path(tempfile.gettempdir())):
            self.assertEqual(photo_path('owners', '012345').name, '12345.png')
            self.assertEqual(photo_path('owners', '12345678').name, '12345678.png')
            # Le téléphone d'un compte n'est jamais modifié.
            self.assertEqual(photo_path('users', '0628123456').name, '0628123456.png')


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.view = SimpleNamespace(_processing_scan=False, scanning=True, scan_mode=True,
                                    _display_owner=MagicMock(), set_photo=MagicMock(),
                                    _show_feedback=MagicMock(), hidden_entry=MagicMock(), hidden_entry1=MagicMock())
        self.factory = patch('app.views.accueil_view.Bdonnee').start()
        self.addCleanup(patch.stopall)
        patch('app.views.accueil_view.has_permission', return_value=True).start()
        self.db = self.factory.return_value
        self.db.last_error = ''
        self.db.rechercher_par_code_barre.return_value = dict(id=1, nom='Diallo', prenom='Alpha')
        self.db.ajouter_historique.return_value = True

    def test_every_length_and_keyboard_reaches_database_in_canonical_form(self):
        for brut, attendu in (('12345', '12345'), ('&é"\'(', '12345'), ('012345', '12345'),
                              ('1234567', '1234567'), ('&é"\'(-è_', '12345678')):
            with self.subTest(brut=brut):
                self.db.reset_mock()
                AccueilView.scan_display(self.view, brut, True)
                self.db.rechercher_par_code_barre.assert_called_once_with(attendu, notify=False)
                self.view.set_photo.assert_called_with(f'{attendu}.png')
                self.db.ajouter_historique.assert_called_once()

    def test_zero_only_code_is_refused_without_database(self):
        AccueilView.scan_display(self.view, '00000', True)
        self.factory.assert_not_called()
        self.assertIn('invalide', self.view._show_feedback.call_args.args[0])


class DatabaseWriteTests(unittest.TestCase):
    def setUp(self):
        self.db = Bdonnee.__new__(Bdonnee)
        self.db.tables = ['historique', 'users', 'owners']
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.db._connecter = MagicMock()
        self.db._connecter.return_value.__enter__.return_value = self.connection

    def row(self, code):
        return ['Diallo', 'Alpha', '', '------', 'RG 1', '628123456', code, 'Bleue', 'Personnel']

    def test_insert_stores_code_without_leading_zero(self):
        self.assertTrue(self.db.ajouter(2, self.row('&é"\'('), notify=False))
        self.assertEqual(self.cursor.execute.call_args.args[1][6], '12345')

    def test_insert_refuses_invalid_code_before_sql(self):
        self.assertFalse(self.db.ajouter(2, self.row('abc'), notify=False))
        self.cursor.execute.assert_not_called()
        self.assertIn('Code-barres invalide', self.db.last_error)

    def test_update_refuses_invalid_code_before_sql(self):
        with patch('app.database.mysql.messagebox'):
            self.assertFalse(self.db.modifier(2, 1, {'code_barre': '000'}, notify=False))
        self.cursor.execute.assert_not_called()

    def test_lookup_uses_canonical_code(self):
        self.cursor.fetchone.return_value = {'id': 1}
        self.db.rechercher_par_code_barre('0012345', notify=False)
        self.assertEqual(self.cursor.execute.call_args.args[1], ('12345',))

    def test_search_with_zeros_finds_canonical_code(self):
        self.cursor.fetchall.return_value = []
        self.db.rechercher_owner('012345', notify=False)
        params = self.cursor.execute.call_args.args[1]
        self.assertIn('%12345%', params)   # code_barre
        self.assertIn('%012345%', params)  # autres colonnes, saisie inchangée


class FormTests(unittest.TestCase):
    def test_invalid_code_is_reported_on_field(self):
        view = SimpleNamespace(afficher_owners=MagicMock(), _report_owner_conflict=MagicMock())
        values = dict(nom='Diallo', prenom='Alpha', telephone='628123456', plaque='RG 1',
                      code_barre='12A45', couleur='Bleue', statut='Personnel')
        with patch('app.config.permissions.has_permission', return_value=True), \
                patch('app.views.owners_view.Bdonnee') as factory, \
                patch('app.views.owners_view.report_form_error') as report:
            OwnersView._save_owner(view, values, None, MagicMock())
        factory.return_value.ajouter.assert_not_called()
        self.assertIn('code_barre', report.call_args.args[2])

    def test_new_owner_is_saved_without_leading_zero(self):
        view = SimpleNamespace(afficher_owners=MagicMock(), _report_owner_conflict=MagicMock())
        values = dict(nom='Diallo', prenom='Alpha', telephone='628123456', plaque='RG 1',
                      code_barre='0012345', couleur='Bleue', statut='Personnel')
        with patch('app.config.permissions.has_permission', return_value=True), \
                patch('app.views.owners_view.Bdonnee') as factory, patch('app.views.owners_view.messagebox'):
            database = factory.return_value
            database.verifier_existence.return_value = (False, '')
            database.ajouter.return_value = True
            OwnersView._save_owner(view, values, None, MagicMock())
        database.verifier_existence.assert_called_once_with('12345', 'RG 1')
        self.assertEqual(database.ajouter.call_args.args[1][6], '12345')


class MigrationScriptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.images = Path(temporary.name)

    def owner(self, owner_id, code):
        return {'id': owner_id, 'nom': 'Nom', 'prenom': f'P{owner_id}', 'code_barre': code}

    def test_plan_fixes_codes_and_old_six_digit_photos(self):
        (self.images / '012345.png').write_bytes(b'a')   # code stocké avec zéro
        (self.images / '054321.png').write_bytes(b'b')   # code stocké sans zéro, photo complétée
        (self.images / '123456.png').write_bytes(b'c')   # 6 chiffres : rien à faire
        owners = [self.owner(1, '012345'), self.owner(2, '54321'), self.owner(3, '123456'), self.owner(4, '1234567')]
        plan, blocages = migration.analyser(owners, self.images)
        self.assertEqual(blocages, [])
        self.assertEqual(plan['changements'], [(1, '012345', '12345')])
        self.assertEqual(sorted((s.name, c.name) for s, c in plan['photos']),
                         [('012345.png', '12345.png'), ('054321.png', '54321.png')])

    def test_duplicates_invalid_codes_and_photo_conflicts_block(self):
        (self.images / '012345.png').write_bytes(b'old')
        (self.images / '12345.png').write_bytes(b'new')
        owners = [self.owner(1, '012345'), self.owner(2, '12345'), self.owner(3, 'abc')]
        plan, blocages = migration.analyser(owners, self.images)
        texte = '\n'.join(blocages)
        self.assertIn('en double', texte)
        self.assertIn('invalide', texte)
        self.assertIn('conflit', texte)

    def test_database_failure_restores_photo_names(self):
        old = self.images / '012345.png'
        old.write_bytes(b'photo')
        plan, _ = migration.analyser([self.owner(1, '012345')], self.images)
        db = MagicMock()
        cursor = db._connecter.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = pymysql.OperationalError('Unavailable')
        with self.assertRaises(pymysql.OperationalError):
            migration.appliquer(db, plan)
        self.assertEqual(old.read_bytes(), b'photo')
        self.assertFalse((self.images / '12345.png').exists())

    def test_success_renames_photo_and_updates_with_old_value_guard(self):
        (self.images / '012345.png').write_bytes(b'photo')
        plan, _ = migration.analyser([self.owner(1, '012345')], self.images)
        db = MagicMock()
        conn = db._connecter.return_value.__enter__.return_value
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.rowcount = 1
        migration.appliquer(db, plan)
        cursor.execute.assert_called_once_with(
            "UPDATE owners SET code_barre = %s WHERE id = %s AND code_barre = %s", ('12345', 1, '012345'))
        conn.commit.assert_called_once()
        self.assertEqual((self.images / '12345.png').read_bytes(), b'photo')

    def test_second_run_finds_nothing(self):
        (self.images / '12345.png').write_bytes(b'photo')
        plan, blocages = migration.analyser([self.owner(1, '12345')], self.images)
        self.assertEqual((plan, blocages), ({'changements': [], 'photos': []}, []))


if __name__ == '__main__':
    unittest.main()
