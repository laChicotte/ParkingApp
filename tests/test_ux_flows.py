"""Notifications, photo du formulaire, filtres d'historique et motos présentes."""
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.components.feedback import notifier
from app.components.shortcuts import bind_view_shortcuts
from app.database.mysql import Bdonnee
from app.utils.dates import bornes_periode, format_duree, format_heure, moment
from app.views.owners_view import OwnersView, enregistrer_photo_en_attente


class NotificationTests(unittest.TestCase):
    def test_kind_and_duration_reach_main_window(self):
        view = SimpleNamespace(main_window=MagicMock())
        notifier(view, "Photo non enregistrée", "error")
        view.main_window.show_notification.assert_called_once_with("Photo non enregistrée", duration=7000, kind="error")

    def test_view_without_main_window_does_not_fail(self):
        notifier(SimpleNamespace(), "ok")


class DateTests(unittest.TestCase):
    def test_periods_are_inclusive(self):
        jour = date(2026, 11, 28)
        self.assertEqual(bornes_periode("Aujourd'hui", jour), (jour, jour))
        self.assertEqual(bornes_periode("Hier", jour), (date(2026, 11, 27),) * 2)
        self.assertEqual(bornes_periode("7 derniers jours", jour), (date(2026, 11, 22), jour))
        self.assertEqual(bornes_periode("Tout l'historique", jour), (None, None))

    def test_mysql_time_and_duration_are_readable(self):
        self.assertEqual(format_heure(timedelta(hours=8, minutes=5)), "08:05")
        depuis = moment(date(2026, 11, 28), timedelta(hours=8))
        self.assertEqual(format_duree(depuis, datetime(2026, 11, 28, 8, 45)), "45 min")
        self.assertEqual(format_duree(depuis, datetime(2026, 11, 28, 10, 5)), "2 h 05")
        self.assertEqual(format_duree(depuis, datetime(2026, 12, 1, 12, 0)), "3 j 4 h")
        self.assertEqual(format_duree(None), "—")


