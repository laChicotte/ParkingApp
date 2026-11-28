"""
Vue Gestion des Utilisateurs modernisée
"""
from tkinter import Frame, Label, Toplevel, messagebox
from tkinter import ttk
from app.database import Bdonnee
from app.config import theme, paths, settings
from app.config.permissions import has_permission, requires_permission
from app.models.user import User
from app.components.feedback import notifier
from app.components.modern_form import ModernForm, configure_dialog, report_form_error, validate_email
from app.components.icon_button import IconButton
from app.components.photo import afficher_photo
from app.components.shortcuts import bind_view_shortcuts
from app.utils.photos import photo_path
from app.utils.telephone import VALEUR_PAR_DEFAUT, format_telephone
from app.utils.validation import valider_compte


def refus_modification(acteur, cible, nouveau_role, nb_admins):
    """Raison de refuser une modification de compte, ou "" si elle est permise."""
    if cible["role"] > acteur.role:
        return "Ce compte a un rôle supérieur au vôtre : vous ne pouvez pas le modifier."
    if nouveau_role > acteur.role:
        return "Vous ne pouvez pas attribuer un rôle supérieur au vôtre."
    if cible["id"] == acteur.id and nouveau_role != cible["role"]:
        return "Vous ne pouvez pas changer votre propre rôle."
    if cible["role"] >= 1 and nouveau_role < 1 and nb_admins <= 1:
        return "C'est le dernier administrateur : nommez-en un autre avant de changer ce rôle."
    return ""


def refus_suppression(acteur, cible, nb_admins):
    """Raison de refuser une suppression de compte, ou "" si elle est permise."""
    if cible["id"] == acteur.id:
        return "Vous ne pouvez pas supprimer votre propre compte."
    if cible["role"] > acteur.role:
        return "Ce compte a un rôle supérieur au vôtre : vous ne pouvez pas le supprimer."
    if cible["role"] >= 1 and nb_admins <= 1:
        return "C'est le dernier administrateur : il ne peut pas être supprimé."
    return ""


def roles_attribuables(acteur):
    """Libellés des rôles qu'un compte peut donner : jamais au-dessus du sien."""
    return [nom for role, nom in sorted(User.ROLES.items()) if role <= acteur.role]
import bcrypt


