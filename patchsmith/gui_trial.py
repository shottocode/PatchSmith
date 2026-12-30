"""The window with the result of "Try 20 phrases": each original with its translation below, and from here the
translation of the whole game can start. See trial.py."""
import tkinter as tk
from tkinter import ttk

from . import theme, trial

WIDTH, LINES = 84, 24  # characters and lines


class Window:
    """app: gui.App; result: trial.Finished.result; go_on: the function that translates the whole game."""

    def __init__(self, app, result, go_on):
        self.go_on = go_on
        self.is_closed = False
        top = self.top = tk.Toplevel(app.root)
        top.withdraw()
        top.title("Trial translation")
        top.configure(background=app.colors["background"])
        top.transient(app.root)
        frame = ttk.Frame(top, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        self.text = tk.Text(frame, wrap="word", width=WIDTH, height=LINES, font="TkDefaultFont")
        theme.color_text(self.text, app.colors)
        self.text.tag_configure("original", foreground=app.colors["muted"], spacing1=8)
        self.text.tag_configure("translation", spacing1=2, spacing3=2)
        for original, translation in result["pairs"]:
            self.text.insert("end", original.strip() + "\n", "original")
            self.text.insert("end", (translation or "–").strip() + "\n", "translation")
        self.text.configure(state="disabled")
        scrollbar = ttk.Scrollbar(frame, command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.summary = ttk.Label(frame, text=trial.summary(result), justify="left")
        self.summary.grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.btn_translate = ttk.Button(buttons, text="Translate the whole game", command=self.translate)
        self.btn_translate.pack(side="left", padx=(0, 6))
        self.btn_close = ttk.Button(buttons, text="Close", command=self.close)
        self.btn_close.pack(side="left")

        top.update_idletasks()
        self.summary.configure(wraplength=self.text.winfo_reqwidth())
        top.update_idletasks()
        root = app.root
        x = root.winfo_rootx() + max(0, (root.winfo_width() - top.winfo_reqwidth()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - top.winfo_reqheight()) // 3)
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        top.minsize(top.winfo_reqwidth() * 2 // 3, top.winfo_reqheight() // 2)
        top.bind("<Escape>", lambda _e: self.close())
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.deiconify()
        theme._title_bar(top, app.colors.get("name") == "dark")
        if theme.ON_SHOW is not None:
            theme.ON_SHOW("info")
        try:
            top.grab_set()
        except tk.TclError:
            pass
        self.btn_close.focus_set()

    def translate(self):
        self.close()
        self.go_on()

    def close(self):
        if self.is_closed:
            return
        self.is_closed = True
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()
