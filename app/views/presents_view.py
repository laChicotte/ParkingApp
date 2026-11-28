"""
Motos actuellement dans le parking : dernier passage enregistré = entrée.
"""
from datetime import datetime, timedelta
from tkinter import Frame, Label, StringVar, messagebox
from tkinter import ttk

from app.components.feedback import notifier
from app.components.fiche import FicheUsager
from app.components.shortcuts import bind_view_shortcuts
from app.config import settings, theme
from app.config.permissions import has_permission, requires_permission
from app.database import Bdonnee
from app.utils.dates import format_date, format_duree, format_heure, moment

ACTUALISATION_MS = 30_000
SEUIL_LONGUE_PRESENCE = timedelta(hours=24)


class PresentsView(Frame):
    """Liste des motos présentes, actualisée toute seule pendant qu'elle est affichée."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=theme.Colors.BG_SECONDARY)
        self.main_window = main_window
        self._rows = {}
        self._refresh_job = None
        self._search_job = None
        if not has_permission("view_history"):
            return
        self.setup_ui()
        self.actualiser()

    def setup_ui(self):
        main_content = Frame(self, bg=theme.Colors.BG_SECONDARY)
        main_content.pack(fill="both", expand=True, padx=20, pady=10)
        main_content.columnconfigure(0, weight=1)
        main_content.rowconfigure(0, weight=1)
        left = Frame(main_content, bg=theme.Colors.BG_SECONDARY)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 20))

        top = Frame(left, bg=theme.Colors.BG_SECONDARY)
        top.pack(fill="x", pady=(0, 10))
        self.count_var = StringVar(self, value="—")
        Label(top, textvariable=self.count_var, font=(theme.FONT_FAMILY, 20, "bold"),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.PRIMARY).grid(row=0, column=0, rowspan=2,
                                                                        sticky="w", padx=(0, 24))
        Label(top, text="Rechercher (nom, plaque, code, téléphone)", font=(theme.FONT_FAMILY, 9, "bold"),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).grid(row=0, column=1, columnspan=2, sticky="w")
        self.search_var = StringVar(self)
        self.search_entry = ttk.Entry(top, textvariable=self.search_var, style="Form.TEntry")
        self.search_entry.grid(row=1, column=1, sticky="ew")
        self.search_entry.bind("<Escape>", lambda event: self.search_var.set(""))
        self.search_var.trace_add("write", self._planifier_recherche)
        ttk.Button(top, text="Actualiser", style="Secondary.TButton", cursor="hand2",
                   command=self.actualiser).grid(row=1, column=2, sticky="e", padx=(12, 0))
        top.columnconfigure(1, weight=1)

        summary = Frame(left, bg=theme.Colors.BG_SECONDARY)
        summary.pack(side="bottom", fill="x", pady=(8, 0))
        self.info_var = StringVar(self)
        self.info_label = Label(summary, textvariable=self.info_var, font=(theme.FONT_FAMILY, 9),
                                anchor="w", justify="left", bg=theme.Colors.BG_SECONDARY,
                                fg=theme.Colors.TEXT_SECONDARY)
        self.info_label.pack(fill="x")
        summary.bind("<Configure>", lambda event: self.info_label.config(wraplength=max(200, event.width)))

        tree_frame = Frame(left, bg=theme.Colors.BG_SECONDARY)
        tree_frame.pack(fill="both", expand=True)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        scrollbar = ttk.Scrollbar(tree_frame)
        scrollbar.grid(row=0, column=1, sticky="ns")
        columns = (("nom", "Nom et prénom", 170), ("plaque", "Plaque", 100), ("code", "Code-barres", 95),
                   ("statut", "Statut", 90), ("entree", "Entrée", 130), ("duree", "Présente depuis", 110),
                   ("telephone", "Téléphone", 100))
        self.tree = ttk.Treeview(tree_frame, columns=[c[0] for c in columns], show="headings", height=15,
                                 yscrollcommand=scrollbar.set)
        scrollbar.config(command=self.tree.yview)
        for name, heading, width in columns:
            self.tree.heading(name, text=heading, anchor="w")
            self.tree.column(name, width=width, minwidth=width, anchor="w")
        # Une moto restée plus de 24 h est signalée : oubli de scan ou moto abandonnée.
        self.tree.tag_configure("longue", foreground=theme.Colors.ERROR)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self._on_double_click)

        self.fiche = FicheUsager(main_content, "Fiche de la moto")
        self.fiche.grid(row=0, column=1, sticky="ns")
        # Pour une moto partie sans que sa carte soit scannée à la sortie.
        Label(self.fiche.actions, text="Moto partie sans scan de sortie ? Réservé aux administrateurs.",
              font=(theme.FONT_FAMILY, 9), wraplength=240, justify="left", anchor="w",
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).pack(side="bottom", fill="x", pady=(4, 0))
        self.sortie_btn = ttk.Button(self.fiche.actions, text="Enregistrer la sortie", style="Danger.TButton",
                                     command=self.regulariser_sortie)
        self.sortie_btn.pack(side="bottom", fill="x", pady=(10, 0))
        self.update_permissions()
        bind_view_shortcuts(self, {
            "<Control-f>": self.search_entry.focus_set, "<Control-F>": self.search_entry.focus_set,
            "<F5>": self.actualiser,
        })

    def _planifier_recherche(self, *args):
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(350, self.actualiser)

    @requires_permission("view_history")
    def actualiser(self):
        for name in ("_refresh_job", "_search_job"):
            job = getattr(self, name)
            if job is not None:
                self.after_cancel(job)
                setattr(self, name, None)
        selected = self.tree.selection()
        try:
            db = Bdonnee()
            rows = db.motos_presentes(self.search_var.get())
            erreur = db.last_error
        except Exception as error:
            rows, erreur = [], str(error)

        position = self.tree.yview()[0]
        maintenant = datetime.now()
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        longues = 0
        for ligne in rows:
            iid = str(ligne["owner_id"])
            depuis = moment(ligne["date"], ligne["heure"])
            longue = depuis is not None and maintenant - depuis > SEUIL_LONGUE_PRESENCE
            longues += longue
            ligne = {**ligne, "_depuis": depuis}
            self._rows[iid] = ligne
            self.tree.insert("", "end", iid=iid, tags=("longue",) if longue else (), values=(
                f"{ligne['prenom']} {ligne['nom']}", ligne["immatriculation"], ligne["code_barre"],
                ligne["statut"], f"{format_date(ligne['date'])} {format_heure(ligne['heure'])}",
                format_duree(depuis, maintenant), ligne["telephone"],
            ))
        # L'actualisation automatique ne doit pas faire perdre la ligne consultée.
        self.tree.yview_moveto(position)
        if selected and selected[0] in self._rows:
            self.tree.selection_set(selected[0])
        else:
            self.fiche.vider()
        self.update_permissions()

        filtre = " correspondant à la recherche" if self.search_var.get().strip() else ""
        self.count_var.set(f"{len(rows)} moto(s) présente(s){filtre}")
        actualisee = f"Actualisée à {maintenant:%H:%M} · automatiquement toutes les 30 s · F5 : actualiser"
        if erreur:
            self.info_var.set(erreur)
            self.info_label.config(fg=theme.Colors.ERROR)
        elif longues:
            self.info_var.set(f"{longues} moto(s) en rouge : présentes depuis plus de 24 h, "
                              f"vérifiez un éventuel oubli de scan à la sortie. {actualisee}")
            self.info_label.config(fg=theme.Colors.ERROR)
        else:
            self.info_var.set(actualisee)
            self.info_label.config(fg=theme.Colors.TEXT_SECONDARY)
        self._refresh_job = self.after(ACTUALISATION_MS, self.actualiser)

    def update_permissions(self):
        allowed = has_permission("manage_owners") and bool(self.tree.selection())
        self.sortie_btn.state(["!disabled"] if allowed else ["disabled"])
        self.sortie_btn.config(cursor="hand2" if allowed else "arrow")

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell" and has_permission("manage_owners"):
            self.regulariser_sortie()

    @requires_permission("manage_owners")
    def regulariser_sortie(self):
        """Enregistrer la sortie d'une moto partie sans scan, à l'heure actuelle."""
        selected = self.tree.selection()
        ligne = self._rows.get(selected[0]) if selected else None
        if ligne is None:
            notifier(self, "Sélectionnez d'abord une moto dans la liste.", "warning")
            return
        nom = f"{ligne['prenom']} {ligne['nom']}"
        maintenant = datetime.now()
        if not messagebox.askyesno(
                "Enregistrer la sortie",
                f"Enregistrer la sortie de {nom} ({ligne['immatriculation']}) ?\n\n"
                f"Entrée le {format_date(ligne['date'])} à {format_heure(ligne['heure'])}.\n"
                f"La sortie sera datée de maintenant ({maintenant:%d/%m/%Y %H:%M}) et marquée "
                "« régularisée » dans l'historique, avec votre nom de compte.",
                parent=self):
            return
        utilisateur = getattr(settings.current_user, "username", "") or "compte inconnu"
        try:
            db = Bdonnee()
            ok = db.ajouter_historique(maintenant.date(), ligne["owner_id"], "Sortie", maintenant.time(),
                                       regularise_par=utilisateur)
            erreur = db.last_error
        except Exception as error:
            ok, erreur = False, str(error)
        if ok:
            notifier(self, f"Sortie de {nom} enregistrée.")
        else:
            notifier(self, erreur or "Sortie non enregistrée. Réessayez.", "error")
        self.actualiser()

    @requires_permission("view_history")
    def on_select(self, event):
        self.update_permissions()
        selected = self.tree.selection()
        ligne = self._rows.get(selected[0]) if selected else None
        if ligne is None:
            self.fiche.vider()
            return
        self.fiche.afficher(ligne["code_barre"], [
            ("Nom", f"{ligne['prenom']} {ligne['nom']}"),
            ("Entrée", f"{format_date(ligne['date'])} à {format_heure(ligne['heure'])}"),
            ("Présente depuis", format_duree(ligne["_depuis"])),
            ("Statut", ligne["statut"]),
            ("Plaque", ligne["immatriculation"]),
            ("Code-barres", ligne["code_barre"]),
            ("Téléphone", ligne["telephone"]),
            ("Marque", ligne["marque"]),
            ("Couleur", ligne["couleur"]),
        ])

    def destroy(self):
        for name in ("_refresh_job", "_search_job"):
            job = getattr(self, name, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        super().destroy()
