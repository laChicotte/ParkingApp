"""Raccourcis clavier attachés à une vue, retirés quand la vue disparaît."""


def bind_view_shortcuts(view, shortcuts):
    """Lier des touches à la fenêtre principale tant que la vue existe.

    shortcuts : {séquence Tk: fonction sans argument}. Les autres liaisons de la
    fenêtre sur la même séquence sont conservées (Tk les retirerait toutes avec unbind).
    """
    top = view.winfo_toplevel()
    bound = []
    for sequence, action in shortcuts.items():
        def handler(event, action=action):
            action()
            return "break"
        bound.append((sequence, top.bind(sequence, handler, add="+")))

    def cleanup(event):
        if event.widget is not view:
            return
        for sequence, funcid in bound:
            try:
                script = top.bind(sequence)
                kept = "\n".join(line for line in script.split("\n") if funcid not in line)
                top.bind(sequence, kept)
                top.deletecommand(funcid)
            except Exception:  # Fenêtre déjà détruite à la fermeture.
                pass

    view.bind("<Destroy>", cleanup, add="+")