class UserManagementView(Frame):
    """Vue de gestion des utilisateurs avec tableau et formulaires modernisés"""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=theme.Colors.BG_SECONDARY)
        self.main_window = main_window
        if not has_permission("manage_users"):
            return
        self.setup_ui()
        self.load_users()

    def setup_ui(self):
        """Configure l'interface"""
        # Frame principal
        main_content = Frame(self, bg=theme.Colors.BG_SECONDARY)
        main_content.pack(fill="both", expand=True, padx=20, pady=10)
        main_content.columnconfigure(0, weight=1)
        main_content.columnconfigure(1, minsize=250)
        main_content.rowconfigure(0, weight=1)

        # Colonne gauche - Tableau
        left_frame = Frame(main_content, bg=theme.Colors.BG_SECONDARY)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 20))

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
            columns=("username", "nom", "prenom", "telephone", "email", "role"),
            show="headings",
            height=18,
            yscrollcommand=scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set
        )
        scrollbar.config(command=self.tree.yview)
        horizontal_scrollbar.config(command=self.tree.xview)

        # Configuration des colonnes
        columns_config = [
            ("username", "Nom d'utilisateur", 150),
            ("nom", "Nom", 120),
            ("prenom", "Prénom", 120),
            ("telephone", "Téléphone", 120),
            ("email", "Email", 200),
            ("role", "Rôle", 120)
        ]

        for col, heading, width in columns_config:
            self.tree.heading(col, text=heading, anchor="w")
            self.tree.column(col, width=width, minwidth=width, anchor="w")

        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", lambda event: self.tree.selection() and self.edit_user())
        self.tree.bind("<Delete>", lambda event: self.tree.selection() and self.delete_user())
        bind_view_shortcuts(self, {"<Control-n>": self.add_user, "<Control-N>": self.add_user})
        Label(left_frame, text="Double-clic : modifier · Suppr : supprimer · Ctrl+N : ajouter",
              font=(theme.FONT_FAMILY, 9), bg=theme.Colors.BG_SECONDARY,
              fg=theme.Colors.TEXT_SECONDARY).pack(anchor="e", pady=(8, 0))

        # Colonne droite - Image
        right_frame = Frame(main_content, bg=theme.Colors.BG_SECONDARY, width=250)
        right_frame.grid(row=0, column=1, sticky="ns")
        right_frame.pack_propagate(False)
        actions_frame = Frame(right_frame, bg=theme.Colors.BG_SECONDARY)
        actions_frame.pack(anchor="center", pady=(0, 12))
        self.action_buttons = []
        for icon, label, command, color in (
            ("add", "Ajouter un utilisateur", self.add_user, theme.Colors.SUCCESS),
            ("edit", "Modifier", self.edit_user, theme.Colors.PRIMARY),
            ("delete", "Supprimer", self.delete_user, theme.Colors.ERROR),
        ):
            button = IconButton(actions_frame, icon=icon, label=label, command=command, color=color)
            button.pack(side="left", padx=4)
            self.action_buttons.append(button)

        # Image
        img_frame = Frame(right_frame, bg=theme.Colors.BG_SECONDARY,
                          highlightbackground=theme.Colors.BORDER, highlightthickness=1)
        img_frame.pack(pady=(0, 12))

        self.image_label = Label(img_frame, bg=theme.Colors.BG_SECONDARY)
        self.image_label.pack(padx=10, pady=10)
        afficher_photo(self.image_label)
        self.update_permissions()

    def update_permissions(self):
        allowed = has_permission("manage_users")
        for button in self.action_buttons:
            button.state(["!disabled"] if allowed else ["disabled"])
            button.config(cursor="hand2" if allowed else "arrow", takefocus=allowed)

    @requires_permission("manage_users")
    def load_users(self):
        """Charge les utilisateurs dans le tableau"""
        db = Bdonnee()
        users = db.recuperer(1)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for user in users:
            role_name = User.ROLES.get(user['role'], "Rôle inconnu")
            self.tree.insert("", "end", iid=user['id'], values=(
                user['username'],
                user['nom'],
                user['prenom'],
                format_telephone(user['telephone']),
                user['email'],
                role_name
            ))

    def on_select(self, event):
        """Gère la sélection d'un utilisateur"""
        selected = self.tree.selection()
        if not selected:
            afficher_photo(self.image_label)
            return
        telephone = str(self.tree.item(selected[0])["values"][3]).strip()
        try:
            chemin = photo_path("users", telephone)
        except ValueError:  # Valeur qui sortirait du dossier des photos.
            chemin = None
        afficher_photo(self.image_label, chemin)

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            self.edit_user()

    @requires_permission("manage_users")
    def add_user(self):
        """Affiche le formulaire d'ajout"""
        self._show_user_form()

    @requires_permission("manage_users")
    def edit_user(self):
        """Affiche le formulaire de modification"""
        selected = self.tree.selection()
        if not selected:
            notifier(self, "Sélectionnez d'abord un compte dans le tableau.", "warning")
            return

        user_id = int(selected[0])
        db = Bdonnee()
        users = db.recuperer(1)
        user_data = next((u for u in users if u['id'] == user_id), None)

        if user_data:
            self._show_user_form(user_data)

    @requires_permission("manage_users")
    def delete_user(self):
        """Supprime un utilisateur"""
        selected = self.tree.selection()
        if not selected:
            notifier(self, "Sélectionnez d'abord un compte dans le tableau.", "warning")
            return

        user_id = int(selected[0])
        user_data = self.tree.item(selected[0])["values"]
        username = user_data[0]
        try:
            db = Bdonnee()
            cible = next((u for u in db.recuperer(1) if u['id'] == user_id), None)
            refus = refus_suppression(settings.current_user, cible, db.compter_administrateurs()) if cible else \
                "Ce compte n'existe plus. Actualisez la liste."
        except Exception as error:
            refus = f"Vérification impossible : {error}"
        if refus:
            notifier(self, refus, "warning")
            return

        if messagebox.askyesno("Confirmation", f"Voulez-vous supprimer l'utilisateur {username} ?"):
            db = Bdonnee()
            if db.supprimer(1, user_id):
                warning = getattr(db, "last_warning", "")
                if isinstance(warning, str) and warning:
                    notifier(self, f"Compte {username} supprimé. {warning}", "warning")
                else:
                    notifier(self, f"Compte {username} supprimé.")
                self.load_users()
                self.on_select(None)
            else:
                notifier(self, db.last_error or "Suppression impossible. Réessayez.", "error")

    @requires_permission("manage_users")
    def _show_user_form(self, user_data=None):
        """Affiche le formulaire utilisateur"""
        dialog = Toplevel(self)
        dialog.title("Ajouter un utilisateur" if not user_data else "Modifier un utilisateur")
        configure_dialog(dialog, self)

        # Configuration des champs
        fields_config = {
            "username": {"label": "Nom d'utilisateur *", "type": "entry"},
            "nom": {"label": "Nom *", "type": "entry"},
            "prenom": {"label": "Prénom *", "type": "entry"},
            "telephone": {"label": "Téléphone *", "type": "entry"},
            "email": {"label": "Email *", "type": "entry", "validator": validate_email},
            "password": {"label": "Mot de passe *", "type": "password"},
            "role": {"label": "Rôle", "type": "option", "options": roles_attribuables(settings.current_user)}
        }

        # Valeurs par défaut : l'indicatif guinéen est déjà saisi.
        default_values = {"telephone": VALEUR_PAR_DEFAUT}
        if user_data:
            default_values = {
                "username": user_data.get('username', ''),
                "nom": user_data.get('nom', ''),
                "prenom": user_data.get('prenom', ''),
                "telephone": format_telephone(user_data.get('telephone')) or VALEUR_PAR_DEFAUT,
                "email": user_data.get('email', ''),
                "role": User.ROLES.get(user_data.get('role'), "Agent de parking")
            }
            # Ne pas pré-remplir le mot de passe
            fields_config.pop("password", None)

        for field_name, field_config in fields_config.items():
            if field_name in default_values:
                field_config["default"] = default_values[field_name]

        # Créer le formulaire
        form = ModernForm(
            dialog,
            "Modifier un compte" if user_data else "Créer un compte",
            fields_config,
            "Enregistrer",
            lambda values: self._save_user(values, user_data if user_data else None, dialog)
        )

    @requires_permission("manage_users")
    def _save_user(self, values, user_data, dialog):
        """Sauvegarde un compte (user_data : le compte modifié, ou None pour une création)."""
        user_id = user_data["id"] if user_data else None
        role_label = values.get("role")
        values, errors = valider_compte(values, nouveau=user_id is None)
        roles = {nom: role for role, nom in User.ROLES.items()}
        if role_label not in roles:
            errors["role"] = "Choisissez un rôle dans la liste."
        if errors:
            report_form_error(dialog, "Vérifiez les champs signalés.", errors)
            return
        role = roles[role_label]

        try:
            db = Bdonnee()
            if db.nom_utilisateur_pris(values["username"], exclude_id=user_id):
                report_form_error(dialog, "Vérifiez les champs signalés.",
                                  {"username": "Ce nom d'utilisateur est déjà pris."})
                return
            acteur = settings.current_user
            refus = (refus_modification(acteur, user_data, role, db.compter_administrateurs()) if user_data
                     else ("Vous ne pouvez pas attribuer un rôle supérieur au vôtre." if role > acteur.role else ""))
        except Exception as error:
            report_form_error(dialog, f"Enregistrement impossible : {error}")
            return
        if refus:
            report_form_error(dialog, refus, {"role": refus} if "rôle" in refus else {})
            return

        if user_id:
            # Modification
            nouvelles_valeurs = {
                "username": values["username"],
                "nom": values["nom"],
                "prenom": values["prenom"],
                "telephone": values["telephone"],
                "email": values["email"],
                "role": role
            }

            if db.modifier(1, user_id, nouvelles_valeurs, notify=False):
                warning = getattr(db, "last_warning", "")
                if isinstance(warning, str) and warning:
                    notifier(self, f"Compte {values['username']} modifié. {warning}", "warning")
                else:
                    notifier(self, f"Compte {values['username']} modifié.")
                dialog.destroy()
                self.load_users()
            else:
                self._report_user_error(dialog, db.last_error or "Modification impossible. Réessayez.")
        else:
            # Ajout (mot de passe déjà contrôlé par valider_compte)
            password_hash = bcrypt.hashpw(values["password"].encode('utf-8'), bcrypt.gensalt())

            if db.ajouter(1, [
                values["username"],
                values["nom"],
                values["prenom"],
                values["telephone"],
                values["email"],
                password_hash,
                role
            ], notify=False):
                notifier(self, f"Compte {values['username']} créé.")
                dialog.destroy()
                self.load_users()
            else:
                self._report_user_error(dialog, db.last_error or "Enregistrement impossible. Réessayez.")

    @staticmethod
    def _report_user_error(dialog, message):
        errors = {"email": "Cette adresse email est déjà utilisée."} if "duplicate" in message.lower() and "email" in message.lower() else {}
        report_form_error(dialog, "Vérifiez les champs signalés." if errors else message, errors)
