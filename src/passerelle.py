"""Interface graphique de Passerelle pour Dropbox (GTK 3)."""
import os
import signal
import sys
import threading
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib  # noqa: E402

# Avant le chargement de GTK. Un seul identifiant partout (fenêtre, application, fichier .desktop),
# sinon certaines barres des tâches croient voir deux programmes.
APP_ID = "io.github.passerelle.Dropbox"
GLib.set_prgname(APP_ID)

from gi.repository import Gdk, Gio, Gtk, Pango  # noqa: E402

for _name in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_name, "0.1")
        AppIndicator = getattr(__import__("gi.repository", fromlist=[_name]), _name)
        break
    except (ValueError, ImportError, AttributeError):
        AppIndicator = None

import langue  # noqa: E402
import moteur as m  # noqa: E402
from langue import T  # noqa: E402

FREQUENCIES = [(0, T("Seulement quand je clique")), (15, T("Toutes les 15 minutes")),
               (60, T("Toutes les heures")), (1440, T("Une fois par jour"))]
KEEP = [(1, T("1 heure")), (24, T("1 jour")), (168, T("1 semaine")), (720, T("1 mois")),
        (0, T("Sans limite de durée"))]
SYNC_EVERY = [(5, T("Toutes les 5 minutes")), (15, T("Toutes les 15 minutes")), (60, T("Toutes les heures"))]
POLICIES = [("free", T("Vider le cache du streaming, puis mettre en pause si ça ne suffit pas")),
            ("pause", T("Mettre la synchronisation en pause, sans toucher au cache"))]
CSS = b"""
.titre { font-size: 170%; font-weight: bold; }
.soustitre { font-size: 115%; font-weight: bold; }
.carte { padding: 14px; }
.barre { padding: 8px 12px; }
.dialog-action-box { padding: 10px; }
.erreur { color: @error_color; }
"""


def date_text(iso):
    try:
        t = datetime.fromisoformat(iso[:19] + "+00:00").astimezone()
        return t.strftime(T("%d/%m/%Y %H:%M")) if t.year > 2000 else ""
    except ValueError:
        return ""


def when_text(ts):
    t, now = datetime.fromtimestamp(ts), datetime.now()
    return t.strftime(T("aujourd'hui à %H:%M") if t.date() == now.date() else T("le %d/%m/%Y à %H:%M"))


def pretty(path):
    home = os.path.expanduser("~")
    return T("Dossier personnel") + path[len(home):] if path == home or path.startswith(home + "/") else path


def label(text="", css=None, wrap=True, **props):
    w = Gtk.Label(label=text, xalign=props.pop("xalign", 0), **props)
    if wrap:
        w.set_line_wrap(True)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if css:
        w.get_style_context().add_class(css)
    return w


def button(text, callback, icon=None, css=None, tip=None):
    b = Gtk.Button()
    if icon:
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        b.set_always_show_image(True)
    if text:
        b.set_label("\u00a0" + text if icon else text)
    if tip:
        b.set_tooltip_text(tip)
        b.get_accessible().set_name(tip)
    if css:
        b.get_style_context().add_class(css)
    b.connect("clicked", lambda *_: callback())
    return b


def box(vertical=True, spacing=8, margin=0, children=()):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                spacing=spacing)
    b.set_border_width(margin)
    for c in children:
        b.pack_start(c, False, False, 0)
    return b


def in_thread(work, done):
    """Exécute work() hors du fil graphique, puis done(résultat, erreur)."""
    def run():
        try:
            result, error = work(), None
        except (m.RcloneError, OSError, ValueError) as e:
            result, error = None, str(e)
        GLib.idle_add(lambda: done(result, error) and False)
    threading.Thread(target=run, daemon=True).start()


def unique(path):
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


# ------------------------------------------------------------------ dialogues

def message(parent, title, text="", kind=Gtk.MessageType.INFO):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=kind, text=title,
                          secondary_text=text)
    d.add_button(T("Fermer"), Gtk.ResponseType.CLOSE)
    d.connect("response", lambda d, _: d.destroy())
    d.show_all()


def confirm(parent, title, text, action, danger=False):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          text=title, secondary_text=text)
    d.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
    ok = d.add_button(action, Gtk.ResponseType.OK)
    ok.get_style_context().add_class("destructive-action" if danger else "suggested-action")
    d.set_default_response(Gtk.ResponseType.CANCEL if danger else Gtk.ResponseType.OK)
    answer = d.run() == Gtk.ResponseType.OK
    d.destroy()
    return answer


