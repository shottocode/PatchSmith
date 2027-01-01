"""The fields of the "AI service (with your key)" translator in the main window, on their own rows under the
translators' menu: the service, its address (only for "Other"), the key, the model (typed, or chosen from the list the
service gives with "List models") and "Check". They are visible only when this translator is chosen.

Before anything is sent the window asks (ask): how much, and that the service charges for it (ai_service.confirm).
"""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from . import ai_service, auto as automatic, interruption, theme, ui_language as ui, xunity_service
from .backend import BackendError, verify_translator

TITLE = "AI service"
WARNING = ("The AI services (OpenAI, Claude, Gemini, DeepSeek, Mistral...) translate well, but they are not free: "
           "with your key they charge your account on their website for every text. The game's texts are sent to the "
           "service you choose.\n\nPaste your key (it stays only in PatchSmith's settings, on this PC), press \"List "
           "models\" and choose a model: the prices are on the service's website, and the small models cost much less."
           "\n\nBefore starting, PatchSmith tells you how much it is going to send and asks you. The texts already "
           "translated are not sent again.\n\n"
           "With \"LM Studio on this PC\" the model is on your computer: no key, and nothing to pay.")


class Fields:
    """app: gui.App. parent: the frame of the translators' menu."""

    def __init__(self, app, parent, prefs):
        self.app = app

        def table(name):
            return dict(prefs[name]) if isinstance(prefs.get(name), dict) else {}
        self.keys, self.models = table("ai_keys"), table("ai_models")
        self.service = prefs.get("ai_service") if prefs.get("ai_service") in ai_service.SERVICES \
            else ai_service.DEFAULT_SERVICE
        self._lists = {}  # {service: models it listed}, for this session
        self._warned = False
        self.frame = ttk.Frame(parent)
        first, second = ttk.Frame(self.frame), ttk.Frame(self.frame)
        first.pack(anchor="w", pady=(8, 0))
        second.pack(anchor="w", pady=(6, 0))
        ttk.Label(first, text="Service:").pack(side="left")
        self.service_name = tk.StringVar()
        self.service_choice = ttk.Combobox(first, textvariable=self.service_name, state="readonly")
        self.service_choice.pack(side="left", padx=(4, 12))
        self.service_choice.bind("<<ComboboxSelected>>", lambda _e: self._change_service())
        self.address_label = ttk.Label(first, text="Address:")
        self.address = tk.StringVar(value=prefs.get("ai_address") or "")
        self.address_entry = ttk.Entry(first, textvariable=self.address, width=38)
        self.key_label = ttk.Label(second, text="Key:")
        self.key_label.pack(side="left")
        self.key = tk.StringVar()
        self.key_entry = ttk.Entry(second, textvariable=self.key, width=20, show="•")
        self.key_entry.pack(side="left", padx=(4, 12))
        ttk.Label(second, text="Model:").pack(side="left")
        self.model = tk.StringVar()
        self.model_choice = ttk.Combobox(second, textvariable=self.model, width=26)
        self.model_choice.pack(side="left", padx=(4, 6))
        self.btn_models = ttk.Button(second, text="List models", command=self.list_models)
        self.btn_models.pack(side="left", padx=(0, 6))
        self.btn_check = ttk.Button(second, text="Check", command=self.check)
        self.btn_check.pack(side="left")
        # not to be touched while a work is running (see App.buttons)
        self.widgets = [self.service_choice, self.address_entry, self.key_entry, self.model_choice, self.btn_models,
                        self.btn_check]
        self._name_services()

    # --- fields -----------------------------------------------------------------------------------------------------

    def show(self, visible, first=None):
        """first: the first widget of the row above (the fields go under it)."""
        self.frame.pack_forget()
        if visible:
            self.frame.pack(side="bottom", anchor="w", **({"before": first} if first is not None else {}))

    def change_language(self):
        self._keep()
        self._name_services()

    def _name_services(self):
        """The names of the services in the language of the interface (the menu compares them)."""
        self._labels = {ui.translate(v["label"]): k for k, v in ai_service.SERVICES.items()}
        self.service_choice.configure(values=[v["label"] for v in ai_service.SERVICES.values()])
        ui.widen(self.service_choice, 26)
        self._fill()

    def _fill(self):
        """The fields of the current service."""
        self.service_name.set(next(n for n, k in self._labels.items() if k == self.service))
        self.key.set(self.keys.get(self.service) or "")
        self.model.set(self.models.get(self.service) or "")
        self.model_choice.configure(values=self._lists.get(self.service) or [])
        for w in (self.address_label, self.address_entry):
            w.pack_forget()
        if self.service == "other":
            self.address_label.pack(side="left")
            self.address_entry.pack(side="left", padx=(4, 0))

    def _keep(self):
        """What is written in the fields, for the current service."""
        for kept, value in ((self.keys, ai_service.clean_key(self.key.get())), (self.models, self.model.get().strip())):
            if value:
                kept[self.service] = value
            else:
                kept.pop(self.service, None)

    def _change_service(self):
        self._keep()
        self.service = self._labels.get(self.service_name.get(), self.service)
        self._fill()
        self.app._save_settings()
        self.app._update_service_status()

    def settings(self):
        """For settings.json (see ai_service.choice)."""
        self._keep()
        return {"ai_service": self.service, "ai_address": self.address.get().strip(), "ai_models": dict(self.models),
                "ai_keys": dict(self.keys)}

    def selected(self):
        return ai_service.choice(data=self.settings())

    def status(self):
        """'paused, resumes at 18:30' if the chosen service asked to wait, otherwise ''."""
        from .limiter import Limiter
        try:
            return Limiter("ai", log=None).short_status() if ai_service.paused(self.selected()) else ""
        except (OSError, ValueError, TypeError, AttributeError):
            return ""

    def explain(self):
        """The first time it is chosen, once per session."""
        if not self._warned:
            self._warned = True
            theme.inform(self.app.root, self.app.colors, TITLE, WARNING)

    def ask_live(self, e, folder, enabled, profile):
        """At the end of "Analyze and translate" with this translator (see App._ask_live): the sentences that appear
        while playing can go to the service only with a yes of their own, because they cost money too."""
        selected = self.selected()
        text = ("The phrases found now are already translated. While you play, PatchSmith can also translate the new "
                "phrases that appear (the first time they show in the original language for a moment). Who should do "
                "it?\n\n")
        if ai_service.is_local(ai_service.SERVICES[self.service]["address"] or selected["address"]):
            text += "The AI service is a program on this PC: keep it open while you play."
        else:
            text += ("With the AI service they go to %s, which charges your account for them too: at most %s "
                     "characters each time you play, instructions included." % (
                         _label(self.service), ai_service.grouped(xunity_service.MAX_AI_CHARS)))
        text += ("\n\nWithout it PatchSmith uses the local translator if it is installed, otherwise free Google.\n\n"
                 "It starts with the game and closes on its own when you close the game.")
        choice = theme.choose(
            self.app.root, self.app.colors, "Translation while playing", text,
            [("The AI service", "ai"), ("Without the AI service", "service"),
             ("No one: only the saved translations", "none")], "question")
        if choice is None:  # dialog closed: it stays as it was
            return
        ai, enable = choice == "ai", choice != "none"
        if enable != enabled or ai != xunity_service.ai_allowed(profile):
            try:
                automatic.set_live(folder, enable, self.app._log, ai=ai)
            except Exception as ex:  # noqa: BLE001 - the translation is already in the game: say so and go on
                self.app._log("! I couldn't change the translation while you play (%s): try again with 'Analyze and "
                              "translate'." % ex)
                return
        if not enable:
            e.live = "none"
        elif e.extra.get("live_note") in (None, "no_translator"):  # (otherwise PatchSmith's plugin is not in the game)
            names = xunity_service.expected_translators(dict(profile, live_ai=ai and ai_service.address()))
            e.live = next((n for n in ("ai", "local") if n in names), "online" if names else "none")
            if names:
                e.extra.pop("live_note", None)

    # --- questions to the service (in the background: the answers come back with App.tail) ---------------------------

    def _in_background(self, button, text, func):
        self.app._save_settings()
        button.state(["disabled"])
        button.configure(text=text)

        def work():
            try:
                result = func()
            except BackendError as e:
                result = (False, str(e))
            except Exception as e:  # noqa: BLE001 - no network or odd answer: explain it, no exceptions in the window
                result = (False, "I'm unable to reach the service (%s). Please check your connection and try again."
                          % type(e).__name__)
            self.app.tail.put(("ai", ("models" if button is self.btn_models else "check", result)))
        threading.Thread(target=work, daemon=True).start()

    def check(self):
        """"Check": translates two words with the key and the model written here."""
        selected = dict(self.selected(), language=self.app._target_lang())
        self._in_background(self.btn_check, "Checking…", lambda: verify_translator("ai", selected))

    def list_models(self):
        selected = self.selected()
        self._in_background(self.btn_models, "Checking…",
                            lambda: (True, (selected["service"], ai_service.list_models(selected))))

    def charges(self):
        """True if the chosen service asks for money: then every game needs a yes of its own (see ask)."""
        return not ai_service.is_local(ai_service.SERVICES[self.service]["address"] or self.selected()["address"])

    def ask(self, info):
        """(from the background work) Asks in the window whether to spend: True only with a yes."""
        answer = queue.Queue()
        self.app.tail.put(("ai", ("ask", (info, answer))))
        while True:
            interruption.check()
            try:
                return answer.get(timeout=0.2)
            except queue.Empty:
                continue

    def receive(self, kind, value):
        """What comes back from the background (App._drain_queue)."""
        root, colors = self.app.root, self.app.colors
        if kind == "ask":
            info, answer = value
            choice = None
            try:
                choice = theme.choose(root, colors, "Start the AI service?", ai_service.question(info),
                                      [("Start", True), ("Cancel", None)], "question")
            finally:
                answer.put(choice is True)
            return
        button, text = (self.btn_models, "List models") if kind == "models" else (self.btn_check, "Check")
        button.configure(text=text)
        if not self.app._busy():
            button.state(["!disabled"])
        ok, result = value
        if not ok:
            theme.error(root, colors, TITLE, result)
        elif kind == "check":
            theme.inform(root, colors, TITLE, result)
        else:
            service, names = result
            self._lists[service] = names
            if service == self.service:
                self.model_choice.configure(values=names)
            theme.inform(root, colors, TITLE, (
                "%s has %d models: choose one in the \"Model\" menu, then press \"Check\"." % (
                    _label(service), len(names)) if names else
                "%s doesn't say which models it has: type the name of the model, then press \"Check\"."
                % _label(service)))


def _label(service):
    return ui.translate(ai_service.SERVICES[service]["label"])
