"""Retours non bloquants : l'utilisateur n'a pas de fenêtre à fermer."""

# Durées d'affichage : un avertissement reste plus longtemps qu'une confirmation.
DUREES = {"success": 3000, "warning": 7000, "error": 7000}


def notifier(view, message, kind="success"):
    """Afficher un message dans la fenêtre principale, sans bloquer la saisie."""
    main_window = getattr(view, "main_window", None)
    show = getattr(main_window, "show_notification", None)
    if callable(show):
        show(message, duration=DUREES.get(kind, 3000), kind=kind)