def ask_name(parent, title, action, value="", taken=()):
    d = Gtk.Dialog(title=title, transient_for=parent, modal=True, use_header_bar=0)
    d.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
    ok = d.add_button(action, Gtk.ResponseType.OK)
    ok.get_style_context().add_class("suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    entry = Gtk.Entry(text=value, activates_default=True, width_chars=36)
    note = label("", "erreur")
    d.get_content_area().add(box(margin=14, children=[label(T("Nom :")), entry, note]))
    lowered = {t.casefold() for t in taken}

    def check(*_):
        t = entry.get_text().strip()
        bad = "/" in t or "\\" in t or t in (".", "..")
        exists = t.casefold() in lowered and t != value
        note.set_text(T("Les barres / et \\ ne sont pas permises.") if bad
                      else T("Ce nom est déjà utilisé.") if exists else "")
        ok.set_sensitive(bool(t) and not bad and not exists and t != value)
    entry.connect("changed", check)
    check()
    d.show_all()
    if value:
        entry.select_region(0, len(os.path.splitext(value)[0]))
    result = entry.get_text().strip() if d.run() == Gtk.ResponseType.OK else None
    d.destroy()
    return result


def choose_local(parent, title, folder, many=False):
    d = Gtk.FileChooserDialog(title=title, transient_for=parent, modal=True, select_multiple=many,
                              action=Gtk.FileChooserAction.SELECT_FOLDER if folder
                              else Gtk.FileChooserAction.OPEN)
    d.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
    d.add_button(T("Choisir"), Gtk.ResponseType.OK).get_style_context().add_class("suggested-action")
    d.set_default_response(Gtk.ResponseType.OK)
    paths = d.get_filenames() if d.run() == Gtk.ResponseType.OK else []
    d.destroy()
    return paths


class FolderPicker(Gtk.Dialog):
    """Choix d'un dossier situé dans Dropbox."""

    def __init__(self, parent, remote, start=""):
        super().__init__(title=T("Choisir un dossier dans Dropbox"), transient_for=parent, modal=True,
                         use_header_bar=0)
        self.remote, self.folder, self.load_id = remote, start, 0
        self.set_default_size(460, 420)
        self.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
        self.ok = self.add_button(T("Choisir ce dossier"), Gtk.ResponseType.OK)
        self.ok.get_style_context().add_class("suggested-action")
        self.up = button("", self.go_up, "go-up-symbolic", tip=T("Dossier parent"))
        self.where = label(wrap=False, ellipsize=Pango.EllipsizeMode.START)
        top = box(False, children=[self.up])
        top.pack_start(self.where, True, True, 0)
        top.pack_end(button(T("Nouveau dossier"), self.create, "folder-new-symbolic"), False, False, 0)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.set_placeholder(None)
        self.list.connect("row-activated", lambda _, r: self.load(m.join(self.folder, r.name)))
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroll.add(self.list)
        area = box(margin=12, children=[top])
        area.pack_start(scroll, True, True, 0)
        self.get_content_area().pack_start(area, True, True, 0)
        self.names = []
        self.show_all()
        self.load(start)

    def note(self, text):
        for r in self.list.get_children():
            r.destroy()
        w = label(text, margin=16)
        w.show()
        self.list.set_placeholder(w)

    def load(self, folder):
        self.folder = folder
        self.load_id += 1
        ticket = self.load_id
        self.up.set_sensitive(bool(folder))
        self.where.set_text("Dropbox" + ("/" + folder if folder else ""))
        self.note(T("Chargement…"))

        def done(items, error):
            if ticket != self.load_id or not self.get_visible():
                return
            self.ok.set_sensitive(not error)
            self.names = [i["Name"] for i in items or []]
            self.note(error or T("Aucun sous-dossier ici."))
            for name in self.names:
                row = Gtk.ListBoxRow()
                row.name = name
                row.add(box(False, margin=8, children=[
                    Gtk.Image.new_from_icon_name("folder", Gtk.IconSize.BUTTON), label(name)]))
                self.list.add(row)
            self.list.show_all()
        in_thread(lambda: m.listing(self.remote, folder, True), done)

    def go_up(self):
        self.load(self.folder.rpartition("/")[0])

    def create(self):
        name = ask_name(self, T("Nouveau dossier"), T("Créer"), taken=self.names)
        if name:
            target = m.join(self.folder, name)
            in_thread(lambda: m.call("mkdir", f"{self.remote}:{target}"),
                      lambda _, e: message(self, T("Création impossible"), e, Gtk.MessageType.ERROR)
                      if e else self.load(target))

    def pick(self):
        chosen = self.folder if self.run() == Gtk.ResponseType.OK else None
        self.hide()
        self.destroy()
        return chosen


class BackupDialog(Gtk.Dialog):
    def __init__(self, parent, remote, settings, backup=None):
        super().__init__(title=T("Copie de dossier"), transient_for=parent, modal=True, use_header_bar=0)
        self.remote, self.settings, self.backup = remote, settings, backup
        self.set_default_size(520, -1)
        self.local = backup["local"] if backup else None
        self.folder = backup["folder"] if backup else None
        self.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
        self.ok = self.add_button(T("Enregistrer"), Gtk.ResponseType.OK)
        self.ok.get_style_context().add_class("suggested-action")
        self.send = Gtk.RadioButton.new_with_label(None, T("De cet ordinateur vers Dropbox"))
        self.receive = Gtk.RadioButton.new_with_label_from_widget(
            self.send, T("De Dropbox vers cet ordinateur"))
        if backup and backup["direction"] == "receive":
            self.receive.set_active(True)
        self.local_button = button("", self.pick_local, "computer-symbolic")
        self.remote_button = button("", self.pick_remote, "folder-remote-symbolic")
        for b in (self.local_button, self.remote_button):
            b.set_halign(Gtk.Align.FILL)
        self.every = Gtk.ComboBoxText()
        for minutes, text in FREQUENCIES:
            self.every.append(str(minutes), text)
        self.every.set_active_id(str(backup["every"] if backup else 0))
        self.problem = label("", "erreur")
        self.get_content_area().add(box(margin=16, children=[
            label(T("Sens de la copie"), "soustitre"), self.send, self.receive,
            label(T("Dossier de cet ordinateur"), "soustitre", margin_top=8), self.local_button,
            label(T("Dossier dans Dropbox"), "soustitre", margin_top=8), self.remote_button,
            label(T("Quand copier ?"), "soustitre", margin_top=8), self.every,
            label(T("La copie ajoute et met à jour les fichiers. Elle ne supprime jamais rien, "
                    "et ne remplace pas un fichier plus récent."), margin_top=8), self.problem]))
        self.refresh()
        self.show_all()

    def refresh(self):
        self.local_button.set_label(
            "\u00a0" + (pretty(self.local) if self.local else "Choisir un dossier…"))
        self.remote_button.set_label(
            "\u00a0" + (T("Choisir un dossier…") if self.folder is None
                        else "Dropbox" + ("/" + self.folder if self.folder else T(" (tout)"))))
        text = m.backup_problem({"local": self.local, "remote": self.remote, "folder": self.folder},
                                self.settings) if self.local else None
        self.problem.set_text(text or "")
        self.ok.set_sensitive(bool(self.local) and self.folder is not None and not text)

    def pick_local(self):
        got = choose_local(self, T("Choisir un dossier de cet ordinateur"), True)
        if got:
            self.local = got[0]
            self.refresh()

    def pick_remote(self):
        got = FolderPicker(self, self.remote).pick()
        if got is not None:
            self.folder = got
            self.refresh()

    def get(self):
        result = None
        if self.run() == Gtk.ResponseType.OK:
            result = m.new_backup(self.remote, "send" if self.send.get_active() else "receive",
                                  self.local, self.folder, int(self.every.get_active_id()))
            if self.backup:
                result["id"] = self.backup["id"]
        self.destroy()
        return result


# ------------------------------------------------------------------ pages

class FilesPage(Gtk.Box):
    COL_ICON, COL_NAME, COL_SIZE, COL_DATE, COL_DIR, COL_WHERE = range(6)

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win, self.app, self.folder, self.load_id = win, win.app, "", 0
        self.up = button("", self.go_up, "go-up-symbolic", tip=T("Dossier parent"))
        self.where = label(wrap=False, ellipsize=Pango.EllipsizeMode.START, selectable=False)
        self.where.get_style_context().add_class("soustitre")
        self.spinner = Gtk.Spinner()
        top = box(False, margin=10, children=[self.up])
        top.pack_start(self.where, True, True, 0)
        for w in (button("", self.load, "view-refresh-symbolic", tip=T("Actualiser")),
                  button(T("Nouveau dossier"), self.make_folder, "folder-new-symbolic"),
                  self.send_button(), self.spinner):
            top.pack_end(w, False, False, 0)
        self.pack_start(top, False, False, 0)

        self.store = Gtk.ListStore(str, str, str, str, bool, str)
        self.tree = Gtk.TreeView(model=self.store, search_column=self.COL_NAME)
        self.tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        name = Gtk.TreeViewColumn(T("Nom"))
        name.set_expand(True)
        icon, text = Gtk.CellRendererPixbuf(), Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.MIDDLE)
        text.set_padding(6, 6)
        name.pack_start(icon, False)
        name.pack_start(text, True)
        name.add_attribute(icon, "icon-name", self.COL_ICON)
        name.add_attribute(text, "text", self.COL_NAME)
        self.tree.append_column(name)
        for title, col in ((T("Emplacement"), self.COL_WHERE), (T("Taille"), self.COL_SIZE),
                           (T("Modifié le"), self.COL_DATE)):
            r = Gtk.CellRendererText(xalign=1 if col == self.COL_SIZE else 0)
            r.set_padding(10, 0)
            self.tree.append_column(Gtk.TreeViewColumn(title, r, text=col))
        self.tree.connect("row-activated", self.activated)
        self.tree.get_selection().connect("changed", lambda *_: self.update_buttons())
        self.tree.connect("key-press-event", self.key)
        self.tree.enable_model_drag_dest([], Gdk.DragAction.COPY)
        self.tree.drag_dest_add_uri_targets()
        self.tree.connect("drag-data-received", self.dropped)
        scroll = Gtk.ScrolledWindow()
        scroll.add(self.tree)
        self.empty = label("", xalign=0.5, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, margin=30,
                           justify=Gtk.Justification.CENTER)
        overlay = Gtk.Overlay()
        overlay.add(scroll)
        overlay.add_overlay(self.empty)
        overlay.set_overlay_pass_through(self.empty, True)
        self.pack_start(overlay, True, True, 0)

        self.download_b = button(T("Télécharger"), self.download, "folder-download-symbolic")
        self.link_b = button(T("Lien de partage"), self.link, "insert-link-symbolic")
        self.rename_b = button(T("Renommer"), self.rename, "document-edit-symbolic")
        self.delete_b = button(T("Supprimer"), self.delete, "user-trash-symbolic")
        self.pin_b = button(T("Garder en local"), self.pin, "drive-harddisk-symbolic",
                            tip=T("Garder ce dossier sur cet ordinateur, même sans Internet"))
        bottom = box(False, margin=10, children=[self.pin_b, self.download_b, self.link_b, self.rename_b])
        bottom.pack_end(self.delete_b, False, False, 0)
        self.pack_start(bottom, False, False, 0)
        self.update_buttons()

    def send_button(self):
        menu = Gtk.Menu()
        for text, folder in ((T("Des fichiers…"), False), (T("Un dossier…"), True)):
            item = Gtk.MenuItem(label=text)
            item.connect("activate", lambda _, f=folder: self.upload(
                choose_local(self.win, T("Envoyer vers Dropbox"), f, True)))
            menu.append(item)
        menu.show_all()
        b = Gtk.MenuButton(popup=menu)
        b.add(box(False, 6, children=[
            Gtk.Image.new_from_icon_name("document-send-symbolic", Gtk.IconSize.BUTTON),
            label(T("Envoyer"), wrap=False),
            Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.BUTTON)]))
        b.get_style_context().add_class("suggested-action")
        return b

    # -- affichage
    def load(self, folder=None):
        if not self.app.remote:
            return
        changed = folder is not None and folder != self.folder
        if folder is not None:
            self.folder = folder
        self.load_id += 1
        ticket, remote, here = self.load_id, self.app.remote, self.folder
        self.where.set_text("Dropbox" + "".join(" › " + p for p in here.split("/") if p))
        self.up.set_sensitive(bool(here))
        self.spinner.start()
        if changed:
            self.store.clear()
        self.empty.set_text("" if len(self.store) else T("Chargement…"))

        def done(items, error):
            if ticket != self.load_id:
                return
            self.spinner.stop()
            self.store.clear()
            for i in items or []:
                self.store.append([
                    "folder" if i["IsDir"] else self.icon(i["Name"]), i["Name"],
                    "" if i["IsDir"] else m.size_text(i["Size"]),
                    "" if i["IsDir"] else date_text(i["ModTime"]), i["IsDir"],
                    self.where_text(remote, m.join(here, i["Name"]))])
            self.empty.set_text(error or ("" if items else
                                T("Ce dossier est vide.\nGlissez des fichiers ici pour les "
                                  "envoyer.")))
        in_thread(lambda: m.listing(remote, here), done)

    def where_text(self, remote, path):
        pin = self.app.settings.pin_for(remote, path)
        return T("En ligne") if not pin else T("✓ Local") if pin["ready"] else T("Local, en cours")

    def refresh_where(self):
        for row in self.store:
            row[self.COL_WHERE] = self.where_text(self.app.remote, m.join(self.folder, row[self.COL_NAME]))
        self.update_buttons()

    @staticmethod
    def icon(name):
        kind, _ = Gio.content_type_guess(name, None)
        generic = Gio.content_type_get_generic_icon_name(kind)
        return generic if generic and Gtk.IconTheme.get_default().has_icon(generic) else "text-x-generic"

    def selection(self):
        model, paths = self.tree.get_selection().get_selected_rows()
        return [(model[p][self.COL_NAME], model[p][self.COL_DIR]) for p in paths]

    def update_buttons(self):
        chosen = self.selection()
        n = len(chosen)
        self.pin_b.set_sensitive(n == 1 and chosen[0][1] and not self.app.settings.pin_for(
            self.app.remote, m.join(self.folder, chosen[0][0])))
        self.download_b.set_sensitive(n > 0)
        self.delete_b.set_sensitive(n > 0)
        self.rename_b.set_sensitive(n == 1)
        self.link_b.set_sensitive(n == 1)

    def names(self):
        return [r[self.COL_NAME] for r in self.store]

    def pin(self):
        (name, _), = self.selection()
        self.win.folder.add_pin(m.join(self.folder, name))

    def covers_pin(self, names):
        """Renommer ou supprimer un dossier gardé en local casserait sa synchronisation."""
        for p in self.app.settings.pins:
            if p["remote"] == self.app.remote and any(
                    m.inside("/" + p["folder"], "/" + m.join(self.folder, n)) for n in names):
                message(self.win, T("Ce dossier est gardé sur cet ordinateur"),
                        T("Repassez d'abord « {0} » en streaming, dans l'onglet « Sur cet "
                          "ordinateur ».",
                          p['folder']), Gtk.MessageType.WARNING)
                return True
        return False

    def go_up(self):
        if self.folder:
            self.load(self.folder.rpartition("/")[0])

    def key(self, _, event):
        if event.keyval == Gdk.KEY_BackSpace:
            self.go_up()
            return True
        if event.keyval == Gdk.KEY_Delete and self.selection():
            self.delete()
            return True
        return False

    def activated(self, _tree, path, _col):
        row = self.store[path]
        if row[self.COL_DIR]:
            self.load(m.join(self.folder, row[self.COL_NAME]))
        elif confirm(self.win, T("Ouvrir « {0} » ?", row[self.COL_NAME]),
                     T("Une copie sera placée dans vos téléchargements puis ouverte. Vos "
                       "modifications sur cette copie ne reviendront pas dans Dropbox."),
                     T("Télécharger et ouvrir")):
            self.fetch([(row[self.COL_NAME], False)], self.downloads(), open_after=True)

    # -- actions
    def refresh_after(self, folder, remote):
        def done(ok, _stats):
            if self.folder == folder and self.app.remote == remote:
                self.load()
        return done

    def dropped(self, _w, context, _x, _y, data, _info, stamp):
        paths = [p for p in (Gio.File.new_for_uri(u).get_path() for u in data.get_uris() or []) if p]
        context.finish(bool(paths), False, stamp)
        if paths:
            GLib.idle_add(lambda: self.upload(paths) and False)

    def upload(self, paths):
        paths = [p.rstrip("/") for p in paths if p.rstrip("/")]
        existing = set(self.names())
        clash = [p for p in paths if os.path.basename(p) in existing]
        if clash and not confirm(
                self.win, T("Remplacer les éléments existants ?"),
                T("Déjà présent dans ce dossier Dropbox :\n")
                + "\n".join("• " + os.path.basename(p) for p in clash[:8])
                + ("\n…" if len(clash) > 8 else "")
                + T("\n\nLes fichiers du même nom seront remplacés."), T("Remplacer"), True):
            return
        for p in paths:
            name = os.path.basename(p)
            verb = "copy" if os.path.isdir(p) else "copyto"
            target = f"{self.app.remote}:{m.join(self.folder, name)}"
            args = [verb, p, target] + (["--create-empty-src-dirs", "--skip-links"] if verb == "copy" else [])
            self.app.jobs.add(m.Job(T("Envoi de « {0} »", name), args,
                                    self.refresh_after(self.folder, self.app.remote),
                                    # rclone ne crée pas de lui-même un dossier vide
                                    before=(lambda t=target: m.call("mkdir", t))
                                    if verb == "copy" else None))

    @staticmethod
    def downloads():
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.expanduser("~")
        os.makedirs(d, exist_ok=True)
        return d

    def download(self):
        items = self.selection()
        where = choose_local(self.win, T("Où enregistrer ?"), True)
        if where:
            self.fetch(items, where[0])

    def fetch(self, items, where, open_after=False):
        for name, is_dir in items:
            target = unique(os.path.join(where, name))
            source = f"{self.app.remote}:{m.join(self.folder, name)}"

            def done(ok, _stats, target=target):
                if ok and open_after:
                    try:
                        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(target).get_uri(), None)
                    except GLib.Error:
                        message(self.win, T("Fichier téléchargé"),
                                T("Aucune application ne sait l'ouvrir. Il se trouve ici :\n{0}",
                                  pretty(target)))
            self.app.jobs.add(m.Job(
                T("Téléchargement de « {0} »", name),
                ["copy", source, target, "--create-empty-src-dirs"] if is_dir
                else ["copyto", source, target], done,
                guard=(where, self.app.settings.reserve()),
                before=(lambda t=target: os.makedirs(t, exist_ok=True)) if is_dir else None))

    def simple(self, title, *calls):
        folder, remote = self.folder, self.app.remote
        self.spinner.start()

        def work():
            for c in calls:
                m.call(*c, timeout=900)

        def done(_, error):
            if error:
                message(self.win, title, error, Gtk.MessageType.ERROR)
            self.refresh_after(folder, remote)(True, None)
        in_thread(work, done)

    def make_folder(self):
        name = ask_name(self.win, T("Nouveau dossier"), T("Créer"), taken=self.names())
        if name:
            self.simple(T("Création impossible"),
                        ("mkdir", f"{self.app.remote}:{m.join(self.folder, name)}"))

    def rename(self):
        (old, _), = self.selection()
        if self.covers_pin([old]):
            return
        name = ask_name(self.win, T("Renommer"), T("Renommer"), old, self.names())
        if name:
            base = f"{self.app.remote}:"
            self.simple(T("Impossible de renommer"),
                        ("moveto", base + m.join(self.folder, old), base + m.join(self.folder, name)))

    def delete(self):
        items = self.selection()
        if self.covers_pin([n for n, _ in items]):
            return
        what = T("« {0} »", items[0][0]) if len(items) == 1 else T("ces {0} éléments", len(items))
        if confirm(self.win, T("Supprimer {0} de Dropbox ?", what),
                   T("La suppression touche tous vos appareils. Dropbox garde les fichiers "
                     "supprimés un certain temps : vous pourrez les récupérer sur dropbox.com."),
                   T("Supprimer"), True):
            self.simple(T("Suppression impossible"), *[
                ("purge" if d else "deletefile", f"{self.app.remote}:{m.join(self.folder, n)}")
                for n, d in items])

    def link(self):
        (name, _), = self.selection()
        if not confirm(self.win, T("Créer un lien pour « {0} » ?", name),
                       T("Toute personne qui reçoit ce lien pourra voir le contenu."), T("Créer le lien")):
            return
        target = f"{self.app.remote}:{m.join(self.folder, name)}"

        def done(url, error):
            if error:
                message(self.win, T("Lien impossible"), error, Gtk.MessageType.ERROR)
            else:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(url.strip(), -1)
                message(self.win, T("Lien copié"), T("Collez-le où vous voulez :\n") + url.strip())
        in_thread(lambda: m.call("link", target), done)


