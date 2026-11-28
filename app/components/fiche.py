"""Fiche latérale d'un usager : photo et informations, lisibles d'un coup d'œil."""
from tkinter import Frame, Label

from app.components.photo import afficher_photo
from app.config import theme
from app.utils.photos import photo_path


class FicheUsager(Frame):
    def __init__(self, parent, titre="Fiche", message_vide="Sélectionnez une ligne pour voir la fiche."):
        super().__init__(parent, bg=theme.Colors.BG_SECONDARY, width=260)
        self.pack_propagate(False)
        self.message_vide = message_vide
        Label(self, text=titre, font=(theme.FONT_FAMILY, 13, "bold"), anchor="w",
              bg=theme.Colors.BG_SECONDARY, fg=theme.Colors.TEXT_PRIMARY).pack(fill="x", pady=(0, 8))
        cadre = Frame(self, bg=theme.Colors.BG_SECONDARY,
                      highlightbackground=theme.Colors.BORDER, highlightthickness=1)
        cadre.pack(pady=(0, 10))
        self.photo = Label(cadre, bg=theme.Colors.BG_SECONDARY)
        self.photo.pack(padx=10, pady=10)
        # Zone d'actions en bas, réservée avant les détails pour rester toujours visible.
        self.actions = Frame(self, bg=theme.Colors.BG_SECONDARY)
        self.actions.pack(side="bottom", fill="x")
        self.details = Frame(self, bg=theme.Colors.BG_PRIMARY, padx=12, pady=10)
        self.details.pack(fill="both", expand=True)
        self.details.columnconfigure(1, weight=1)
        self.vider()

    TAILLE_PHOTO = (120, 120)

    def vider(self):
        afficher_photo(self.photo, size=self.TAILLE_PHOTO)
        self._remplir([])
        Label(self.details, text=self.message_vide, font=(theme.FONT_FAMILY, 10), wraplength=220,
              justify="left", anchor="w", bg=theme.Colors.BG_PRIMARY,
              fg=theme.Colors.TEXT_SECONDARY).grid(row=0, column=0, columnspan=2, sticky="w")

    def afficher(self, code_barre, lignes):
        """lignes : liste de (libellé, valeur). La photo suit le code-barres."""
        try:
            chemin = photo_path("owners", code_barre)
        except ValueError:
            chemin = None
        afficher_photo(self.photo, chemin, size=self.TAILLE_PHOTO)
        self._remplir(lignes)

    def _remplir(self, lignes):
        for widget in self.details.winfo_children():
            widget.destroy()
        for row, (libelle, valeur) in enumerate(lignes):
            Label(self.details, text=libelle, font=(theme.FONT_FAMILY, 9), anchor="w",
                  bg=theme.Colors.BG_PRIMARY, fg=theme.Colors.TEXT_SECONDARY).grid(
                      row=row, column=0, sticky="nw", padx=(0, 10), pady=1)
            Label(self.details, text=valeur if valeur not in (None, "") else "—",
                  font=(theme.FONT_FAMILY, 10, "bold"), anchor="w", justify="left", wraplength=150,
                  bg=theme.Colors.BG_PRIMARY, fg=theme.Colors.TEXT_PRIMARY).grid(
                      row=row, column=1, sticky="w", pady=1)
