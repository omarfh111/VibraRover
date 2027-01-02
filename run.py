"""Entrée unique de VibraRover. Le matériel reste facultatif."""
import argparse
import sys

from launcher.runtime import SetupError, launch


def main():
    parser = argparse.ArgumentParser(description="VibraRover · lanceur de démonstration")
    group = parser.add_mutually_exclusive_group()
    for mode, help_text in (
        ("demo", "ouvrir directement le scénario graphique"),
        ("headless", "rejouer le scénario sans interface et enregistrer le CSV"),
        ("rover", "ouvrir le pilote physique dans le terminal, en observation par défaut"),
        ("webots", "ouvrir le monde Webots à six blocs"),
        ("check", "vérifier la configuration locale sans installation"),
        ("prepare", "préparer les dépendances et la caméra pour un usage hors ligne"),
        ("test", "exécuter les tests du lanceur, du banc et de Webots"),
    ):
        group.add_argument("--" + mode, action="store_const", const=mode, dest="mode", help=help_text)
    group.add_argument("--camera", nargs="?", const="0", metavar="URL_OU_INDICE",
                       help="webcam 0 par défaut ou flux IP Webcam, moteurs simulés")
    args = parser.parse_args()
    if args.camera is not None:
        return launch("camera", args.camera)
    if args.mode:
        return launch(args.mode)
    try:
        import tkinter as tk
        from launcher.window import Window
    except ImportError as exc:
        raise SetupError("Installez Tkinter ou lancez python run.py --demo.") from exc
    try:
        Window().mainloop()
    except tk.TclError as exc:
        raise SetupError(f"Interface Tk indisponible ({exc}). Essayez --headless.") from exc
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (SetupError, OSError) as exc:
        sys.exit(f"VibraRover · {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