class FolderPage(Gtk.ScrolledWindow):
    """Ce qui est en streaming, ce qui est en local, et la place que ça prend."""

    def __init__(self, win):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.win, self.app, self.updating, self.usage_id = win, win.app, False, 0
        # -- streaming
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.switch.connect("notify::active", self.toggled)
        self.switch.get_accessible().set_name(T("Fichiers en ligne dans le dossier Dropbox"))
        head = box(False)
        head.pack_start(label(T("Votre dossier Dropbox"), "titre"), True, True, 0)
        head.pack_end(self.switch, False, False, 0)
        self.state = label()
        self.open_b = button(T("Ouvrir"), self.open, "folder-open-symbolic", "suggested-action")
        self.path_b = button(T("Changer l'emplacement…"), self.change, "folder-symbolic")
        self.gauge = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER)
        for name in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
            self.gauge.remove_offset_value(name)
        self.usage = label()
        self.clear_b = button(T("Vider le cache"), self.clear, "edit-clear-all-symbolic")
        self.clear_b.set_valign(Gtk.Align.CENTER)
        cache = box(False, 12)
        cache.pack_start(box(spacing=5, children=[self.usage, self.gauge]), True, True, 0)
        cache.pack_end(self.clear_b, False, False, 0)
        # -- local
        pins_head = box(False)
        pins_head.set_margin_top(18)
        pins_head.pack_start(label(T("Dossiers toujours en local"), "titre"), True, True, 0)
        self.add_b = button(T("Ajouter un dossier"), self.choose_pin, "list-add-symbolic", "suggested-action")
        pins_head.pack_end(self.add_b, False, False, 0)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        hint = label(T("Aucun dossier pour l'instant : tout est en ligne."), xalign=0.5, margin=20)
        hint.show()
        self.list.set_placeholder(hint)
        frame = Gtk.Frame()
        frame.add(self.list)
        self.base_l = label()
        self.base_b = button(T("Changer…"), self.change_base)
        self.base_b.set_valign(Gtk.Align.CENTER)
        base = box(False)
        base.pack_start(self.base_l, True, True, 0)
        base.pack_end(self.base_b, False, False, 0)
        # -- espace
        self.cache_max = Gtk.SpinButton.new_with_range(1, 5000, 1)
        self.min_free = Gtk.SpinButton.new_with_range(1, 1000, 1)
        self.keep, self.policy, self.every = Gtk.ComboBoxText(), Gtk.ComboBoxText(), Gtk.ComboBoxText()
        for combo, options in ((self.keep, KEEP), (self.policy, POLICIES), (self.every, SYNC_EVERY)):
            for key, text in options:
                combo.append(str(key), text)
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        for y, (text, widget, unit) in enumerate((
                (T("Taille maximale du cache"), self.cache_max, T("Go")),
                (T("Garder un fichier dans le cache après sa dernière ouverture"), self.keep, None),
                (T("Toujours laisser libre sur le disque"), self.min_free, T("Go")),
                (T("Si la place manque pour un dossier local"), self.policy, None),
                (T("Synchroniser les dossiers locaux"), self.every, None))):
            grid.attach(label(text, width_chars=30, max_width_chars=34), 0, y, 1, 1)
            holder = box(False, 6, children=[widget] + ([label(unit)] if unit else []))
            widget.get_accessible().set_name(text)
            grid.attach(holder, 1, y, 1, 1)
        for cell in self.policy.get_cells():
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            cell.set_property("width-chars", 46)
        self.apply_b = button(T("Appliquer"), self.apply, None, "suggested-action")
        self.apply_b.set_halign(Gtk.Align.START)
        for w in (self.cache_max, self.min_free):
            w.connect("value-changed", self.edited)
        for w in (self.keep, self.policy, self.every):
            w.connect("changed", self.edited)
        space_title = label(T("Espace disque"), "titre", margin_top=18)
        page = box(spacing=12, margin=30, children=[
            head,
            label(T("Un seul dossier, dans votre gestionnaire de fichiers, avec tout votre Dropbox. Un "
                    "fichier n'est téléchargé que lorsque vous l'ouvrez, puis reste un moment dans le "
                    "cache. Les dossiers gardés en local y sont aussi, marqués d'une flèche.")),
            self.state, box(False, children=[self.open_b, self.path_b]), cache,
            pins_head,
            label(T("Ces dossiers sont copiés en entier sur cet ordinateur et marchent sans "
                    "Internet. Les changements vont dans les deux sens, suppressions comprises. "
                    "Si un fichier change des deux côtés à la fois, les deux versions sont "
                    "gardées.")),
            frame, base, space_title, grid, self.apply_b])
        self.add(page)
        self.fill()

    # -- réglages
    def fill(self):
        self.updating = True
        prefs = self.app.settings.prefs
        self.cache_max.set_value(prefs["cache_max"])
        self.min_free.set_value(prefs["min_free"])
        self.keep.set_active_id(str(prefs["keep"]))
        self.policy.set_active_id(prefs["policy"])
        self.every.set_active_id(str(prefs["every"]))
        self.updating = False
        self.edited()

    def chosen(self):
        return {"cache_max": self.cache_max.get_value_as_int(), "min_free": self.min_free.get_value_as_int(),
                "keep": int(self.keep.get_active_id()), "policy": self.policy.get_active_id(),
                "every": int(self.every.get_active_id())}

    def edited(self, *_):
        if not self.updating:
            prefs = self.app.settings.prefs
            self.apply_b.set_sensitive(any(prefs[k] != v for k, v in self.chosen().items()))

    def apply(self):
        for w in (self.cache_max, self.min_free):
            w.update()
        self.app.apply_prefs(self.chosen())

    # -- affichage
    def refresh(self):
        self.refresh_state()
        self.refresh_pins()

    def refresh_state(self):
        if not self.app.remote:
            return
        remote = self.app.remote
        conf = self.app.settings.mount(remote)
        busy = remote in self.app.mounting
        active = m.is_mounted(conf["path"])
        self.updating = True
        self.switch.set_active(conf["on"])
        self.updating = False
        self.switch.set_sensitive(not busy)
        self.open_b.set_sensitive((active or os.path.isdir(conf["path"])) and not busy)
        self.path_b.set_sensitive(not conf["on"] and not busy)
        self.clear_b.set_sensitive(not busy)
        where = pretty(conf["path"])
        pins = [p for p in self.app.settings.pins if p["remote"] == remote]
        self.state.set_text(T("Un instant…") if busy else T("✓ Actif : {0}", where) if active
                            else T("En pause, nouvelle tentative bientôt : {0}", where) if conf["on"]
                            else T("Streaming désactivé : seuls les dossiers en local sont dans {0}", where) if pins
                            else T("Désactivé. Emplacement prévu : {0}", where))
        mount = self.app.mounts.get(remote)
        if active and not busy and mount and mount.shown and mount.shown[1] != self.app.settings.links(remote):
            self.state.set_text(self.state.get_text() + "\n" + T(
                "Un changement de dossier local sera visible ici dès que les fichiers ouverts seront fermés."))
        self.refresh_usage()

    def refresh_pins(self):
        remote = self.app.remote
        if not remote:
            return
        for r in self.list.get_children():
            r.destroy()
        for p in self.app.settings.pins:
            if p["remote"] == remote:
                self.list.add(self.row(p))
        self.list.show_all()
        base = self.app.settings.prefs["base"]
        self.base_l.set_text(T("Fichiers rangés dans : {0}", pretty(base)))
        self.base_b.set_sensitive(not self.app.settings.pins)
        self.base_b.set_tooltip_text(T("Repassez d'abord tous les dossiers en streaming.")
                                     if self.app.settings.pins else None)

    def refresh_usage(self):
        remote = self.app.remote
        self.usage_id += 1
        ticket = self.usage_id

        def done(result, _error):
            if ticket == self.usage_id and result:
                (used, waiting), free = result
                limit = self.app.settings.prefs["cache_max"] * m.GO
                self.gauge.set_value(min(1, used / limit))
                text = T("Cache : {0} sur {1}. Libre sur le disque : {2}.",
                         m.size_text(used), m.size_text(limit), m.size_text(free))
                if waiting:
                    text += T(" {0} fichier(s) en attente d'envoi.", waiting)
                self.usage.set_text(text)
        in_thread(lambda: (m.cache_usage(remote), m.free_space(m.CACHE_ROOT)), done)

    def row(self, p):
        running = self.app.sync_jobs.has(p["id"])
        buttons = []
        if running:
            state, bad = T("Synchronisation en cours ou en attente…"), False
        elif p["paused"]:
            state, bad = T("En pause"), False
        elif p["error"]:
            state, bad = p["error"], True
        elif p["last_ok"]:
            state, bad = T("✓ À jour {0}", when_text(p['last_ok'])), False
        else:
            state, bad = T("Pas encore copié"), False
        if p["blocked"] and not running:
            buttons.append(button(T("Tout récupérer"), lambda: self.app.sync_pin(p, resync=True),
                                  tip=T("Remet partout les fichiers disparus")))
            if p["blocked"] == "deletes":
                buttons.append(button(T("Confirmer les suppressions"), lambda: self.force(p),
                                      css="destructive-action"))
        elif p["paused"]:
            buttons.append(button(T("Reprendre"), lambda: self.app.pause_pin(p, False)))
        else:
            now = button(T("Synchroniser"), lambda: self.app.sync_pin(p))
            now.set_sensitive(not running)
            buttons += [now, button(T("Pause"), lambda: self.app.pause_pin(p, True))]
        stream = button(T("Passer en streaming"), lambda: self.unpin(p))
        stream.set_sensitive(not running)
        go = button("", lambda: self.open_path(self.app.visible_path(p)), "folder-open-symbolic", tip=T("Ouvrir le dossier"))
        go.set_sensitive(os.path.isdir(p["local"]))
        line = box(spacing=6)
        line.get_style_context().add_class("carte")
        line.pack_start(label(p["folder"].replace("/", " › "), "soustitre"), False, False, 0)
        line.pack_start(label(state, "erreur" if bad else None), False, False, 0)
        line.pack_start(box(False, 6, children=[go, *buttons, stream]), False, False, 0)
        row = Gtk.ListBoxRow(activatable=False)
        row.add(line)
        return row

    # -- actions
    def toggled(self, *_):
        if not self.updating:
            self.app.set_mount(self.app.remote, self.switch.get_active())

    def open(self):
        self.open_path(self.app.settings.mount(self.app.remote)["path"])

    def open_path(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
        except GLib.Error as e:
            message(self.win, T("Impossible d'ouvrir le dossier"), e.message, Gtk.MessageType.ERROR)

    def change(self):
        got = choose_local(self.win, T("Choisir un dossier vide"), True)
        if not got:
            return
        prefs = self.app.settings.prefs
        if os.listdir(got[0]) or m.overlaps(got[0], prefs["base"]):
            message(self.win, T("Ce dossier ne convient pas"),
                    T("Choisissez un dossier vide, distinct de celui des dossiers locaux."),
                    Gtk.MessageType.WARNING)
            return
        self.app.settings.mount(self.app.remote)["path"] = got[0]
        self.app.settings.save()
        self.refresh()

    def change_base(self):
        got = choose_local(self.win, T("Où ranger les dossiers locaux ?"), True)
        if not got:
            return
        if any(m.overlaps(got[0], c["path"]) for c in self.app.settings.data["mounts"].values()):
            message(self.win, T("Ce dossier ne convient pas"),
                    T("Il chevauche l'emplacement du streaming."), Gtk.MessageType.WARNING)
            return
        self.app.settings.prefs["base"] = got[0]
        self.app.settings.save()
        self.refresh()

    def clear(self):
        if confirm(self.win, T("Vider le cache ?"),
                   T("Vos fichiers restent dans Dropbox ; ils seront simplement retéléchargés à "
                     "la prochaine ouverture. Les modifications pas encore envoyées sont gardées."),
                   T("Vider")):
            self.app.clear_cache(self.app.remote)

    def choose_pin(self):
        folder = FolderPicker(self.win, self.app.remote).pick()
        if folder is not None:
            self.add_pin(folder)

    def add_pin(self, folder):
        settings, remote = self.app.settings, self.app.remote
        problem = m.pin_problem(remote, folder, settings)
        if problem:
            message(self.win, T("Impossible de garder ce dossier en local"), problem, Gtk.MessageType.WARNING)
            return
        p = m.new_pin(remote, folder, settings.prefs["base"])
        text = T("« {0} » sera copié en entier sur cet ordinateur et marchera sans Internet. Il reste à "
                 "sa place dans votre dossier Dropbox.", folder)
        if os.path.isdir(p["local"]) and os.listdir(p["local"]):
            text += (T("\n\nCe dossier contient déjà des fichiers : ils seront réunis avec ceux de "
                       "Dropbox. En cas de différence, la version la plus récente l'emporte."))
        if confirm(self.win, T("Garder ce dossier sur cet ordinateur ?"), text, T("Garder en local")):
            settings.pins.append(p)
            settings.save()
            self.app.sync_pin(p)
            self.win.files.refresh_where()

    def force(self, p):
        if confirm(self.win, T("Confirmer les suppressions ?"),
                   T("Les fichiers disparus de « {0} » d'un côté seront aussi supprimés de "
                     "l'autre. Ceux supprimés de Dropbox restent récupérables un certain temps "
                     "sur dropbox.com.",
                     p['folder']), T("Supprimer partout"), True):
            self.app.sync_pin(p, force=True)

    def unpin(self, p):
        d = Gtk.MessageDialog(transient_for=self.win, modal=True, message_type=Gtk.MessageType.QUESTION,
                              text=T("Passer « {0} » en streaming ?", p['folder']),
                              secondary_text=T("Le dossier ne sera plus synchronisé et restera "
                                               "accessible en ligne. Que faire des fichiers déjà "
                                               "sur cet ordinateur ?\n\nIls ne sont supprimés "
                                               "qu'après avoir vérifié que tout est bien dans "
                                               "Dropbox."))
        d.add_button(T("Annuler"), Gtk.ResponseType.CANCEL)
        d.add_button(T("Les garder ici"), Gtk.ResponseType.NO)
        free = d.add_button(T("Libérer la place"), Gtk.ResponseType.YES)
        free.get_style_context().add_class("suggested-action")
        answer = d.run()
        d.destroy()
        if answer in (Gtk.ResponseType.YES, Gtk.ResponseType.NO):
            self.app.unpin(p, answer == Gtk.ResponseType.YES)


class BackupsPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=30)
        self.win, self.app = win, win.app
        head = box(False)
        head.pack_start(label(T("Copies de dossiers"), "titre"), True, True, 0)
        head.pack_end(button(T("Ajouter"), self.add_backup, "list-add-symbolic", "suggested-action"),
                      False, False, 0)
        self.pack_start(head, False, False, 0)
        self.pack_start(label(T("Gardez une copie d'un dossier de cet ordinateur dans Dropbox, "
                                "ou l'inverse. Rien n'est jamais supprimé.")), False, False, 0)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        hint = label(T("Aucune copie pour l'instant. Cliquez sur « Ajouter » pour commencer."),
                     xalign=0.5, margin=40)
        hint.show()
        self.list.set_placeholder(hint)
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroll.add(self.list)
        self.pack_start(scroll, True, True, 0)

    def refresh(self):
        for r in self.list.get_children():
            r.destroy()
        for b in self.app.settings.backups:
            if b["remote"] == self.app.remote:
                self.list.add(self.row(b))
        self.list.show_all()

    def row(self, b):
        there = "Dropbox" + ("/" + b["folder"] if b["folder"] else "")
        ends = (pretty(b["local"]), there) if b["direction"] == "send" else (there, pretty(b["local"]))
        running = self.app.sync_jobs.has(b["id"])
        if running:
            state = T("Copie en cours ou en attente…")
        elif b["error"]:
            state = T("Dernier essai {0} : {1}", when_text(b['last_try']), b['error'])
        elif b["last_ok"]:
            state = T("✓ À jour {0}", when_text(b['last_ok']))
        else:
            state = T("Pas encore copié")
        texts = box(spacing=4, children=[
            label(f"{ends[0]}  →  {ends[1]}", "soustitre"),
            label(dict(FREQUENCIES).get(b["every"], T("Toutes les {0} minutes", b['every']))),
            label(state, "erreur" if b["error"] and not running else None)])
        line = box(False, 6)
        line.get_style_context().add_class("carte")
        line.pack_start(texts, True, True, 0)
        go = button(T("Copier maintenant"), lambda: self.app.run_backup(b))
        go.set_sensitive(not running)
        edit = button("", lambda: self.edit(b), "document-edit-symbolic", tip=T("Modifier"))
        edit.set_sensitive(not running)
        drop = button("", lambda: self.remove_backup(b), "list-remove-symbolic", tip=T("Retirer de la liste"))
        drop.set_sensitive(not running)
        for w in (go, edit, drop):
            w.set_valign(Gtk.Align.CENTER)
            line.pack_start(w, False, False, 0)
        row = Gtk.ListBoxRow(activatable=False)
        row.add(line)
        return row

    def add_backup(self):
        b = BackupDialog(self.win, self.app.remote, self.app.settings).get()
        if b:
            self.app.settings.backups.append(b)
            self.app.settings.save()
            self.app.run_backup(b)

    def edit(self, old):
        new = BackupDialog(self.win, self.app.remote, self.app.settings, old).get()
        if new:
            old.update(new)
            self.app.settings.save()
            self.refresh()

    def remove_backup(self, b):
        if confirm(self.win, T("Retirer cette copie de la liste ?"),
                   T("Vos fichiers restent en place, sur cet ordinateur comme dans Dropbox."),
                   T("Retirer"), True):
            self.app.settings.backups.remove(b)
            self.app.settings.save()
            self.refresh()


