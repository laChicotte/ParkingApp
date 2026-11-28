"""
Vue Gestion des Motos modernisée
"""
from tkinter import Frame, Label, Text, Toplevel, messagebox, StringVar
from tkinter import ttk
from app.database import Bdonnee
from app.components.feedback import notifier
from app.components.icon_button import IconButton
from app.components.modern_form import configure_dialog, report_form_error
from app.components.photo import afficher_photo
from app.components.shortcuts import bind_view_shortcuts
from app.config import theme, paths, branding
from app.config.permissions import has_permission, requires_permission
from html import escape
from app.utils.fonctions import capture_with_preview, capturer_photo
from app.utils.codes import normaliser_code_barre
from app.utils.photos import photo_path, save_photo_atomic
from app.utils.telephone import VALEUR_PAR_DEFAUT, format_telephone
from app.utils.validation import COULEURS, STATUTS, valider_usager
import webbrowser
import os
from concurrent.futures import ThreadPoolExecutor


def enregistrer_photo_en_attente(dialog, code_barre):
    """Écrire la photo du formulaire une fois l'usager enregistré. Retourne un avertissement."""
    content = getattr(dialog, "pending_photo", None)
    if not isinstance(content, (bytes, bytearray)):
        return ""
    try:
        save_photo_atomic(photo_path("owners", code_barre), bytes(content))
        return ""
    except (OSError, ValueError) as error:
        return f"La photo n'a pas pu être enregistrée ({error}). Reprenez-la avec « Changer la photo »."
    finally:
        dialog.pending_photo = None


def notifier_enregistrement(view, message, *warnings):
    details = " ".join(w for w in warnings if isinstance(w, str) and w)
    notifier(view, f"{message} {details}".strip(), "warning" if details else "success")


