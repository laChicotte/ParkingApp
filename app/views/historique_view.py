"""
Historique des passages, filtrable par période, sens et recherche libre.
"""
from tkinter import Frame, Label, StringVar
from tkinter import ttk

from app.components.fiche import FicheUsager
from app.components.shortcuts import bind_view_shortcuts
from app.config import theme
from app.config.permissions import has_permission, requires_permission
from app.database import Bdonnee
from app.utils.dates import PERIODES, bornes_periode, format_date, format_heure

SENS = {"Tous": None, "Entrées": "Entrée", "Sorties": "Sortie"}
LIMITE = 1000


def libelle_sens(ligne):
    """« Sortie régularisée » pour une sortie enregistrée à la main, sans scan."""
    return "Sortie régularisée" if ligne.get("regularise_par") else ligne["etat"]


class HistoriqueView(Frame):
    """Historique filtré : aujourd'hui par défaut, jamais tout chargé d'un coup."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=theme.Colors.BG_SECONDARY)
        self.main_window = main_window
        self._rows = {}
        self._search_job = None
        if not has_permission("view_history"):
            return
        self.setup_ui()
        self.afficher_historique()

    def setup_ui(self):
        main_content = Frame(self, bg=theme.Colors.BG_SECONDARY)
        main_content.pack(fill="both", expand=True, padx=20, pady=10)
        main_content.columnconfigure(0, weight=1)
        main_content.rowconfigure(0, weight=1)

        left = Frame(main_content, bg=theme.Colors.BG_SECONDARY)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 20))

        # Filtres
        filters = Frame(left, bg=theme.Colors.BG_SECONDARY)
        filters.pack(fill="x", pady=(0, 8))
        self.periode_var = StringVar(self, value=PERIODES[0])
        self.sens_var = StringVar(self, value="Tous")
        self.search_var = StringVar(self)
        for column, (titre, widget) in enumerate((
            ("Période", ttk.Combobox(filters, textvariable=self.periode_var, values=PERIODES,
                                     state="readonly", width=18, style="Form.TCombobox")),
            ("Sens", ttk.Combobox(filters, textvariable=self.sens_var, values=tuple(SENS),
                                  state="readonly", width=10, style="Form.TCombobox")),
            ("Rechercher (nom, plaque, code, téléphone)",
             ttk.Entry(filters, textvariable=self.search_var, style="Form.TEntry")),
        )):
            Label(filters, text=titre, font=(theme.FONT_FAMILY, 9, "bold"), anchor="w",
                  bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).grid(
                      row=0, column=column, columnspan=2 if column == 2 else 1, sticky="w", padx=(0, 12))
            widget.grid(row=1, column=column, sticky="ew", padx=(0, 12))
            if isinstance(widget, ttk.Combobox):
                widget.bind("<<ComboboxSelected>>", lambda event: self.afficher_historique())
            else:
                self.search_entry = widget
                widget.bind("<Return>", lambda event: self.afficher_historique())
                widget.bind("<Escape>", lambda event: self.search_var.set(""))
        filters.columnconfigure(2, weight=1)
        ttk.Button(filters, text="Réinitialiser", style="Secondary.TButton", cursor="hand2",
                   command=self.reinitialiser).grid(row=1, column=3, sticky="e")
        self.search_var.trace_add("write", self._planifier_recherche)

        # Résumé
        summary = Frame(left, bg=theme.Colors.BG_SECONDARY)
        summary.pack(side="bottom", fill="x", pady=(8, 0))
        self.result_var = StringVar(self)
        Label(summary, textvariable=self.result_var, font=(theme.FONT_FAMILY, 9),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).pack(side="left")
        Label(summary, text="Ctrl+F : rechercher · F5 : actualiser", font=(theme.FONT_FAMILY, 9),
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_SECONDARY).pack(side="right")

        # Tableau
        tree_frame = Frame(left, bg=theme.Colors.BG_SECONDARY)
        tree_frame.pack(fill="both", expand=True)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        scrollbar = ttk.Scrollbar(tree_frame)
        scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(tree_frame, orient="horizontal")
        horizontal.grid(row=1, column=0, sticky="ew")
        columns = (("date", "Date", 95), ("heure", "Heure", 65), ("etat", "Sens", 130),
                   ("nom", "Nom et prénom", 170), ("plaque", "Plaque", 100), ("code", "Code-barres", 95),
                   ("telephone", "Téléphone", 100), ("marque", "Marque", 90))
        self.tree = ttk.Treeview(tree_frame, columns=[c[0] for c in columns], show="headings", height=15,
                                 yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        scrollbar.config(command=self.tree.yview)
        horizontal.config(command=self.tree.xview)
        for name, heading, width in columns:
            self.tree.heading(name, text=heading, anchor="w")
            self.tree.column(name, width=width, minwidth=width, anchor="w")
        self.tree.tag_configure("Entrée", foreground=theme.Colors.SUCCESS)
        self.tree.tag_configure("Sortie", foreground=theme.Colors.WARNING)
        self.tree.tag_configure("regularisee", foreground=theme.Colors.ERROR)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.fiche = FicheUsager(main_content, "Détail du passage")
        self.fiche.grid(row=0, column=1, sticky="ns")
        bind_view_shortcuts(self, {
            "<Control-f>": self._focus_recherche, "<Control-F>": self._focus_recherche,
            "<F5>": self.afficher_historique,
        })

    def _focus_recherche(self):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def _planifier_recherche(self, *args):
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(350, self.afficher_historique)

    def reinitialiser(self):
        self.periode_var.set(PERIODES[0])
        self.sens_var.set("Tous")
        self.search_var.set("")  # Relance l'affichage via la recherche différée.

    @requires_permission("view_history")
    def afficher_historique(self):
        """Affiche les passages correspondant aux filtres."""
        if self._search_job is not None:
            self.after_cancel(self._search_job)
            self._search_job = None
        debut, fin = bornes_periode(self.periode_var.get())
        try:
            db = Bdonnee()
            rows, tronque = db.rechercher_historique(debut, fin, SENS.get(self.sens_var.get()),
                                                     self.search_var.get(), LIMITE)
            erreur = db.last_error
        except Exception as error:
            rows, tronque, erreur = [], False, str(error)

        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        for ligne in rows:
            iid = str(ligne["historique_id"])
            self._rows[iid] = ligne
            tag = "regularisee" if ligne.get("regularise_par") else ligne["etat"]
            self.tree.insert("", "end", iid=iid, tags=(tag,), values=(
                format_date(ligne["date"]), format_heure(ligne["heure"]), libelle_sens(ligne),
                f"{ligne['prenom']} {ligne['nom']}", ligne["immatriculation"], ligne["code_barre"],
                ligne["telephone"], ligne["marque"],
            ))
        self.fiche.vider()
        if erreur:
            self.result_var.set(erreur)
        elif tronque:
            self.result_var.set(f"Les {LIMITE} passages les plus récents sont affichés. "
                                "Précisez la période ou la recherche pour voir les autres.")
        else:
            self.result_var.set(f"{len(rows)} passage(s)" if rows else "Aucun passage pour ces filtres.")

    @requires_permission("view_history")
    def on_select(self, event):
        selected = self.tree.selection()
        ligne = self._rows.get(selected[0]) if selected else None
        if ligne is None:
            self.fiche.vider()
            return
        regularisation = ([("Régularisée par", ligne["regularise_par"])]
                          if ligne.get("regularise_par") else [])
        self.fiche.afficher(ligne["code_barre"], [
            ("Sens", libelle_sens(ligne)),
            *regularisation,
            ("Date", f"{format_date(ligne['date'])} à {format_heure(ligne['heure'])}"),
            ("Nom", f"{ligne['prenom']} {ligne['nom']}"),
            ("Statut", ligne.get("statut")),
            ("Plaque", ligne["immatriculation"]),
            ("Code-barres", ligne["code_barre"]),
            ("Téléphone", ligne["telephone"]),
            ("Marque", ligne["marque"]),
            ("Couleur", ligne.get("couleur")),
        ])