# ------------------------------------------------------------------ fenêtre

class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=m.APP_NAME, icon_name="passerelle-dropbox")
        self.app = app
        self.filling = False
        self.set_default_size(900, 620)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.files, self.folder, self.backups = FilesPage(self), FolderPage(self), BackupsPage(self)
        self.stack.add_titled(self.files, "files", T("Mes fichiers"))
        self.stack.add_titled(self.folder, "folder", T("Sur cet ordinateur"))
        self.stack.add_titled(self.backups, "backups", T("Copies"))
        self.stack.connect("notify::visible-child", lambda *_: self.refresh_page())

        self.header = Gtk.HeaderBar(show_close_button=True, title=m.APP_NAME)
        self.switcher = Gtk.StackSwitcher(stack=self.stack)
        self.set_titlebar(self.header)
        self.menu_b = Gtk.MenuButton()
        self.menu_b.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        self.menu_b.set_tooltip_text(T("Menu"))
        self.menu_b.get_accessible().set_name(T("Menu"))
        self.header.pack_end(self.menu_b)
        self.account = Gtk.ComboBoxText(tooltip_text=T("Compte affiché"))
        self.account.connect("changed", self.account_changed)
        self.header.pack_start(self.account)

        self.progress = Gtk.ProgressBar(show_text=False, valign=Gtk.Align.CENTER)
        self.job_label = label(wrap=False, ellipsize=Pango.EllipsizeMode.MIDDLE)
        job_texts = box(spacing=5, children=[self.job_label, self.progress])
        self.job_bar = box(False, 12)
        self.job_bar.get_style_context().add_class("barre")
        self.job_bar.pack_start(job_texts, True, True, 0)
        stop = button(T("Arrêter"), self.app.stop_shown)
        stop.set_valign(Gtk.Align.CENTER)
        self.job_bar.pack_end(stop, False, False, 0)
        self.revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        self.revealer.add(box(spacing=0, children=[Gtk.Separator(), self.job_bar]))

        main = box(spacing=0)
        main.pack_start(self.stack, True, True, 0)
        main.pack_end(self.revealer, False, False, 0)
        self.root = Gtk.Stack()
        self.root.add_named(self.loading(), "loading")
        self.root.add_named(self.welcome(), "welcome")
        self.root.add_named(self.waiting(), "waiting")
        self.root.add_named(main, "main")
        self.add(self.root)
        self.connect("delete-event", self.closing)
        self.root.show_all()
        self.header.show_all()
        self.account.hide()
        self.menu_b.hide()

    @staticmethod
    def center(children):
        b = box(spacing=18, margin=40, children=children)
        b.set_halign(Gtk.Align.CENTER)
        b.set_valign(Gtk.Align.CENTER)
        return b

    def loading(self):
        s = Gtk.Spinner(active=True, width_request=40, height_request=40)
        return self.center([s])

    def welcome(self):
        icon = Gtk.Image.new_from_icon_name("passerelle-dropbox", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(96)
        go = button(T("Connecter mon compte Dropbox"), self.app.login, None, "suggested-action")
        go.set_halign(Gtk.Align.CENTER)
        self.welcome_error = label("", "erreur", xalign=0.5, justify=Gtk.Justification.CENTER,
                                   max_width_chars=56)
        return self.center([
            icon, label(T("Bienvenue"), "titre", xalign=0.5),
            label(T("Votre navigateur va s'ouvrir sur le site de Dropbox. Identifiez-vous, puis "
                    "cliquez sur « Autoriser ». L'application n'a jamais accès à votre mot de "
                    "passe."),
                  xalign=0.5, justify=Gtk.Justification.CENTER, max_width_chars=56),
            go, self.welcome_error, self.language_button()])

    def language_button(self):
        b = Gtk.MenuButton(popup=self.language_menu(), halign=Gtk.Align.CENTER, relief=Gtk.ReliefStyle.NONE)
        b.add(box(False, 6, children=[
            Gtk.Image.new_from_icon_name("preferences-desktop-locale-symbolic", Gtk.IconSize.BUTTON),
            label(langue.available()[langue.CODE], wrap=False)]))
        b.get_accessible().set_name("Language")
        return b

    def waiting(self):
        self.login_url = None
        self.reopen = button(T("Rouvrir la page dans le navigateur"), self.open_login)
        cancel = button(T("Annuler"), self.app.cancel_login)
        buttons = box(False, children=[self.reopen, cancel])
        buttons.set_halign(Gtk.Align.CENTER)
        return self.center([
            Gtk.Spinner(active=True, width_request=40, height_request=40),
            label(T("En attente de votre accord"), "titre", xalign=0.5),
            label(T("Dans votre navigateur, identifiez-vous sur Dropbox puis cliquez sur « "
                    "Autoriser ». Cette fenêtre continuera toute seule."), xalign=0.5,
                  justify=Gtk.Justification.CENTER, max_width_chars=56), buttons])

    def open_login(self):
        if self.login_url:
            try:
                Gio.AppInfo.launch_default_for_uri(self.login_url, None)
            except GLib.Error:
                message(self, T("Aucun navigateur trouvé"),
                        T("Copiez cette adresse dans votre navigateur :\n") + self.login_url)

    def show_view(self, name, error=None):
        self.header.set_custom_title(self.switcher if name == "main" else None)
        self.switcher.show_all()
        self.menu_b.set_visible(name == "main")
        self.account.set_visible(name == "main" and len(self.app.names) > 1)
        self.welcome_error.set_text(error or "")
        self.reopen.set_sensitive(False)
        self.root.set_visible_child_name(name)

    def show_main(self):
        self.filling = True
        self.account.remove_all()
        for n in self.app.names:
            self.account.append(n, n)
        self.account.set_active_id(self.app.remote)
        self.filling = False
        self.menu_b.set_popup(self.menu())
        self.show_view("main")
        self.files.store.clear()
        self.files.load("")
        self.refresh_page()

    def account_changed(self, combo):
        if not self.filling and combo.get_active_id():
            self.app.remote = combo.get_active_id()
            self.show_main()

    def menu(self):
        menu = Gtk.Menu()
        for text, action in ((T("Espace utilisé…"), self.space), (None, None),
                             (T("Ajouter un autre compte…"), self.app.login),
                             (T("Reconnecter ce compte…"), lambda: self.app.login(True)),
                             (T("Déconnecter ce compte…"), self.disconnect_account), (None, None),
                             (T("Voir le journal des erreurs"), self.show_log),
                             (T("À propos"), self.about), (T("Quitter complètement"), self.app.ask_quit)):
            item = Gtk.MenuItem(label=text) if text else Gtk.SeparatorMenuItem()
            if action:
                item.connect("activate", lambda _, a=action: a())
            menu.append(item)
        # « Language » reste lisible pour qui ne comprend pas la langue affichée
        title = T("Langue")
        choose = Gtk.MenuItem(label=title if title == "Language" else f"{title} (Language)")
        choose.set_submenu(self.language_menu())
        menu.insert(choose, 6)
        menu.show_all()
        return menu

    def language_menu(self):
        menu, group = Gtk.Menu(), None
        for code, name in {None: T("Automatique"), **langue.available()}.items():
            item = Gtk.RadioMenuItem(label=name, group=group)
            group = group or item
            item.set_active(self.app.settings.data.get("lang") == code)
            item.connect("toggled", lambda i, c=code: i.get_active() and self.app.set_language(c))
            menu.append(item)
        menu.show_all()
        return menu

    def space(self):
        remote = self.app.remote

        def done(a, error):
            if error:
                message(self, T("Information indisponible"), error, Gtk.MessageType.ERROR)
                return
            used, total = a.get("used"), a.get("total")
            text = T("{0} utilisés", m.size_text(used or 0))
            if total:
                text += T(" sur {0}, soit {1} %", m.size_text(total), round(100 * (used or 0) / total))
            message(self, T("Espace Dropbox"), text + ".")
        in_thread(lambda: m.about(remote), done)

    def disconnect_account(self):
        if confirm(self, T("Déconnecter ce compte ?"),
                   T("Cet ordinateur n'aura plus accès à ce compte et ses synchronisations "
                     "seront arrêtées. Vos fichiers restent en place."), T("Déconnecter"), True):
            self.app.disconnect_account()

    def show_log(self):
        if os.path.exists(m.LOG):
            try:
                Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(m.LOG).get_uri(), None)
            except GLib.Error:
                message(self, T("Journal des erreurs"), T("Le journal se trouve ici :\n") + m.LOG)
        else:
            message(self, T("Aucune erreur enregistrée"))

    def about(self):
        d = Gtk.AboutDialog(transient_for=self, modal=True, program_name=m.APP_NAME, version=m.VERSION,
                            logo_icon_name="passerelle-dropbox", license_type=Gtk.License.MIT_X11,
                            comments=T("Fonctionne grâce à rclone {0}.\nApplication indépendante, "
                                       "sans lien avec Dropbox, Inc.",
                                       m.rclone_version()))
        d.connect("response", lambda d, _: d.destroy())
        d.present()

    def refresh_page(self):
        name = self.stack.get_visible_child_name()
        if self.root.get_visible_child_name() == "main" and name in ("folder", "backups"):
            getattr(self, name).refresh()

    def job_progress(self, jobs, job, stats):
        total, done = stats.get("totalBytes") or 0, stats.get("bytes") or 0
        text = job.title
        if total:
            self.progress.set_fraction(min(done / total, 1))
            text += T(" · {0} sur {1}", m.size_text(done), m.size_text(total))
            if stats.get("speed"):
                text += f" · {m.size_text(stats['speed'])}/s"
        else:
            self.progress.set_fraction(0)
        waiting = len(jobs.pending) - 1
        if waiting > 0:
            text += T(" · {0} en attente", waiting)
        self.job_label.set_text(text)
        self.revealer.set_reveal_child(True)

    def closing(self, *_):
        if self.app.settings.needs_background():
            self.hide()
            if not self.app.settings.data["background_notice"]:
                self.app.settings.data["background_notice"] = True
                self.app.settings.save()
                self.app.notify(T("Passerelle continue en arrière-plan"),
                                T("Pour l'arrêter : rouvrez-la, puis menu « Quitter complètement "
                                  "»."))
        elif self.app.busy():
            self.app.ask_quit()
        else:
            self.app.leave()
        return True