class FormPhotoTests(unittest.TestCase):
    """La photo du formulaire n'atteint le disque qu'après l'enregistrement en base."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.images = Path(temporary.name)
        patch('app.config.paths.IMAGES_DIR', self.images).start()
        patch('app.config.permissions.has_permission', return_value=True).start()
        self.addCleanup(patch.stopall)
        self.values = dict(nom='Diallo', prenom='Alpha', telephone='628123456', plaque='RG 1',
                           code_barre='012345', couleur='Bleue', statut='Personnel')

    def save(self, accepted, owner_id=None):
        view = SimpleNamespace(afficher_owners=MagicMock(), _report_owner_conflict=MagicMock(),
                               main_window=MagicMock())
        dialog = SimpleNamespace(pending_photo=b'png', destroy=MagicMock(), form=MagicMock())
        with patch('app.views.owners_view.Bdonnee') as factory:
            database = factory.return_value
            database.verifier_existence.return_value = (False, '')
            database.ajouter.return_value = accepted
            database.modifier.return_value = accepted
            database.last_error = 'refus'
            database.last_warning = ''
            OwnersView._save_owner(view, self.values, owner_id, dialog)
        return view, dialog

    def test_photo_written_with_canonical_name_after_insert(self):
        view, dialog = self.save(True)
        self.assertEqual((self.images / '12345.png').read_bytes(), b'png')
        self.assertIsNone(dialog.pending_photo)
        self.assertEqual(view.main_window.show_notification.call_args.kwargs['kind'], 'success')

    def test_refused_insert_leaves_no_file(self):
        _, dialog = self.save(False)
        self.assertEqual(list(self.images.iterdir()), [])
        dialog.destroy.assert_not_called()

    def test_refused_update_leaves_no_file(self):
        self.save(False, owner_id=1)
        self.assertEqual(list(self.images.iterdir()), [])

    def test_cancelled_form_writes_nothing(self):
        # Abandon : la photo n'existait qu'en mémoire dans le dialogue détruit.
        self.assertEqual(enregistrer_photo_en_attente(SimpleNamespace(), '12345'), '')
        self.assertEqual(list(self.images.iterdir()), [])

    def test_write_failure_is_reported_without_losing_the_owner(self):
        with patch('app.views.owners_view.save_photo_atomic', side_effect=PermissionError('verrouillé')):
            view, dialog = self.save(True)
        notification = view.main_window.show_notification.call_args
        self.assertEqual(notification.kwargs['kind'], 'warning')
        self.assertIn('Changer la photo', notification.args[0])
        dialog.destroy.assert_called_once()


class HistoryQueryTests(unittest.TestCase):
    def setUp(self):
        self.db = Bdonnee.__new__(Bdonnee)
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.db._connecter = MagicMock()
        self.db._connecter.return_value.__enter__.return_value = self.connection

    def test_filters_and_limit_are_sent_as_parameters(self):
        self.cursor.fetchall.return_value = [{'id': i} for i in range(4)]
        rows, truncated = self.db.rechercher_historique(date(2026, 11, 1), date(2026, 11, 28), 'Entrée', '012345', 3)
        query, params = self.cursor.execute.call_args.args
        self.assertIn('h.date >= %s', query)
        self.assertIn('h.etat = %s', query)
        self.assertIn('%12345%', params)        # code sans zéro
        self.assertEqual(params[-1], 4)          # limite + 1
        self.assertEqual((len(rows), truncated), (3, True))

    def test_database_error_is_returned_not_raised(self):
        import pymysql
        self.db._connecter.side_effect = pymysql.OperationalError('Unavailable')
        self.assertEqual(self.db.rechercher_historique(), ([], False))
        self.assertIn('Unavailable', self.db.last_error)


class PresentQueryTests(unittest.TestCase):
    """La requête réelle, exécutée par SQLite : seul le dernier passage compte."""

    def setUp(self):
        self.storage = sqlite3.connect(':memory:')
        self.addCleanup(self.storage.close)
        self.storage.row_factory = sqlite3.Row
        self.storage.executescript("""
            CREATE TABLE owners (id INTEGER PRIMARY KEY, nom TEXT, prenom TEXT, matricule TEXT, marque TEXT,
                                 immatriculation TEXT, telephone TEXT, code_barre TEXT, couleur TEXT, statut TEXT);
            CREATE TABLE historique (id INTEGER PRIMARY KEY, date TEXT, owner_id INTEGER, etat TEXT, heure TEXT);
            INSERT INTO owners VALUES (1,'Diallo','Alpha','','','RG 1','620','12345','Bleue','Etudiant'),
                                      (2,'Barry','Awa','','','RG 2','621','23456','Noire','Personnel'),
                                      (3,'Camara','Sekou','','','RG 3','622','34567','Rouge','Etudiant');
            INSERT INTO historique VALUES (1,'2026-11-28',1,'Entrée','08:00:00'),
                                          (2,'2026-11-28',2,'Entrée','08:10:00'),
                                          (3,'2026-11-28',2,'Sortie','12:00:00'),
                                          (4,'2026-11-28',3,'Entrée','07:00:00');
        """)
        self.db = Bdonnee.__new__(Bdonnee)
        cursor = MagicMock()
        sql_cursor = self.storage.cursor()
        cursor.execute.side_effect = lambda query, params: sql_cursor.execute(query.replace('%s', '?'), params)
        cursor.fetchall.side_effect = lambda: [dict(row) for row in sql_cursor.fetchall()]
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        self.db._connecter = MagicMock()
        self.db._connecter.return_value.__enter__.return_value = connection

    def test_only_owners_whose_last_move_is_an_entry(self):
        rows = self.db.motos_presentes()
        self.assertEqual([r['nom'] for r in rows], ['Camara', 'Diallo'])  # entré le plus tôt d'abord

    def test_search_filters_present_list(self):
        self.assertEqual([r['nom'] for r in self.db.motos_presentes('012345')], ['Diallo'])


class RegularisedExitTests(unittest.TestCase):
    """Sortie d'une moto partie sans scan : tracée, et soumise à l'alternance."""

    def database(self, previous):
        database = Bdonnee.__new__(Bdonnee)
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [(42,), (previous,)]
        database._connecter = MagicMock()
        database._connecter.return_value.__enter__.return_value = connection
        return database, connection, cursor

    def test_exit_records_who_regularised_it(self):
        database, connection, cursor = self.database('Entrée')
        self.assertTrue(database.ajouter_historique(date(2026, 11, 28), 42, 'Sortie', '08:00:00', regularise_par='admin'))
        query, params = cursor.execute.call_args.args
        self.assertIn('regularise_par', query)
        self.assertEqual(params[-1], 'admin')
        connection.commit.assert_called_once()

    def test_moto_already_outside_is_refused(self):
        database, connection, _ = self.database('Sortie')
        self.assertFalse(database.ajouter_historique(date(2026, 11, 28), 42, 'Sortie', '08:00:00', regularise_par='admin'))
        self.assertIn('déjà à l’extérieur', database.last_error)
        connection.commit.assert_not_called()

    def test_only_an_exit_by_a_named_account_can_be_regularised(self):
        database, connection, _ = self.database('Sortie')
        for etat, compte in (('Entrée', 'admin'), ('Sortie', '  ')):
            with self.subTest(etat=etat):
                self.assertFalse(database.ajouter_historique(date(2026, 11, 28), 42, etat, '08:00:00', regularise_par=compte))
        database._connecter.assert_not_called()

    def view(self):
        from app.views.presents_view import PresentsView
        row = dict(owner_id=7, prenom='Jean', nom='Godi', immatriculation='HL 444 A',
                   date=date(2026, 9, 21), heure=timedelta(0))
        view = SimpleNamespace(tree=MagicMock(), _rows={'7': row}, actualiser=MagicMock(), main_window=MagicMock())
        view.tree.selection.return_value = ('7',)
        return PresentsView, view

    def test_button_asks_confirmation_and_saves_account_name(self):
        PresentsView, view = self.view()
        with patch('app.config.permissions.has_permission', return_value=True), \
                patch('app.views.presents_view.messagebox.askyesno', return_value=True), \
                patch('app.views.presents_view.settings.current_user', SimpleNamespace(username='admin')), \
                patch('app.views.presents_view.Bdonnee') as factory:
            factory.return_value.ajouter_historique.return_value = True
            PresentsView.regulariser_sortie(view)
        args, kwargs = factory.return_value.ajouter_historique.call_args
        self.assertEqual((args[1], args[2], kwargs['regularise_par']), (7, 'Sortie', 'admin'))
        view.actualiser.assert_called_once()
        self.assertEqual(view.main_window.show_notification.call_args.kwargs['kind'], 'success')

    def test_cancelled_confirmation_records_nothing(self):
        PresentsView, view = self.view()
        with patch('app.config.permissions.has_permission', return_value=True), \
                patch('app.views.presents_view.messagebox.askyesno', return_value=False), \
                patch('app.views.presents_view.Bdonnee') as factory:
            PresentsView.regulariser_sortie(view)
        factory.assert_not_called()

    def test_agent_cannot_regularise(self):
        PresentsView, view = self.view()
        with patch('app.config.permissions.has_permission', return_value=False), \
                patch('app.views.presents_view.Bdonnee') as factory:
            PresentsView.regulariser_sortie(view)
        factory.assert_not_called()

    def test_history_label(self):
        from app.views.historique_view import libelle_sens
        self.assertEqual(libelle_sens({'etat': 'Sortie', 'regularise_par': 'admin'}), 'Sortie régularisée')
        self.assertEqual(libelle_sens({'etat': 'Sortie', 'regularise_par': None}), 'Sortie')


class ShortcutTests(unittest.TestCase):
    def test_view_shortcuts_are_removed_without_touching_other_bindings(self):
        try:
            root = tkinter.Tk()
        except tkinter.TclError:
            self.skipTest('Affichage indisponible')
        self.addCleanup(root.destroy)
        root.withdraw()
        other_id = root.bind('<F5>', lambda event: None, add='+')
        before = set(root.bind('<F5>').split('\n'))
        view = tkinter.Frame(root)
        bind_view_shortcuts(view, {'<F5>': MagicMock()})
        during = set(root.bind('<F5>').split('\n'))
        self.assertEqual(len(during - before), 1)      # liaison de la vue ajoutée
        view.destroy()
        script = root.bind('<F5>')
        self.assertIn(other_id, script)                # l'autre liaison est conservée
        self.assertEqual(set(script.split('\n')) - before, set())  # celle de la vue est retirée


if __name__ == '__main__':
    unittest.main()
