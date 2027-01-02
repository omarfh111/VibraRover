"""Native launcher. All installations and child processes run off the UI thread."""
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox

from . import runtime

BG, PANEL, EDGE = "#0c141e", "#14212f", "#263749"
WHITE, MUTED, GREEN, CYAN = "#edf6ff", "#a4bace", "#5de7b8", "#5cd8ff"
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MODES = [
    ("demo", "Simulation automatique", "Scénario guidé · 18 secondes", "Lancer la simulation",
     "Observez le terrain, le freinage et la réaction aux pertes de signal. Aucune caméra ni carte Arduino requise."),
    ("phone", "Téléphone", "Flux vidéo IP Webcam", "Ouvrir le flux vidéo",
     "Même Wi-Fi que le PC. Détections en direct, moteurs simulés."),
    ("webcam", "Webcam du PC", "Vision en direct", "Ouvrir la webcam",
     "Détection et trajectoire simulée. Utilisez 0 pour la caméra principale."),
    ("rover", "Rover physique", "Arduino Uno + ESP32", "Continuer dans le terminal",
     "Connexion dans le terminal avec URL, IP et clé privée. Appuyez sur Entrée pour observer, moteurs désarmés."),
    ("webots", "Webots 3D", "Parcours à six blocs", "Ouvrir Webots",
     "Ouverture du monde à six blocs avec Webots installé sur ce PC. Le mode actif s’affiche dans le simulateur."),
]


def font(size, bold=False):
    return (FONT, -size, "bold" if bold else "normal")


def label(parent, text, size=14, fg=WHITE, bold=False, **kw):
    return tk.Label(parent, text=text, font=font(size, bold), fg=fg, bg=parent["bg"],
                    anchor="w", padx=0, pady=0, **kw)


def button(parent, text, action, bg, fg):
    return tk.Button(parent, text=text, command=action, font=font(15, True), fg=fg, bg=bg,
                     activebackground="#9af6d6" if bg == GREEN else EDGE, activeforeground=fg,
                     cursor="hand2", relief="flat", bd=0, highlightthickness=1,
                     highlightcolor=CYAN, highlightbackground=bg, padx=16, pady=9)