# ------------------------------------------------------------------ icône de la barre

if AppIndicator:
    class Indicator(AppIndicator.Indicator):
        """Sans l'icône de secours de la bibliothèque : elle pouvait faire doublon avec la vraie."""

        def do_fallback(self):
            return Gtk.StatusIcon(visible=False)

        def do_unfallback(self, icon):
            icon.set_visible(False)


class Tray:
    """Icône près de l'horloge : état d'un coup d'œil et accès rapide.

    À l'ouverture de session, le bureau peut n'être prêt à l'afficher qu'après nous. On attend donc
    qu'il s'annonce ; s'il ne le fait pas (vieux bureaux), une icône classique prend le relais."""

    WATCHER = "org.kde.StatusNotifierWatcher"
    PATIENCE = 15                               # secondes

    def __init__(self, app):
        self.app, self.state = app, None
        self.indicator = self.classic = None
        self.menu = Gtk.Menu()
        self.status = Gtk.MenuItem(label="…", sensitive=False)
        self.menu.append(self.status)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.actions = []
        for text, action in ((T("Ouvrir mon dossier Dropbox"), app.open_folder),
                             (T("Afficher la fenêtre"), lambda: app.win.present()),
                             (T("Tout synchroniser maintenant"), app.sync_all),
                             (None, None), (T("Quitter complètement"), app.ask_quit)):
            item = Gtk.MenuItem(label=text) if text else Gtk.SeparatorMenuItem()
            if action:
                item.connect("activate", lambda _, a=action: a())
            self.menu.append(item)
            self.actions.append(item)
        self.menu.show_all()
        if AppIndicator:
            Gio.bus_watch_name(Gio.BusType.SESSION, self.WATCHER, Gio.BusNameWatcherFlags.NONE,
                               lambda *_: self.use_indicator(), None)
            GLib.timeout_add_seconds(self.PATIENCE, self.use_classic)
        else:
            self.use_classic()

    def use_indicator(self):
        if self.classic:
            self.classic.set_visible(False)
            self.classic = None
        if self.indicator:
            return
        self.indicator = Indicator(id="passerelle-dropbox", icon_name="passerelle-dropbox",
                                   category="ApplicationStatus")
        self.indicator.set_title(m.APP_NAME)
        self.indicator.set_menu(self.menu)
        self.indicator.set_secondary_activate_target(self.actions[1])       # clic du milieu
        self.draw()
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)

    def use_classic(self):
        if not self.indicator and not self.classic:
            self.classic = Gtk.StatusIcon(title=m.APP_NAME)
            self.classic.connect("activate", lambda *_: self.app.win.present())
            self.classic.connect("popup-menu", lambda i, b, t: self.menu.popup(
                None, None, Gtk.StatusIcon.position_menu, i, b, t))
            self.draw()
        return False

    def show(self, name, text, connected):
        if self.state != (name, text, connected):
            self.state = name, text, connected
            self.status.set_label(text)
            for item in (self.actions[0], self.actions[2]):
                item.set_sensitive(connected)
            self.draw()

    def draw(self):
        if not self.state:
            return
        name, text, _connected = self.state
        if self.indicator:
            self.indicator.set_icon_full(name, text)
        if self.classic:
            self.classic.set_from_icon_name(name)
            self.classic.set_tooltip_text(text)