class OwnersView(Frame):
    """Vue de gestion des motos avec tableau et formulaires modernisés"""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=theme.Colors.BG_SECONDARY)
        self.main_window = main_window
        self._search_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="owner-search")
        self._search_job = None
        self._search_poll = None
        self._search_future = None
        self._search_generation = 0
        if not has_permission("view_owners"):
            return
        self.setup_ui()
        self.afficher_owners()
        self.search_var.trace_add("write", self._schedule_search)

    def setup_ui(self):
        """Configure l'interface"""
        # Frame principal
        main_content = Frame(self, bg=theme.Colors.BG_SECONDARY)
        main_content.pack(fill="both", expand=True, padx=20, pady=10)
        main_content.columnconfigure(0, weight=1)
        main_content.columnconfigure(1, minsize=260)
        main_content.rowconfigure(0, weight=1)

        # Colonne gauche - Tableau et recherche
        left_frame = Frame(main_content, bg=theme.Colors.BG_SECONDARY)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 20))

        # Recherche
        search_frame = Frame(left_frame, bg=theme.Colors.BG_SECONDARY)
        search_frame.pack(fill="x", pady=(0, 10))
        Label(search_frame, text="Rechercher un usager ou une moto", bg=theme.Colors.BG_SECONDARY,
              fg=theme.Colors.TEXT_SECONDARY,
              font=(theme.FONT_FAMILY, 10, "bold")).pack(anchor="w", pady=(0, 6))
        search_help = Label(search_frame,
                            text="Recherche automatique : nom, prénom, matricule, téléphone, plaque ou code-barres",
                            font=(theme.FONT_FAMILY, 9), justify="left", anchor="w",
                            bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY)
        search_help.pack(fill="x", pady=(0, 6))
        search_frame.bind("<Configure>", lambda event: search_help.config(wraplength=max(100, event.width)))

        self.search_var = StringVar()
        self.search_entry = search_entry = ttk.Entry(
            search_frame,
            textvariable=self.search_var,
            font=(theme.FONT_FAMILY, 11),
            width=1,
            style="Modern.TEntry"
        )
        search_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        search_entry.bind("<Return>", lambda event: self.rechercher())
        search_entry.bind("<Escape>", lambda event: self.effacer_recherche())

        self.action_buttons = []
        for icon, label, command, color in (
            ("search", "Rechercher", self.rechercher, theme.Colors.PRIMARY),
            ("add", "Ajouter une moto", self.add_owner, theme.Colors.SUCCESS),
            ("edit", "Modifier", self.update_owner, theme.Colors.PRIMARY),
            ("delete", "Supprimer", self.supprimer, theme.Colors.ERROR),
            ("export", "Exporter", self.exporter, theme.Colors.PRIMARY),
        ):
            button = IconButton(search_frame, icon=icon, label=label, command=command, color=color)
            button.pack(side="left", padx=(4, 0))
            self.action_buttons.append(button)
        results_bar = Frame(left_frame, bg=theme.Colors.BG_SECONDARY)
        results_bar.pack(side="bottom", fill="x", pady=(8, 0))
        self.results_var = StringVar(self, value="")
        Label(results_bar, textvariable=self.results_var, font=(theme.FONT_FAMILY, 9),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).pack(side="left")
        ttk.Button(results_bar, text="Tout afficher", command=self.effacer_recherche,
                   style="Secondary.TButton", cursor="hand2").pack(side="right")
        Label(results_bar, text="Double-clic : modifier · Suppr : supprimer · Ctrl+N : ajouter · Ctrl+F : rechercher",
              font=(theme.FONT_FAMILY, 9), bg=theme.Colors.BG_SECONDARY,
              fg=theme.Colors.TEXT_SECONDARY).pack(side="right", padx=12)

        # Tableau
        tree_frame = Frame(left_frame, bg=theme.Colors.BG_SECONDARY)
        tree_frame.pack(fill="both", expand=True)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        scrollbar = ttk.Scrollbar(tree_frame)
        scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal")
        horizontal_scrollbar.grid(row=1, column=0, sticky="ew")

        self.tree = ttk.Treeview(
            tree_frame,
            columns=("nom", "prenom", "telephone", "code", "marque", "plaque", "couleur", "statut"),
            show="headings",
            height=15,
            yscrollcommand=scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set
        )
        scrollbar.config(command=self.tree.yview)
        horizontal_scrollbar.config(command=self.tree.xview)

        # Configuration des colonnes
        columns_config = [
            ("nom", "Nom", 100),
            ("prenom", "Prénom", 120),
            ("telephone", "Téléphone", 100),
            ("code", "Code Barre", 100),
            ("marque", "Marque", 100),
            ("plaque", "Plaque", 100),
            ("couleur", "Couleur", 80),
            ("statut", "Statut", 100)
        ]

        for col, heading, width in columns_config:
            self.tree.heading(col, text=heading, anchor="w")
            self.tree.column(col, width=width, minwidth=width, anchor="w")

        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", lambda event: self._modifier_si_autorise())
        self.tree.bind("<Delete>", lambda event: self._supprimer_si_autorise())
        bind_view_shortcuts(self, {
            "<Control-f>": self._focus_recherche, "<Control-F>": self._focus_recherche,
            "<Control-n>": self.add_owner, "<Control-N>": self.add_owner,
        })

        # Colonne droite - Détails et image
        right_frame = Frame(main_content, bg=theme.Colors.BG_SECONDARY, width=260)
        right_frame.grid(row=0, column=1, sticky="ns")
        right_frame.pack_propagate(False)

        # Image
        Label(right_frame, text="Fiche de la moto", font=(theme.FONT_FAMILY, 13, "bold"),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_PRIMARY).pack(anchor="w", pady=(0, 8))
        img_frame = Frame(right_frame, bg=theme.Colors.BG_SECONDARY,
                          highlightbackground=theme.Colors.BORDER, highlightthickness=1)
        img_frame.pack(pady=(0, 10))

        self.lb_img = Label(img_frame, bg=theme.Colors.BG_SECONDARY)
        self.lb_img.pack(padx=10, pady=10)
        afficher_photo(self.lb_img)

        # Bouton changer photo
        self.change_photo_btn = ttk.Button(
            right_frame,
            text="Changer la photo",
            command=self.change_photo,
            style="Secondary.TButton"
        )
        self.change_photo_btn.pack(pady=5)

        # Zone de texte pour les détails
        self.zone_text = Text(
            right_frame,
            font=(theme.FONT_FAMILY, 11),
            bg=theme.Colors.BG_PRIMARY,
            fg=theme.Colors.TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=14,
            pady=14,
            wrap="word",
            height=12,
            width=30
        )
        self.zone_text.pack(fill="both", expand=True, pady=10)
        self.zone_text.insert("end", "Sélectionnez une moto dans le tableau pour consulter sa fiche.")
        self.zone_text.config(state="disabled")
        self.update_permissions()

    def update_permissions(self):
        controls = zip(self.action_buttons[1:] + [self.change_photo_btn],
                       ("edit_owners", "edit_owners", "manage_owners", "manage_owners", "edit_owners"))
        for button, permission in controls:
            allowed = has_permission(permission)
            button.state(["!disabled"] if allowed else ["disabled"])
            button.config(cursor="hand2" if allowed else "arrow", takefocus=allowed)

    @requires_permission("view_owners")
    def afficher_owners(self):
        """Affiche les usagers dans le tableau"""
        db = Bdonnee()
        owners = db.recuperer(2)
        self.results_var.set(f"{len(owners)} usager(s)")

        for item in self.tree.get_children():
            self.tree.delete(item)

        for i, owner in enumerate(owners, 1):
            self.tree.insert("", "end", iid=owner['id'], values=(
                owner['nom'],
                owner['prenom'],
                format_telephone(owner['telephone']),
                owner['code_barre'],
                owner['marque'],
                owner['immatriculation'],
                owner['couleur'],
                owner['statut']
            ))

    @requires_permission("view_owners")
    def on_select(self, event):
        """Gère la sélection d'une ligne"""
        selected = self.tree.selection()
        if not selected:
            self._clear_owner_details()
            return

        item_id = selected[0]
        values = self.tree.item(item_id)["values"]

        # Mettre à jour les détails
        self.zone_text.config(state="normal")
        self.zone_text.delete("1.0", "end")
        self.zone_text.insert("end", f"Nom: {values[0]}\n")
        self.zone_text.insert("end", f"Prénom: {values[1]}\n")
        self.zone_text.insert("end", f"Téléphone: {values[2]}\n")
        self.zone_text.insert("end", f"Code Barre: {values[3]}\n")
        self.zone_text.insert("end", f"Marque: {values[4]}\n")
        self.zone_text.insert("end", f"Plaque: {values[5]}\n")
        self.zone_text.insert("end", f"Couleur: {values[6]}\n")
        self.zone_text.insert("end", f"Statut: {values[7]}\n")
        self.zone_text.config(state="disabled")

        # Le tableau Tk peut rendre le code sous forme d'entier.
        afficher_photo(self.lb_img, self._photo_usager(values[3]))

    @staticmethod
    def _photo_usager(code):
        try:
            return photo_path("owners", code)
        except ValueError:
            return None

    def _on_double_click(self, event):
        # Un double-clic sur l'en-tête ou une zone vide ne doit rien ouvrir.
        if self.tree.identify_region(event.x, event.y) == "cell":
            self._modifier_si_autorise()

    def _modifier_si_autorise(self):
        if self.tree.selection() and has_permission("edit_owners"):
            self.update_owner()

    def _supprimer_si_autorise(self):
        if self.tree.selection() and has_permission("manage_owners"):
            self.supprimer()

    def _focus_recherche(self):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    @requires_permission("edit_owners")
    def add_owner(self):
        """Affiche le formulaire d'ajout"""
        self._show_owner_form()

    @requires_permission("edit_owners")
    def update_owner(self):
        """Affiche le formulaire de modification"""
        selected = self.tree.selection()
        if not selected:
            notifier(self, "Sélectionnez d'abord un usager dans le tableau.", "warning")
            return
        item_id = int(selected[0])
        self._show_owner_form(item_id)

    @requires_permission("manage_owners")
    def supprimer(self):
        """Supprime un usager"""
        selected = self.tree.selection()
        if not selected:
            notifier(self, "Sélectionnez d'abord un usager dans le tableau.", "warning")
            return

        item_id = int(selected[0])
        values = self.tree.item(selected[0])["values"]
        nom_complet = f"{values[0]} {values[1]}"

        if messagebox.askyesno("Confirmation", f"Voulez-vous supprimer {nom_complet} ?"):
            db = Bdonnee()
            if db.supprimer(2, item_id):
                warning = getattr(db, "last_warning", "")
                if isinstance(warning, str) and warning:
                    notifier(self, f"{nom_complet} supprimé. {warning}", "warning")
                else:
                    notifier(self, f"{nom_complet} supprimé.")
                self._clear_owner_details()
                self.afficher_owners()
            else:
                notifier(self, db.last_error or "Suppression impossible. Réessayez.", "error")

    @requires_permission("view_owners")
    def rechercher(self):
        """Recherche un usager"""
        self._cancel_search()
        self._search_generation += 1
        generation = self._search_generation
        valeur = self.search_var.get().strip()
        self.results_var.set("Recherche…")
        self._search_future = self._search_executor.submit(self._load_search, valeur)
        self._search_poll = self.after(30, self._poll_search, generation)

    def _clear_owner_details(self):
        self.zone_text.config(state="normal")
        self.zone_text.delete("1.0", "end")
        self.zone_text.insert("end", "Sélectionnez une moto dans le tableau pour consulter sa fiche.")
        self.zone_text.config(state="disabled")
        afficher_photo(self.lb_img)

    @staticmethod
    def _load_search(value):
        if not has_permission("view_owners"):
            return [], "Accès refusé."
        try:
            db = Bdonnee()
            owners = db.rechercher_owner(value, notify=False)
            return owners, db.last_error
        except Exception as error:
            return [], str(error)

    def _schedule_search(self, *args):
        self._cancel_search()
        self._search_generation += 1
        self._search_job = self.after(350, self.rechercher)

    def _cancel_search(self):
        for name in ("_search_job", "_search_poll"):
            job = getattr(self, name)
            if job is not None:
                self.after_cancel(job)
                setattr(self, name, None)
        if self._search_future is not None:
            self._search_future.cancel()

    def _poll_search(self, generation):
        self._search_poll = None
        if generation != self._search_generation:
            return
        if not self._search_future.done():
            self._search_poll = self.after(30, self._poll_search, generation)
            return
        owners, error = self._search_future.result()
        self._render_search_results(owners, error)

    @requires_permission("view_owners")
    def _render_search_results(self, owners, error=""):
        self.results_var.set(f"{len(owners)} résultat(s)" if owners else "Aucun résultat")
        if error:
            self.results_var.set("Recherche indisponible. Réessayez.")

        for item in self.tree.get_children():
            self.tree.delete(item)

        for owner in owners:
            self.tree.insert("", "end", iid=owner['id'], values=(
                owner['nom'],
                owner['prenom'],
                format_telephone(owner['telephone']),
                owner['code_barre'],
                owner['marque'],
                owner['immatriculation'],
                owner['couleur'],
                owner['statut']
            ))

    def effacer_recherche(self):
        self.search_var.set("")
        self.rechercher()

    def destroy(self):
        self._cancel_search()
        self._search_executor.shutdown(wait=False, cancel_futures=True)
        super().destroy()

    @requires_permission("edit_owners")
    def change_photo(self):
        """Change la photo d'un usager"""
        selected = self.tree.selection()
        if not selected:
            notifier(self, "Sélectionnez d'abord un usager dans le tableau.", "warning")
            return

        values = self.tree.item(selected[0])["values"]
        code = normaliser_code_barre(values[3])
        if code is None:
            notifier(self, "Le code-barres de cet usager est invalide. Corrigez-le d'abord.", "warning")
            return
        try:
            if capture_with_preview(code):
                notifier(self, "Photo enregistrée.")
        except (OSError, ValueError) as error:
            notifier(self, f"Photo non enregistrée : {error}", "error")
        self.on_select(None)

    @requires_permission("manage_owners")
    def exporter(self):
        """Exporte les données en HTML"""
        db = Bdonnee()
        liste_motards = db.recuperer(2)

        html_content = self._generate_html(liste_motards)

        export_path = paths.EXPORTS_DIR / "motards.html"
        with open(export_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        webbrowser.open(export_path.resolve().as_uri())
        notifier(self, f"Liste exportée : {export_path.name}")

    def _generate_html(self, motards):
        """Génère le contenu HTML"""
        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{branding.APP_NAME} — Usagers du parking</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 32px; color: #182f3d; }}
        header {{ display: flex; align-items: center; gap: 20px; margin-bottom: 24px; }}
        header img {{ width: 90px; height: 90px; object-fit: contain; }}
        h1 {{ margin: 8px 0; color: #16566b; }}
        p {{ margin: 4px 0; }}
        table {{ border-collapse: collapse; width: 100%; }}
        th, td {{ border: 1px solid #cedbe3; padding: 8px; text-align: left; }}
        th {{ background-color: #16566b; color: white; }}
    </style>
</head>
<body>
    <header>
        <img src="{branding.logo_data_uri()}" alt="Logo de l’UKAG">
        <div>
            <p>{branding.UNIVERSITY_NAME}</p>
            <h1>Usagers du parking</h1>
            <p>{branding.APP_NAME} — Liste des motos</p>
        </div>
    </header>
    <table>
        <tr>
            <th>Nom</th><th>Prénom</th><th>Téléphone</th><th>Code Barre</th>
            <th>Marque</th><th>Plaque</th><th>Couleur</th><th>Statut</th>
        </tr>
"""
        for motard in motards:
            html += f"""
        <tr>
            <td>{escape(str(motard['nom']))}</td>
            <td>{escape(str(motard['prenom']))}</td>
            <td>{escape(str(motard['telephone']))}</td>
            <td>{escape(str(motard['code_barre']))}</td>
            <td>{escape(str(motard['marque']))}</td>
            <td>{escape(str(motard['immatriculation']))}</td>
            <td>{escape(str(motard['couleur']))}</td>
            <td>{escape(str(motard['statut']))}</td>
        </tr>
"""
        html += """
    </table>
</body>
</html>
"""
        return html

    @requires_permission("edit_owners")
    def _show_owner_form(self, owner_id=None):
        """Affiche le formulaire d'ajout/modification"""
        dialog = Toplevel(self)
        dialog.title("Ajouter un Usager" if not owner_id else "Modifier un Usager")
        configure_dialog(dialog, self)

        # Récupérer les données si modification
        owner_data = None
        if owner_id:
            db = Bdonnee()
            owners = db.recuperer(2)
            owner_data = next((o for o in owners if o['id'] == owner_id), None)

        # Configuration des champs
        fields_config = {
            "nom": {"label": "Nom *", "type": "entry"},
            "prenom": {"label": "Prénom *", "type": "entry"},
            "matricule": {"label": "Matricule", "type": "entry"},
            "telephone": {"label": "Téléphone *", "type": "entry"},
            "plaque": {"label": "Plaque *", "type": "entry"},
            "code_barre": {"label": "Code Barre *", "type": "entry"},
            "marque": {"label": "Marque", "type": "entry"},
            "couleur": {"label": "Couleur *", "type": "option", "options": list(COULEURS)},
            "statut": {"label": "Statut *", "type": "option", "options": list(STATUTS)}
        }
        # L'indicatif guinéen est déjà saisi : il reste à taper les 9 chiffres.
        fields_config["telephone"]["default"] = VALEUR_PAR_DEFAUT

        # Valeurs par défaut
        if owner_data:
            for field_name, field_config in fields_config.items():
                data_key = "immatriculation" if field_name == "plaque" else field_name
                if data_key in owner_data:
                    field_config["default"] = owner_data[data_key]
            fields_config["telephone"]["default"] = format_telephone(owner_data.get("telephone")) or VALEUR_PAR_DEFAUT
            if fields_config["marque"].get("default") == "------":
                fields_config["marque"]["default"] = ""

        # Créer le formulaire
        from app.components.modern_form import ModernForm
        form = ModernForm(
            dialog,
            "Modifier un usager" if owner_id else "Ajouter un usager",
            fields_config,
            "Enregistrer",
            lambda values: self._save_owner(values, owner_id, dialog)
        )
        self._section_photo(dialog, form, owner_data)

    def _section_photo(self, dialog, form, owner_data):
        """Photo prise dans le formulaire, gardée en mémoire jusqu'à l'enregistrement.

        Rien n'est écrit sur le disque avant que la base ait accepté l'usager :
        une annulation, une fermeture ou un refus ne laissent aucun fichier.
        """
        dialog.pending_photo = None
        existing = self._photo_usager(owner_data["code_barre"]) if owner_data else None
        section = Frame(form.form_frame, bg=theme.Colors.BG_SECONDARY)
        section.grid(row=1000, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        Label(section, text="Photo", font=(theme.FONT_FAMILY, 10, "bold"), anchor="w",
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_PRIMARY).pack(fill="x", pady=(0, 6))
        row = Frame(section, bg=theme.Colors.BG_SECONDARY)
        row.pack(fill="x")
        preview = Label(row, bg=theme.Colors.BG_PRIMARY)
        preview.pack(side="left")
        controls = Frame(row, bg=theme.Colors.BG_SECONDARY)
        controls.pack(side="left", fill="both", expand=True, padx=(16, 0))
        status = StringVar(section)
        Label(controls, textvariable=status, font=(theme.FONT_FAMILY, 10), anchor="w", justify="left",
              wraplength=360, bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).pack(fill="x")
        buttons = Frame(controls, bg=theme.Colors.BG_SECONDARY)
        buttons.pack(anchor="w", pady=(10, 0))
        take_btn = ttk.Button(buttons, style="Secondary.TButton", cursor="hand2")
        take_btn.pack(side="left")
        discard_btn = ttk.Button(buttons, text="Retirer la nouvelle photo", style="Secondary.TButton",
                                 cursor="hand2")

        def refresh():
            if dialog.pending_photo is not None:
                afficher_photo(preview, content=dialog.pending_photo, size=(120, 120))
                status.set("Nouvelle photo. Elle sera enregistrée avec l'usager, "
                           "et abandonnée si vous annulez.")
                take_btn.config(text="Reprendre la photo")
                discard_btn.pack(side="left", padx=(8, 0))
            else:
                shown = afficher_photo(preview, existing, size=(120, 120))
                status.set("Photo actuelle de l'usager." if shown else
                           "Aucune photo. Facultatif : vous pourrez l'ajouter plus tard.")
                take_btn.config(text="Remplacer la photo" if shown else "Prendre la photo")
                discard_btn.pack_forget()

        def take():
            content = capturer_photo()
            if dialog.winfo_exists():
                if content is not None:
                    dialog.pending_photo = content
                    refresh()
                dialog.lift()
                dialog.focus_force()

        def discard():
            dialog.pending_photo = None
            refresh()

        take_btn.config(command=take)
        discard_btn.config(command=discard)
        refresh()

    @requires_permission("edit_owners")
    def _save_owner(self, values, owner_id, dialog):
        """Sauvegarde un usager"""
        # Contrôle et nettoyage de chaque champ avant tout accès à la base.
        values, errors = valider_usager(values)
        if errors:
            report_form_error(dialog, "Vérifiez les champs signalés.", errors)
            return
        code_barre = values["code_barre"]
        values["marque"] = values["marque"] or "------"

        try:
            db = Bdonnee()
        except Exception as error:
            report_form_error(dialog, f"Enregistrement impossible : {error}")
            return

        if owner_id:
            # Modification
            nouvelles_valeurs = {
                "nom": values["nom"],
                "prenom": values["prenom"],
                "matricule": values.get("matricule", ""),
                "telephone": values["telephone"],
                "immatriculation": values["plaque"],
                "code_barre": code_barre,
                "marque": values.get("marque", "------"),
                "couleur": values["couleur"],
                "statut": values["statut"]
            }

            # Vérifier l'existence
            test, sms = db.verifier_existence(code_barre, values["plaque"], exclude_id=owner_id)
            if test:
                self._report_owner_conflict(dialog, sms)
                return

            if db.modifier(2, owner_id, nouvelles_valeurs, notify=False):
                photo_warning = enregistrer_photo_en_attente(dialog, code_barre)
                notifier_enregistrement(self, f"{values['prenom']} {values['nom']} modifié.",
                                              getattr(db, "last_warning", ""), photo_warning)
                dialog.destroy()
                self.afficher_owners()
            else:
                self._report_owner_conflict(dialog, db.last_error or "Modification impossible. Réessayez.")
        else:
            # Ajout
            test, sms = db.verifier_existence(code_barre, values["plaque"])
            if test:
                self._report_owner_conflict(dialog, sms)
                return

            if db.ajouter(2, [
                values["nom"],
                values["prenom"],
                values.get("matricule", ""),
                values.get("marque", "------"),
                values["plaque"],
                values["telephone"],
                code_barre,
                values["couleur"],
                values["statut"]
            ], notify=False):
                photo_warning = enregistrer_photo_en_attente(dialog, code_barre)
                notifier_enregistrement(self, f"{values['prenom']} {values['nom']} ajouté.", photo_warning)
                dialog.destroy()
                self.afficher_owners()
            else:
                self._report_owner_conflict(dialog, db.last_error or "Enregistrement impossible. Réessayez.")

    @staticmethod
    def _report_owner_conflict(dialog, message):
        lower = message.lower()
        errors = {}
        if "code-barre" in lower or "code_barre" in lower:
            errors["code_barre"] = "Ce code-barres appartient déjà à un autre usager."
        if "immatriculation" in lower:
            errors["plaque"] = "Cette plaque appartient déjà à un autre usager."
        report_form_error(dialog, "Vérifiez les champs signalés." if errors else message, errors)