class Window(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("VibraRover  •  Centre de pilotage")
        self.configure(bg=BG)
        w, h = min(1000, self.winfo_screenwidth()-30), min(666, self.winfo_screenheight()-88)
        self.geometry(f"{w}x{h}")
        self.minsize(840, 565)
        self.compact = h < 640
        self.busy = False
        self.events = queue.Queue()
        self.protocol("WM_DELETE_WINDOW", self.close)
        art = runtime.ROOT / "docs/assets"
        self.course = tk.PhotoImage(file=art / "course.png")
        strip = tk.PhotoImage(file=art / "icons.png")
        self.icons = []
        for i in range(6):
            icon = tk.PhotoImage(width=28, height=28)
            self.tk.call(icon, "copy", strip, "-from", i*28, 0, (i+1)*28, 28)
            self.icons.append(icon)
        self.iconphoto(True, self.icons[-1])

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=32, pady=12 if self.compact else 19)
        tk.Label(head, image=self.icons[-1], bg=BG).pack(side="left")
        label(head, "VibraRover", 25, WHITE, True).pack(side="left", padx=(10, 20))
        label(head, "/    CENTRE DE PILOTAGE", 13, CYAN, True).pack(side="left")
        self.tools = button(head, "Diagnostic", lambda: self.run("check"), PANEL, CYAN)
        self.tools.pack(side="right")
        tk.Frame(self, height=1, bg=EDGE).pack(fill="x")

        foot = tk.Frame(self, bg=BG)
        foot.pack(side="bottom", fill="x", padx=32, pady=12 if self.compact else 18)
        self.dot = label(foot, "●", 14, GREEN)
        self.dot.pack(side="left", padx=(0, 8))
        self.status = label(foot, "", 13, MUTED)
        self.status.pack(side="left")
        label(foot, f"Python {sys.version_info.major}.{sys.version_info.minor}", 13, MUTED).pack(side="right")
        tk.Frame(self, height=1, bg=EDGE).pack(side="bottom", fill="x")

        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True, padx=32, pady=16 if self.compact else 26)
        left = tk.Frame(main, bg=BG, width=342 if w < 955 else 364)
        left.pack(side="left", fill="y", padx=(0, 24))
        left.pack_propagate(False)
        label(left, "Choisir un mode", 23, WHITE, True).pack(fill="x", pady=(0, 12))
        self.tiles = []
        for i, (_, title, subtitle, _, _) in enumerate(MODES):
            tile = tk.Canvas(left, height=1, bg=PANEL, bd=0, highlightthickness=1,
                             highlightcolor=CYAN, highlightbackground=PANEL, takefocus=True, cursor="hand2")
            tile.pack(fill="both", expand=True, pady=(0, 8 if i < 4 else 0))
            tile.bind("<Configure>", lambda event, i=i: self.draw(i))
            tile.bind("<Button-1>", lambda event, i=i: self.select(i))
            tile.bind("<Return>", lambda event, i=i: self.select(i))
            tile.bind("<space>", lambda event, i=i: self.select(i))
            tile.bind("<Enter>", lambda event, i=i: self.draw(i, True))
            tile.bind("<Leave>", lambda event, i=i: self.draw(i))
            self.tiles.append(tile)

        self.right = tk.Frame(main, bg=PANEL, highlightthickness=1, highlightbackground=EDGE)
        self.right.pack(fill="both", expand=True)
        self.start = button(self.right, "", self.go, GREEN, BG)
        self.start.pack(side="bottom", fill="x", padx=24, pady=(10, 20))
        self.edit = tk.StringVar()
        self.entry = tk.Entry(self.right, textvariable=self.edit, bg=BG, fg=WHITE, relief="flat",
                              font=font(15), insertbackground=GREEN, highlightthickness=1,
                              highlightcolor=CYAN, highlightbackground="#405970")
        self.entry.bind("<Return>", lambda _: self.go())
        self.detail = label(self.right, "", 14, MUTED, justify="left", wraplength=470)
        self.detail.pack(side="bottom", fill="x", padx=24, pady=(0, 5))
        self.heading = label(self.right, "", 22, WHITE, True)
        self.heading.pack(side="bottom", fill="x", padx=24, pady=(12, 5))
        img = tk.Canvas(self.right, bg="#0e1d2b", height=1, bd=0, highlightthickness=0)
        img.pack(fill="both", expand=True)
        self.illustration = img.create_image(0, 0, image=self.course)
        img.bind("<Configure>", self.resize_art)
        self.sources = {"phone": "", "webcam": "0"}
        self.mode = None
        self.select(0)
        self.after(100, self.poll)

    def resize_art(self, event):
        event.widget.coords(self.illustration, event.width/2, event.height/2)
        self.detail.configure(wraplength=max(320, event.width-52))

    def draw(self, i, hover=False):
        tile = self.tiles[i]
        chosen = i == self.index
        color = "#123337" if chosen else ("#1d3042" if hover else PANEL)
        tile.configure(bg=color, highlightbackground=GREEN if chosen else color)
        tile.delete("all")
        center = tile.winfo_height() // 2
        tile.create_image(33, center, image=self.icons[i])
        tile.create_text(64, center-11, text=MODES[i][1], anchor="w",
                         fill=GREEN if chosen else WHITE, font=font(16, True))
        tile.create_text(64, center+12, text=MODES[i][2], anchor="w", fill=MUTED, font=font(13))
        x = tile.winfo_width()-25
        tile.create_line(x-4, center-5, x+1, center, x-4, center+5, width=2,
                         fill=GREEN if chosen else "#587489")

    def select(self, i):
        if self.busy:
            return
        if self.mode in self.sources:
            self.sources[self.mode] = self.edit.get()
        self.index = i
        self.mode, title, _, action, info = MODES[i]
        for j in range(len(self.tiles)):
            self.draw(j)
        self.heading.configure(text=title)
        self.detail.configure(text=info)
        self.start.configure(text=action + "   →")
        self.entry.pack_forget()
        if self.mode in self.sources:
            self.edit.set(self.sources[self.mode])
            self.entry.pack(side="bottom", fill="x", padx=24, ipady=8, after=self.start)
            self.entry.focus_set()
            self.entry.select_range(0, "end")
        self.dot.configure(fg=CYAN)
        self.status.configure(text={
            "phone": "URL IP Webcam · Exemple : http://192.168.1.10:8080/video",
            "webcam": "Indice de la webcam · 0 à 99",
            "rover": "Matériel requis · Aucun mouvement au lancement",
            "webots": "Installation locale de Webots requise",
        }.get(self.mode, "Premier lancement : connexion Internet si des dépendances manquent."))

    def go(self):
        if self.busy:
            return
        source = self.edit.get().strip()
        if self.mode == "phone" and "://" not in source:
            self.entry.focus_set()
            self.status.configure(text="Saisissez l’URL complète, par exemple http://192.168.1.10:8080/video")
            self.dot.configure(fg="#ffad6e")
            return
        if self.mode == "webcam" and not source.isdigit():
            self.status.configure(text="Saisissez un indice de webcam, par exemple 0.")
            return
        self.run("camera" if self.mode in self.sources else self.mode, source)

    def run(self, mode, source=""):
        if self.busy:
            return
        self.busy = True
        for item in [self.start, self.tools, self.entry]:
            item.configure(state="disabled")
        self.start.configure(text="En cours…", disabledforeground=BG)
        self.dot.configure(fg=CYAN)
        self.status.configure(text="Démarrage…")

        def worker():
            messages = []

            def notify(line):
                messages.append(line)
                if mode != "check":
                    self.events.put(("progress", line))

            try:
                result = runtime.launch(mode, source, notify)
                if mode == "check":
                    self.events.put(("check", "\n\n".join(messages)))
                elif result:
                    self.events.put(("error", "Échec du lancement. Consultez le terminal et le dépannage du README."))
                else:
                    self.events.put(("done", "Session terminée. Vous pouvez choisir un autre mode."))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while not self.events.empty():
            kind, text = self.events.get()
            if kind == "progress":
                self.status.configure(text=text)
                continue
            self.busy = False
            for item in [self.start, self.tools, self.entry]:
                item.configure(state="normal")
            self.start.configure(text=MODES[self.index][3] + "   →")
            self.dot.configure(fg="#ffa577" if kind == "error" else GREEN)
            if kind == "check":
                self.status.configure(text="Diagnostic terminé.")
                messagebox.showinfo("Diagnostic local", text, parent=self)
            elif kind == "error":
                self.status.configure(text="Vérifiez la configuration avant de réessayer.")
                messagebox.showerror("VibraRover", text, parent=self)
            else:
                self.status.configure(text=text)
        self.after(100, self.poll)

    def close(self):
        if self.busy:
            self.status.configure(text="Fermez la session en cours avec Q ou attendez la fin de la préparation.")
        else:
            self.destroy()