# ------------------------------------------------------------------ application

class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win = None
        self.names, self.remote, self.login_proc = [], None, None
        self.mounts, self.mounting, self.retry = {}, set(), {}
        self.leaving = self.restart = False
        self.shown = self.resynced = self.tray = None
        self.linking = False

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.settings = m.Settings()
        # deux files : une synchronisation longue ne bloque pas un envoi demandé à la main
        self.jobs = m.Jobs(lambda j, s: GLib.idle_add(self.on_progress, self.jobs, j, s),
                           lambda *a: GLib.idle_add(self.on_finished, *a))
        self.sync_jobs = m.Jobs(lambda j, s: GLib.idle_add(self.on_progress, self.sync_jobs, j, s),
                                lambda *a: GLib.idle_add(self.on_finished, *a))
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for s in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, s, self.leave)
        self.win = Window(self)
        self.tray = Tray(self)
        self.update_tray()
        self.hold()
        self.reload()
        GLib.timeout_add_seconds(20, self.tick)

    def do_command_line(self, cl):
        if "--background" not in cl.get_arguments():
            self.win.present()
        elif not self.settings.needs_background() and not self.win.get_visible():
            self.leave()
        return 0

    def do_activate(self):
        self.win.present()

    # -- comptes
    def reload(self, prefer=None):
        def done(names, error):
            self.names = names or []
            self.update_tray()
            if not self.names:
                self.remote = None
                self.win.show_view("welcome", error)
                return
            if prefer in self.names:
                self.remote = prefer
            elif self.remote not in self.names:
                self.remote = self.names[0]
            self.win.show_main()
            self.tick()
        in_thread(m.accounts, done)

    def login(self, again=False):
        if self.login_proc:
            return
        name = self.remote if again else None
        self.win.show_view("waiting")

        def got_url(url):
            self.win.login_url = url
            self.win.reopen.set_sensitive(True)

        def done(ok, error, used):
            self.login_proc, self.login_name = None, used
            if ok:
                self.retry.clear()
                self.reload(self.login_name)
                self.win.present()
            elif self.names:
                self.win.show_main()
                if error:
                    message(self.win, T("Connexion impossible"), error, Gtk.MessageType.ERROR)
            else:
                self.win.show_view("welcome", error)
        self.login_proc = m.Login(name, lambda u: GLib.idle_add(got_url, u),
                                  lambda *a: GLib.idle_add(done, *a), again)

    def cancel_login(self):
        if self.login_proc:
            self.login_proc.cancel()

    def disconnect_account(self):
        remote = self.remote
        for key in [x["id"] for x in self.settings.pins + self.settings.backups if x["remote"] == remote]:
            self.sync_jobs.cancel(key)
        mount = self.mounts.pop(remote, None) or m.Mount(
            remote, self.settings.mount(remote)["path"], self.settings)

        def work():
            mount.stop()
            m.call("config", "delete", remote)

        def done(_, error):
            if error:
                message(self.win, T("Déconnexion impossible"), error, Gtk.MessageType.ERROR)
                return
            self.settings.forget(remote)
            self.reload()
        in_thread(work, done)

    # -- dossier en ligne
    def set_mount(self, remote, on, quiet=False):
        conf = self.settings.mount(remote)
        if remote in self.mounting:
            return
        conf["on"] = on
        self.mounting.add(remote)
        mount = self.mounts.setdefault(remote, m.Mount(remote, conf["path"], self.settings))
        mount.path = conf["path"]
        self.win.folder.refresh()

        def done(_, error):
            self.mounting.discard(remote)
            if error:
                self.retry[remote] = time.time() + 60
                if not quiet:
                    conf["on"] = False
                    message(self.win, T("Dossier non disponible"), error, Gtk.MessageType.ERROR)
            self.settings.save()
            self.win.folder.refresh()
        def stop():
            mount.stop()
            mount.show_links()
        in_thread(mount.start if on else stop, done)

    def visible_path(self, p):
        """Le dossier local tel qu'on le voit dans le dossier Dropbox, s'il y est déjà."""
        path = os.path.join(self.settings.mount(p["remote"])["path"], *p["folder"].split("/"))
        return path if os.path.islink(path) else p["local"]

    def update_links(self):
        """Accorde les dossiers Dropbox avec la liste des dossiers locaux, en arrière-plan."""
        todo = [r for r in self.names if r not in self.mounting]
        if self.linking or self.leaving or not todo:
            return
        self.linking = True
        objects = [self.mount_object(r) for r in todo]

        def done(_, error):
            self.linking = False
            if error:
                m.log(error)
            if self.win.stack.get_visible_child_name() == "folder" and error is None:
                self.win.folder.refresh_state()
        in_thread(lambda: [o.update_links() for o in objects], done)

    def mount_task(self, remotes, work, title):
        """Opération qui coupe un instant le streaming."""
        if self.mounting & set(remotes):
            message(self.win, title, T("Une opération est déjà en cours. Réessayez dans un "
                                       "instant."))
            return
        self.mounting.update(remotes)
        self.win.refresh_page()

        def done(_, error):
            self.mounting.difference_update(remotes)
            self.win.refresh_page()
            if error:
                message(self.win, title, error, Gtk.MessageType.WARNING)
        in_thread(work, done)

    def mount_object(self, remote):
        return self.mounts.setdefault(
            remote, m.Mount(remote, self.settings.mount(remote)["path"], self.settings))

    def clear_cache(self, remote):
        self.mount_task([remote], self.mount_object(remote).clear_cache, T("Le cache n'a pas pu être vidé"))

    def apply_prefs(self, new):
        prefs = self.settings.prefs
        restart = any(prefs[k] != new[k] for k in ("cache_max", "min_free", "keep"))
        prefs.update(new)
        self.settings.save()
        self.win.folder.fill()
        active = [r for r in self.names if m.is_mounted(self.settings.mount(r)["path"])]
        if restart and active:
            objects = [self.mount_object(r) for r in active]

            def work():
                try:
                    for o in objects:
                        o.restart()
                except m.RcloneError as e:
                    raise m.RcloneError(T("{0}\n\nLes réglages sont enregistrés ; ils "
                                          "s'appliqueront au prochain démarrage du streaming.",
                                          e)) from None
            self.mount_task(active, work, T("Réglages enregistrés, pas encore actifs"))
        else:
            self.win.refresh_page()
        for p in self.settings.pins:        # la place suffit peut-être désormais
            if p["error"] and not p["blocked"]:
                p["last_try"] = 0
        self.tick()

    def make_room(self, path, need):
        """Appelé depuis le fil de travail, pour libérer de la place avant une synchronisation."""
        if not os.path.isdir(m.CACHE_ROOT) or os.stat(m.CACHE_ROOT).st_dev != os.stat(path).st_dev:
            return
        for remote in list(self.names):
            if need <= 0:
                break
            try:
                need -= self.mount_object(remote).clear_cache(need)
            except (m.RcloneError, OSError) as e:
                m.log(T("cache non vidé : {0}", e))

    # -- dossiers en local
    def sync_pin(self, p, quiet=False, resync=False, force=False):
        if self.sync_jobs.has(p["id"]):
            return
        p["last_try"], p["paused"] = time.time(), False
        first = resync or not p["ready"]
        job = m.Job(T("Synchronisation de « {0} »", p['folder']),
                    m.pin_args(p, self.settings.prefs["base"], first, force), key=p["id"],
                    before=lambda: m.prepare_pin(p, self.settings, self.make_room),
                    guard=(self.settings.prefs["base"], self.settings.reserve()))
        job.finished = lambda ok, error: self.pin_done(p, job, ok, error)
        job.quiet = quiet
        self.sync_jobs.add(job)
        self.win.refresh_page()

    def pin_done(self, p, job, ok, error):
        if p not in self.settings.pins:
            return
        previous = p["error"]
        if ok:
            p.update(ready=True, linked=True, last_ok=time.time(), error=None, blocked=None)
        elif job.cancelled:
            pass
        else:
            p["error"], p["blocked"] = error, m.pin_blocked(job.raw)
            if m.pin_needs_resync(job.raw):
                p["ready"] = False
                if self.resynced != p["id"]:     # une seule relance immédiate
                    self.resynced = p["id"]
                    p["error"] = None
                    self.sync_pin(p, quiet=job.quiet)
        if ok:
            self.resynced = None
            self.win.files.refresh_where()
            self.update_links()
        self.settings.save()
        self.win.refresh_page()
        if p["error"] and p["error"] != previous:
            self.notify(T("« {0} » n'est plus synchronisé", p['folder']), p["error"])

    def pause_pin(self, p, paused):
        p["paused"] = paused
        self.settings.save()
        if paused:
            self.sync_jobs.cancel(p["id"])
            self.win.refresh_page()
        else:
            self.sync_pin(p)

    def unpin(self, p, delete):
        def forget():
            self.settings.data["pins"] = [q for q in self.settings.pins if q["id"] != p["id"]]
            self.settings.save()
            self.win.files.refresh_where()
            self.win.refresh_page()
            self.update_links()
        if not delete:
            forget()
            return
        args, before, after = m.unpin_job(p, self.settings.prefs["base"])
        job = m.Job(T("Vérification de « {0} » avant de libérer la place", p['folder']), args,
                    key=p["id"], before=before, after=after)
        job.quiet = False

        def finished(ok, error):
            if ok:
                forget()
            else:
                self.win.refresh_page()
                if error:
                    message(self.win, T("La copie locale est conservée"), error, Gtk.MessageType.WARNING)
        job.finished = finished
        self.sync_jobs.add(job)
        self.win.refresh_page()

    # -- icône de la barre
    def update_tray(self):
        if not self.tray:
            return
        names = [p["folder"] for p in self.settings.pins if p["error"]]
        names += [os.path.basename(b["local"]) for b in self.settings.backups if b["error"]]
        job = self.jobs.current or self.sync_jobs.current
        if not self.names:
            state = "passerelle-dropbox", T("Aucun compte connecté")
        elif job:
            state = "passerelle-dropbox-sync", job.title
        elif names:
            state = "passerelle-dropbox-alerte", T("À vérifier : {0}", ", ".join(names))
        else:
            state = "passerelle-dropbox", T("Tout est à jour")
        self.tray.show(*state, bool(self.names))

    def open_folder(self):
        conf = self.settings.mount(self.remote)
        if m.is_mounted(conf["path"]) or os.path.isdir(conf["path"]) and os.listdir(conf["path"]):
            self.win.folder.open_path(conf["path"])
        else:                                   # rien à montrer : proposer de l'activer
            self.win.stack.set_visible_child_name("folder")
            self.win.present()

    def sync_all(self):
        for p in self.settings.pins:
            if p["remote"] in self.names and not p["paused"] and not p["blocked"]:
                self.sync_pin(p)
        for b in self.settings.backups:
            if b["remote"] in self.names and b["every"]:
                self.run_backup(b, quiet=True)
        self.win.files.load()

    # -- tâches de fond
    def tick(self):
        now = time.time()
        for remote in self.names:
            conf = self.settings.mount(remote)
            mount = self.mounts.get(remote)
            if (conf["on"] and remote not in self.mounting and now >= self.retry.get(remote, 0)
                    and not (mount and mount.alive())):
                self.set_mount(remote, True, quiet=True)
        for b in self.settings.backups:
            if b["remote"] in self.names and m.is_due(b, now) and not self.sync_jobs.has(b["id"]):
                self.run_backup(b, quiet=True)
        for p in self.settings.pins:
            if (p["remote"] in self.names and not p["paused"] and not p["blocked"]
                    and not self.sync_jobs.has(p["id"])
                    and m.is_due({**p, "every": self.settings.prefs["every"]}, now)):
                self.sync_pin(p, quiet=True)
        self.update_links()
        self.update_tray()
        return True

    def run_backup(self, b, quiet=False):
        if self.sync_jobs.has(b["id"]):
            return
        b["last_try"] = time.time()
        problem = m.backup_problem(b, self.settings)
        if problem:
            self.backup_done(b, False, problem, quiet)
            return
        name = os.path.basename(b["local"]) or b["local"]
        job = m.Job(T("Copie de « {0} »", name), m.backup_args(b), key=b["id"],
                    guard=(b["local"], self.settings.reserve()) if b["direction"] == "receive" else None)
        job.finished = lambda ok, error: self.backup_done(b, ok, error, quiet)
        job.quiet = quiet
        self.sync_jobs.add(job)
        self.win.refresh_page()

    def backup_done(self, b, ok, error, quiet):
        previous = b["error"]
        b["error"] = None if ok else error or T("Copie arrêtée.")
        if ok:
            b["last_ok"] = time.time()
        self.settings.save()
        self.win.refresh_page()
        if error and not ok:
            if not quiet:
                message(self.win, T("La copie n'a pas pu se terminer"), error, Gtk.MessageType.ERROR)
            elif not previous:          # une seule alerte par panne
                self.notify(T("Une copie a échoué"), error)

    def on_progress(self, jobs, job, stats):
        hidden = jobs is self.sync_jobs and (self.jobs.busy() or (job.quiet and not stats.get("totalBytes")))
        if job is jobs.current and not hidden:
            self.shown = jobs
            self.win.job_progress(jobs, job, stats)
        self.update_tray()
        return False

    def busy(self):
        return self.jobs.busy() or self.sync_jobs.busy()

    def stop_shown(self):
        current = self.shown.current if self.shown else None
        if self.shown is self.sync_jobs and current:
            for p in self.settings.pins:
                if p["id"] == current.key:      # sinon elle repartirait toute seule
                    p["paused"] = True
        if self.shown:
            self.shown.cancel_all()

    def on_finished(self, job, ok, error, stats):
        if not self.busy() or self.shown and not self.shown.busy():
            self.win.revealer.set_reveal_child(False)
        if job.key:
            job.finished(ok, error)
        else:
            if error:
                message(self.win, job.title, error, Gtk.MessageType.ERROR)
            if job.done:
                job.done(ok, stats)
            if ok and not self.win.is_active():
                self.notify(T("Terminé"), job.title)
        self.update_tray()
        return False

    def notify(self, title, text):
        n = Gio.Notification.new(title)
        n.set_body(text)
        n.set_icon(Gio.ThemedIcon.new("passerelle-dropbox"))
        self.send_notification(None, n)

    def set_language(self, code):
        if self.busy() and not confirm(
                self.win, T("Changer de langue ?"),
                T("L'application va redémarrer. Un transfert en cours sera interrompu."), T("Redémarrer")):
            return
        self.settings.data["lang"] = code
        self.settings.save()
        self.restart = True
        self.leave()

    # -- arrêt
    def ask_quit(self):
        busy, back = self.busy(), self.settings.needs_background()
        text = T("Le transfert en cours sera interrompu. ") if busy else ""
        if back:
            text += (T("Le streaming, les dossiers locaux et les copies automatiques s'arrêtent "
                       "jusqu'à la prochaine ouverture de l'application ou de votre session."))
        if not (busy or back) or confirm(self.win, T("Quitter complètement ?"), text, T("Quitter"), busy):
            self.leave()

    def leave(self):
        if self.leaving:
            return False
        self.leaving = True
        self.win.hide()
        self.jobs.cancel_all()
        self.sync_jobs.cancel_all()
        self.cancel_login()

        def work():
            end = time.time() + 10          # laisse rclone finir proprement
            while self.sync_jobs.busy() and time.time() < end:
                time.sleep(0.1)
            for mount in list(self.mounts.values()):
                mount.stop()
                mount.show_links()      # les dossiers locaux restent accessibles
        in_thread(work, lambda *_: self.quit())
        return False


def main():
    Gdk.set_program_class(APP_ID)
    GLib.set_application_name(m.APP_NAME)
    app = App()
    status = app.run(sys.argv)
    if app.restart:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
    return status


if __name__ == "__main__":
    sys.exit(main())
