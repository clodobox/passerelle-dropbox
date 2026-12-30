"""Partie sans interface : appels à rclone, réglages, file d'attente."""
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from hashlib import sha1

from langue import CONFIG_DIR, DECIMAL, SETTINGS, T

APP_ID = "io.github.passerelle.Dropbox"
APP_NAME = T("Passerelle pour Dropbox")
VERSION = "1.4.0"
BUNDLED = "/usr/lib/passerelle-dropbox/rclone"
REMOTE_TYPES = ("dropbox",)

_home = os.path.expanduser("~")
AUTOSTART = os.path.join(os.path.dirname(CONFIG_DIR), "autostart", "passerelle-dropbox.desktop")
LOG = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(_home, ".cache"),
                   "passerelle-dropbox", "journal.txt")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(_home, ".local", "share"),
                        "passerelle-dropbox")
CACHE_ROOT = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(_home, ".cache"), "rclone")
GO = 1_000_000_000
PREFS = {"cache_max": 10, "keep": 168, "min_free": 5, "policy": "free", "every": 15,
         "base": os.path.join(DATA_DIR, "local")}


# ---------------------------------------------------------------- rclone

def _version(path):
    try:
        out = subprocess.run([path, "version"], capture_output=True, text=True, timeout=20).stdout
        m = re.search(r"v(\d+)\.(\d+)(?:\.(\d+))?", out)
        return tuple(int(x or 0) for x in m.groups()) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


_rclone = None


def rclone():
    """Le rclone le plus récent entre celui fourni et celui du système."""
    global _rclone
    if _rclone is None:
        found = [(v, p == BUNDLED, p) for p in {BUNDLED, shutil.which("rclone")} - {None}
                 if (v := _version(p))]
        if not found:
            raise RcloneError(T("Le programme rclone est introuvable. Réinstallez l'application."))
        best = max(found)
        _rclone = (best[2], ".".join(map(str, best[0])))
    return _rclone[0]


def rclone_version():
    rclone()
    return _rclone[1]


class RcloneError(Exception):
    pass


class SpaceError(RcloneError):
    """Place insuffisante sur le disque."""


FRIENDLY = (
    (r"no such host|dial tcp|network is unreachable|connection refused|i/o timeout|TLS handshake timeout",
     T("Impossible de joindre Dropbox. Vérifiez votre connexion Internet.")),
    (r"invalid_access_token|expired_access_token|invalid_grant|empty token|couldn't fetch token|token expired",
     T("La connexion à Dropbox a expiré. Utilisez « Reconnecter ce compte » dans le menu en haut "
       "à droite.")),
    (r"insufficient_space|insufficient_quota", T("Votre Dropbox est plein.")),
    (r"prior lock file found", T("La synchronisation précédente a été coupée. Elle reprendra "
                                 "d'elle-même dans quelques minutes.")),
    (r"too many deletes", T("Plus de la moitié des fichiers ont disparu d'un côté. Par prudence, "
                            "rien n'a été supprimé de l'autre côté : à vous de choisir.")),
    (r"empty current Path", T("Le dossier s'est vidé d'un côté. Par prudence, rien n'a été "
                              "supprimé de l'autre côté.")),
    (r"\d+ differences found", T("Certains fichiers locaux ne sont pas identiques dans Dropbox. "
                                 "La copie locale est conservée.")),
    (r"no space left on device|file too big for remaining disk space",
     T("Le disque de cet ordinateur est plein.")),
    (r"too_many_requests|too_many_write_operations", T("Dropbox demande de ralentir. Réessayez "
                                                       "dans quelques minutes.")),
    (r"permission denied", T("Accès refusé à un fichier ou un dossier de cet ordinateur.")),
    (r"unable to decrypt|password.*config|config.*password",
     T("La configuration rclone de cet ordinateur est protégée par un mot de passe, que cette "
       "application ne gère pas.")),
    (r"fusermount|fuse: device|/dev/fuse", T("Le dossier n'a pas pu être créé : le composant « "
                                             "fuse3 » est absent ou bloqué.")),
    (r"directory not found|not_found|object not found", T("Ce fichier ou ce dossier n'existe plus.")),
)


def friendly(text):
    for pattern, message in FRIENDLY:
        if re.search(pattern, text, re.I):
            return message
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    lines = [l for l in text.strip().splitlines() if l.strip() and "Bisync aborted" not in l]
    last = re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (?:[A-Z]+ *: )?", "", lines[-1]) if lines else ""
    return T("L'opération a échoué.") + (f"\n\n{last[:400]}" if last else "")


def log(text):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 1_000_000:
            os.replace(LOG, LOG + ".ancien")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
    except OSError:
        pass


def command(*args):
    return [rclone(), "--ask-password=false", *args]


def call(*args, timeout=180):
    try:
        p = subprocess.run(command(*args), capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RcloneError(T("Dropbox ne répond pas. Réessayez dans un instant.")) from None
    if p.returncode:
        log(T("échec de « {0} » : {1}", args[0], p.stderr))
        raise RcloneError(friendly(p.stderr))
    return p.stdout


def accounts():
    """Noms des comptes Dropbox réellement connectés."""
    data = json.loads(call("config", "dump") or "{}")
    return sorted(n for n, c in data.items() if c.get("type") in REMOTE_TYPES
                  and (c.get("token") or c["type"] != "dropbox"))


def all_remotes():
    return set(json.loads(call("config", "dump") or "{}"))


def join(folder, name):
    return f"{folder}/{name}" if folder else name


def listing(remote, folder, dirs_only=False):
    args = ["lsjson", f"{remote}:{folder}"] + (["--dirs-only"] if dirs_only else [])
    items = json.loads(call(*args) or "[]")
    return sorted(items, key=lambda i: (not i["IsDir"], i["Name"].casefold()))


def about(remote):
    return json.loads(call("about", f"{remote}:", "--json"))


class Login:
    """Connexion à Dropbox : rclone ouvre le navigateur et attend l'accord."""

    def __init__(self, name, on_url, on_done, reconnect=False):
        self.name, self.on_url, self.on_done, self.reconnect = name, on_url, on_done, reconnect
        self.cancelled = False
        self.proc = None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        out = ""
        try:
            if not self.name:
                taken = all_remotes()
                self.name = next(n for n in ["Dropbox", *(f"Dropbox {i}" for i in range(2, 999))]
                                 if n not in taken)
            args = (["config", "reconnect", f"{self.name}:", "--auto-confirm"] if self.reconnect
                    else ["config", "create", self.name, "dropbox"])
            self.proc = subprocess.Popen(command(*args), stdout=subprocess.PIPE, text=True,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            if self.cancelled:
                self.proc.terminate()
            for line in self.proc.stdout:
                m = re.search(r"http://127\.0\.0\.1:\d+/auth\?state=\S+", line)
                if m:
                    self.on_url(m.group(0))
                elif "token" not in line:      # ne jamais journaliser le jeton
                    out += line
            code = self.proc.wait()
            ok = code == 0 and self.name in accounts()
            error = None
            if not ok:
                log(T("connexion : ") + out)
                error = (T("La connexion est bloquée car une autre connexion est déjà en cours. "
                           "Fermez les autres fenêtres rclone puis réessayez.")
                         if "address already in use" in out else
                         T("La connexion n'a pas été autorisée dans le navigateur."))
        except (RcloneError, OSError) as e:
            ok, error = False, str(e)
        if not ok and not self.reconnect and self.proc:
            try:
                call("config", "delete", self.name)
            except RcloneError:
                pass
        self.on_done(ok and not self.cancelled, None if self.cancelled else error, self.name)

    def cancel(self):
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


# ---------------------------------------------------------------- transferts

class Job:
    def __init__(self, title, args, done=None, key=None, before=None, after=None, guard=None):
        self.title, self.args, self.done, self.key = title, args, done, key
        self.before = before        # préparation, exécutée dans le fil de travail
        self.after = after          # suite, seulement si tout a réussi
        self.guard = guard          # (dossier, octets à garder libres) : arrêt si on passe dessous
        self.raw = ""
        self.space = False
        self.cancelled = False
        self.proc = None

    def stop(self):
        """bisync finirait d'abord ses fichiers en cours (jusqu'à une minute) : on le coupe net,
        il sait reprendre (voir clean_locks). Les autres commandes s'arrêtent proprement."""
        if self.proc and self.proc.poll() is None:
            if self.args[0] == "bisync":
                self.proc.kill()
            else:
                self.proc.terminate()


class Jobs:
    """Une seule opération à la fois, dans l'ordre demandé.

    notify(job, stats) pendant le travail, finish(job, ok, erreur, stats) à la fin ;
    les deux sont appelés depuis le fil de travail."""

    def __init__(self, notify, finish):
        self.notify, self.finish = notify, finish
        self.q = queue.Queue()
        self.current = None
        self.pending = []
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, job):
        with self.lock:
            self.pending.append(job)
        self.q.put(job)

    def busy(self):
        with self.lock:
            return bool(self.pending)

    def has(self, key):
        with self.lock:
            return any(j.key == key for j in self.pending)

    def cancel(self, key):
        self.cancel_all(lambda j: j.key == key)

    def cancel_all(self, wanted=lambda j: True):
        with self.lock:
            jobs = [j for j in self.pending if wanted(j)]
        for j in jobs:
            j.cancelled = True
            j.stop()

    def _loop(self):
        while True:
            job = self.q.get()
            stats, errors, ok, message = {}, [], False, None
            if not job.cancelled:
                self.current = job
                self.notify(job, {})
                try:
                    ok, stats, errors = self._run(job)
                    if ok and job.after:
                        job.after()
                    if not ok:
                        job.raw = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(errors))
                        log(f"{job.title} : {job.raw}")
                        job.space = job.space or bool(re.search(NO_SPACE, job.raw, re.I))
                        message = SPACE_MESSAGE if job.space else friendly(job.raw)
                except SpaceError as e:
                    ok, message, job.space = False, str(e), True
                except (RcloneError, OSError) as e:
                    ok, message = False, str(e)
                    job.raw = job.raw or getattr(e, "raw", "")
            self.current = None
            with self.lock:
                self.pending.remove(job)
            if job.cancelled:
                ok, message = False, None
            self.finish(job, ok, message, stats)

    def _run(self, job):
        if job.before:
            job.before()
        at_start = free_space(job.guard[0]) if job.guard else 0     # avant que rclone n'écrive
        job.proc = subprocess.Popen(
            command(*job.args, "--use-json-log", "--stats", "500ms", "--stats-log-level", "NOTICE"),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
            stdin=subprocess.DEVNULL)
        if job.cancelled:
            job.stop()
        stats, errors = {}, []
        for line in job.proc.stderr:
            try:
                entry = json.loads(line)
            except ValueError:
                errors.append(line)
                continue
            if isinstance(entry.get("stats"), dict):
                stats = entry["stats"]
                if job.guard and not job.space:
                    # n'arrête que ce qui consomme de la place, pas un envoi ou une suppression
                    free = free_space(job.guard[0])
                    if free < job.guard[1] and free < at_start - 5_000_000:
                        job.space = True
                        job.stop()
                self.notify(job, stats)
            elif entry.get("level") in ("error", "critical", "fatal"):
                errors.append(f"{entry.get('object', '')} {entry.get('msg', '')}".strip())
            errors = errors[-50:]
        code = job.proc.wait()
        if job.args[0] == "bisync" and (job.space or job.cancelled):
            clean_partials(job.args[2])     # rclone, coupé net, n'a pas pu le faire
        return code == 0 and not job.space, stats, errors


NO_SPACE = r"no space left|file too big for remaining disk space|not enough (?:free |disk )?space"
SPACE_MESSAGE = (T("Pas assez de place sur le disque : la copie s'est arrêtée pour garder "
                   "l'espace libre que vous avez choisi. Elle reprendra quand il y aura de la "
                   "place."))


def free_space(path):
    """Octets libres sur le disque où se trouve (ou se trouvera) path."""
    while not os.path.exists(path):
        path = os.path.dirname(path) or "/"
    return shutil.disk_usage(path).free


# ---------------------------------------------------------------- réglages

class Settings:
    def __init__(self):
        self.data = {"mounts": {}, "backups": [], "pins": [], "prefs": {}, "lang": None,
                     "background_notice": False}
        try:
            with open(SETTINGS, encoding="utf-8") as f:
                self.data.update(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log(T("réglages illisibles, copie gardée : {0}", e))
            try:
                os.replace(SETTINGS, SETTINGS + ".abime")
            except OSError:
                pass

        self.data["prefs"] = {**PREFS, **self.data["prefs"]}
        self._single_folder()

    def _single_folder(self):
        """Jusqu'à la version 1.3, il y avait deux dossiers, « en ligne » et « hors ligne ».
        Tout tient désormais dans un seul : on déplace ce qui vient des anciens."""
        base, new = self.prefs["base"], PREFS["base"]
        if base in [os.path.join(_home, n) for n in ("Dropbox hors ligne", "Dropbox offline")]:
            try:
                if os.path.isdir(base) and not os.path.exists(new):
                    os.makedirs(os.path.dirname(new), exist_ok=True)
                    os.rename(base, new)
                if not os.path.exists(base):
                    for p in self.pins:
                        # « ready » à faux : la prochaine synchronisation réunit les deux côtés
                        p["local"], p["ready"] = os.path.join(new, *p["folder"].split("/")), False
                        p.setdefault("linked", True)
                    self.prefs["base"] = new
            except OSError as e:
                log(T("déplacement impossible : {0}", e))
        for remote, conf in self.data["mounts"].items():
            old = [os.path.join(_home, n + mount_suffix(remote))
                   for n in ("Dropbox en ligne", "Dropbox online")]
            wanted = default_mount(remote)
            if conf["path"] in old and wanted not in old and not is_mounted(conf["path"]):
                try:
                    if os.path.isdir(conf["path"]):
                        os.rmdir(conf["path"])          # échoue s'il contient quelque chose
                    conf["path"] = wanted
                except OSError:
                    pass
        for p in self.pins:
            p.setdefault("linked", p["ready"])

    def links(self, remote):
        """{dossier Dropbox: copie locale} à montrer dans le dossier Dropbox."""
        return {p["folder"]: p["local"] for p in self.pins
                if p["remote"] == remote and p["linked"] and os.path.isdir(p["local"])}

    @property
    def prefs(self):
        return self.data["prefs"]

    @property
    def pins(self):
        return self.data["pins"]

    def reserve(self):
        return self.prefs["min_free"] * GO

    def pin_for(self, remote, folder):
        """Le dossier local qui couvre ce dossier Dropbox, s'il y en a un."""
        for p in self.pins:
            if p["remote"] == remote and (folder == p["folder"] or folder.startswith(p["folder"] + "/")):
                return p
        return None

    @property
    def backups(self):
        return self.data["backups"]

    def mount(self, remote):
        return self.data["mounts"].setdefault(remote, {"on": False, "path": default_mount(remote)})

    def needs_background(self):
        return (any(m["on"] for m in self.data["mounts"].values())
                or any(b["every"] for b in self.backups) or bool(self.pins))

    def save(self):
        os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
        tmp = SETTINGS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS)
        if self.needs_background():
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            with open(AUTOSTART, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\n"
                        f"Name={APP_NAME}\nExec=passerelle-dropbox --background\n"
                        "TryExec=passerelle-dropbox\nIcon=passerelle-dropbox\nTerminal=false\n")
        elif os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)

    def forget(self, remote):
        self.data["mounts"].pop(remote, None)
        self.data["backups"] = [b for b in self.backups if b["remote"] != remote]
        self.data["pins"] = [p for p in self.pins if p["remote"] != remote]
        self.save()


def mount_suffix(remote):
    return "" if remote == "Dropbox" else " " + re.sub(r"[^\w -]", "_", remote)


def default_mount(remote):
    """~/Dropbox, sauf s'il sert déjà (à l'application officielle, par exemple)."""
    path = os.path.join(_home, "Dropbox" + mount_suffix(remote))
    try:
        if not os.path.lexists(path) or is_mounted(path) or not os.listdir(path):
            return path
    except OSError:
        pass
    return os.path.join(_home, T("Dropbox en ligne") + mount_suffix(remote))


def overlaps(a, b):
    a, b = os.path.abspath(a), os.path.abspath(b)
    return a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/")


def inside(a, b):
    a, b = os.path.abspath(a), os.path.abspath(b)
    return a == b or a.startswith(b.rstrip("/") + "/")


# ---------------------------------------------------------------- dossiers toujours en local

PARTIAL = re.compile(r"\.[0-9a-f]{8}\.partial$")
SYNC = ["--create-empty-src-dirs", "--resilient", "--recover", "--max-lock", "2m",
        "--conflict-resolve", "newer", "--conflict-loser", "num", "--conflict-suffix", T("conflit"),
        "--max-delete", "50", "--skip-links", "--exclude", "*.????????.partial"]


def new_pin(remote, folder, base):
    return {"id": uuid.uuid4().hex, "remote": remote, "folder": folder,
            "local": os.path.join(base, *folder.split("/")), "ready": False, "linked": False, "paused": False,
            "last_try": 0, "last_ok": 0, "error": None, "blocked": None}


def pin_problem(remote, folder, settings):
    """Pourquoi ce dossier ne peut pas être gardé en local, ou None."""
    if not folder:
        return T("Choisissez un dossier de votre Dropbox, pas Dropbox en entier.")
    for p in settings.pins:
        if p["remote"] == remote and overlaps("/" + folder, "/" + p["folder"]):
            return T("« {0} » est déjà gardé sur cet ordinateur.", p['folder'])
    target = new_pin(remote, folder, settings.prefs["base"])["local"]
    if any(overlaps(target, p["local"]) for p in settings.pins):
        return T("Un dossier du même nom, venant d'un autre compte, est déjà gardé sur cet "
                 "ordinateur.")
    if any(overlaps(target, m["path"]) for m in settings.data["mounts"].values()):
        return T("L'emplacement des dossiers locaux et celui du streaming se chevauchent. "
                 "Changez l'un des deux.")
    return None


def pin_args(p, base, resync=False, force=False):
    args = ["bisync", f"{p['remote']}:{p['folder']}", p["local"],
            "--workdir", os.path.join(DATA_DIR, "synchro"), *SYNC]
    if resync:
        # Première fois ou récupération : réunit les deux côtés, ne supprime rien. La version
        # locale plus ancienne d'un fichier est mise de côté au lieu d'être écrasée.
        args += ["--resync", "--resync-mode", "newer", "--backup-dir2",
                 os.path.join(base, T("Versions remplacées"), *p["folder"].split("/"))]
    return args + (["--force"] if force else [])


def pin_blocked(raw):
    """Situation où l'utilisateur doit trancher : 'deletes', 'empty', ou None."""
    if "too many deletes" in raw:
        return "deletes"
    if re.search(r"empty current Path\d listing", raw, re.I):
        return "empty"
    return None


def pin_needs_resync(raw):
    return bool(re.search(r"empty prior Path\d listing|cannot find prior", raw, re.I))


def clean_locks():
    """Retire les verrous laissés par une synchronisation coupée net (rclone sait reprendre ensuite)."""
    folder = os.path.join(DATA_DIR, "synchro")
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        if name.endswith(".lck"):
            full = os.path.join(folder, name)
            try:
                with open(full, encoding="utf-8") as f:
                    pid = int(json.load(f)["PID"])
                if not os.path.exists(f"/proc/{pid}"):
                    os.remove(full)
            except (OSError, ValueError, KeyError, TypeError):
                pass                        # rclone l'ignorera de lui-même après 2 minutes


def clean_partials(local):
    """Retire les morceaux de téléchargements coupés ; rend la taille de ce qui reste."""
    size = 0
    for folder, _dirs, files in os.walk(local):
        for name in files:
            full = os.path.join(folder, name)
            try:
                if PARTIAL.search(name):
                    os.remove(full)
                else:
                    size += os.lstat(full).st_size
            except OSError:
                pass
    return size


def prepare_pin(p, settings, make_room):
    """Avant une synchronisation : dossier présent, restes nettoyés, place suffisante."""
    if p["ready"] and not os.path.isdir(p["local"]):
        raise RcloneError(T("Le dossier « {0} » est introuvable. Le disque est-il bien branché ?",
                             p["local"]))
    os.makedirs(p["local"], exist_ok=True)
    clean_locks()
    have = clean_partials(p["local"])
    need = 0
    if not p["ready"]:
        total = json.loads(call("size", f"{p['remote']}:{p['folder']}", "--json", timeout=1800))["bytes"]
        need = max(0, total - have)
    missing = settings.reserve() + need - free_space(p["local"])
    if missing > 0 and settings.prefs["policy"] == "free":
        make_room(p["local"], missing)
        missing = settings.reserve() + need - free_space(p["local"])
    if missing > 0 and not p["ready"]:
        what = T("Ce dossier demande encore {0}. ", size_text(need)) if need else ""
        raise SpaceError(T("Pas assez de place sur le disque. {0}Libérez {1}, ou repassez ce "
                           "dossier en streaming.",
                           what, size_text(missing)))


def size_text(n):
    if n is None or n < 0:
        return ""
    units = [T("octets"), T("Ko"), T("Mo"), T("Go"), T("To")]
    while n >= 1000 and len(units) > 1:
        n /= 1000
        del units[0]
    digits = 0 if units[0] == T("octets") or n >= 100 else 1
    return f"{n:.{digits}f} ".replace(".", DECIMAL) + T(units[0])


def unpin_job(p, base):
    """Tâche qui supprime la copie locale, seulement si tout se trouve bien dans Dropbox."""
    started = [0.0]
    there = f"{p['remote']}:{p['folder']}"
    refuse = T("La copie locale est conservée : ")

    def scan():
        for folder, dirs, files in os.walk(p["local"]):
            for name in dirs + files:
                full = os.path.join(folder, name)
                if os.path.islink(full):
                    raise RcloneError(refuse + T("elle contient des raccourcis (liens) que "
                                                 "Dropbox ne gère pas."))
                if PARTIAL.search(name):
                    os.remove(full)
                elif os.lstat(full).st_mtime > started[0] > 0 and name in files:
                    raise RcloneError(refuse + T("un fichier vient d'être modifié. Réessayez."))

    def before():
        if not os.path.isdir(p["local"]):
            raise RcloneError(T("Le dossier local est introuvable. Le disque est-il bien branché "
                                "?"))
        scan()
        # dernier échange avec Dropbox avant de comparer
        if any(files for _f, _d, files in os.walk(p["local"])):
            if p["ready"]:
                call(*pin_args(p, base), timeout=86400)
            else:
                call("copy", p["local"], there, "--update", "--create-empty-src-dirs", timeout=86400)
        started[0] = time.time()

    def after():
        scan()
        shutil.rmtree(p["local"])
        parent = os.path.dirname(p["local"])
        while inside(parent, base) and parent != base and not os.listdir(parent):
            os.rmdir(parent)
            parent = os.path.dirname(parent)

    return ["check", p["local"], there, "--one-way"], before, after


# ---------------------------------------------------------------- cache du streaming

def union_name(remote):
    return "PASSERELLE_" + sha1(remote.encode()).hexdigest()[:10].upper()


def cache_names(remote):
    """Un compte a un cache sous son nom, ou sous celui de l'assemblage avec les dossiers locaux."""
    try:
        found = os.listdir(os.path.join(CACHE_ROOT, "vfs"))
    except OSError:
        return []
    return [n for n in found if n == remote or n.startswith(union_name(remote))]


def cache_files(remote):
    """(dernier accès, octets sur disque, en attente d'envoi, fichier, fiche)"""
    return [f for name in cache_names(remote) for f in _cache_files(name)]


def _cache_files(name):
    data, meta = os.path.join(CACHE_ROOT, "vfs", name), os.path.join(CACHE_ROOT, "vfsMeta", name)
    found = []
    for folder, _dirs, files in os.walk(data):
        for f in files:
            full = os.path.join(folder, f)
            card = os.path.join(meta, os.path.relpath(full, data))
            try:
                size = os.lstat(full).st_blocks * 512
            except OSError:
                continue
            try:
                with open(card, encoding="utf-8") as c:
                    info = json.load(c)
                found.append((info.get("ATime", ""), size, bool(info.get("Dirty", True)), full, card))
            except (OSError, ValueError):
                found.append(("", size, True, full, card))   # doute : on n'y touche pas
    return found


def cache_usage(remote):
    files = cache_files(remote)
    return sum(f[1] for f in files), sum(1 for f in files if f[2])


# ---------------------------------------------------------------- sauvegardes

def new_backup(remote, direction, local, folder, every):
    return {"id": uuid.uuid4().hex, "remote": remote, "direction": direction, "local": local,
            "folder": folder, "every": every, "last_try": 0, "last_ok": 0, "error": None}


def backup_args(b):
    there = f"{b['remote']}:{b['folder']}"
    pair = [b["local"], there] if b["direction"] == "send" else [there, b["local"]]
    # copy : ne supprime jamais rien ; --update : n'écrase jamais un fichier plus récent
    return ["copy", *pair, "--update", "--create-empty-src-dirs", "--skip-links"]


def backup_problem(b, settings):
    if not os.path.isdir(b["local"]):
        return T("Le dossier « {0} » est introuvable. Le disque est-il bien branché ?", b['local'])
    for m in settings.data["mounts"].values():
        if overlaps(b["local"], m["path"]) and (m["on"] or is_mounted(m["path"])):
            return (T("Ce dossier contient, ou se trouve dans, votre dossier Dropbox. "
                      "Choisissez un autre dossier pour éviter que Dropbox se copie dans "
                      "lui-même."))
    for p in settings.pins:
        if inside(b["local"], p["local"]):
            return T("Ce dossier est déjà synchronisé avec Dropbox (« toujours sur cet "
                     "ordinateur »).")
        if (inside(p["local"], b["local"]) and b.get("remote") == p["remote"]
                and overlaps("/" + (b.get("folder") or ""), "/" + p["folder"])):
            return (T("Cette copie finirait par se copier elle-même. Choisissez un autre dossier "
                      "sur cet ordinateur ou dans Dropbox."))
    return None


def is_due(b, now):
    if not b["every"]:
        return False
    wait = b["every"] * 60
    if b["error"]:
        wait = min(wait, 600)
    return now - b["last_try"] >= wait or b["last_try"] > now


# ---------------------------------------------------------------- dossier en ligne

def _mount_entry(path):
    path = os.path.abspath(path)
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="surrogateescape") as f:
            for line in f:
                part = line.split()
                where = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), part[1])
                if where == path:
                    return part
    except OSError:
        pass
    return None


def is_mounted(path):
    return _mount_entry(path) is not None


def fusermount(path):
    for tool in ("fusermount3", "fusermount"):
        if shutil.which(tool):
            return subprocess.run([tool, "-uz", path], capture_output=True).returncode == 0
    return False


def clear_links(path, base):
    """Retire d'un dossier Dropbox arrêté les raccourcis posés par show_links."""
    if not os.path.isdir(path) or is_mounted(path):
        return
    ours = [f for f, _dirs, _files in os.walk(path) if os.stat(f).st_mode & 0o777 == 0o555]
    for folder in ours:
        os.chmod(folder, 0o755)
    for folder in reversed(ours):           # les sous-dossiers d'abord
        for name in os.listdir(folder):
            full = os.path.join(folder, name)
            if os.path.islink(full) and inside(os.readlink(full), base):
                os.remove(full)
        if folder != path and not os.listdir(folder):
            os.rmdir(folder)


def show_links(path, base, links):
    """Streaming arrêté : montre quand même les dossiers locaux au même endroit. Le dossier est en
    lecture seule, car un fichier posé là ne partirait pas vers Dropbox."""
    if is_mounted(path):
        return
    wanted = {os.path.join(path, *folder.split("/")): local for folder, local in links.items()}
    present = {}
    for folder, dirs, files in os.walk(path):
        for name in dirs + files:
            full = os.path.join(folder, name)
            if os.path.islink(full):
                present[full] = os.readlink(full)
    if wanted and wanted == present:
        return
    clear_links(path, base)
    if not links:
        return
    os.makedirs(path, exist_ok=True)
    if os.listdir(path):
        return                              # l'utilisateur y a mis des fichiers : on n'y touche pas
    folders = {path}
    for link, local in wanted.items():
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(local, link)
        while inside(os.path.dirname(link), path):
            link = os.path.dirname(link)
            folders.add(link)
    for folder in folders:
        os.chmod(folder, 0o555)


def glob_escape(text):
    return re.sub(r"([\\*?\[\]{}])", r"\\\1", text)


class Mount:
    """Le dossier Dropbox. Sans dossier local, c'est un montage rclone ordinaire. Sinon, rclone
    assemble Dropbox (moins ces dossiers) et un petit dossier de raccourcis vers les copies locales."""

    def __init__(self, remote, path, settings):
        self.remote, self.path, self.settings = remote, path, settings
        self.shown = None               # ce que montre le montage en cours, voir _wanted (None : inconnu)
        self.proc = None
        self.lock = threading.RLock()

    @property
    def prefs(self):
        return self.settings.prefs

    def outdated(self):
        """Le dossier est actif mais ne montre pas (encore) les bons dossiers locaux."""
        return is_mounted(self.path) and self.shown != self._wanted()

    def _wanted(self):
        """(assemblage ou non, raccourcis)"""
        links = self.settings.links(self.remote)
        union = bool(links)
        # Changer d'assemblage change de cache : d'abord finir les envois en attente dans l'ancien.
        for name in cache_names(self.remote):
            plain = name == self.remote
            if plain == union and any(f[2] for f in _cache_files(name)):
                return (False, {}) if plain else (True, links)
        return union, links

    def _source(self, union, links):
        """(source rclone, options, environnement)"""
        if not union:
            return f"{self.remote}:", [], None
        name = union_name(self.remote)
        # un dossier neuf à chaque fois : rclone peut encore lire le précédent
        overlay = os.path.join(DATA_DIR, "raccourcis", name)
        previous = overlay + ".ancien"
        shutil.rmtree(previous, ignore_errors=True)
        if os.path.isdir(overlay):
            os.rename(overlay, previous)
        os.makedirs(overlay)
        options = ["--vfs-links"]
        for folder, local in sorted(links.items()):
            card = os.path.join(overlay, *folder.split("/")) + ".rclonelink"
            os.makedirs(os.path.dirname(card), exist_ok=True)
            with open(card, "w", encoding="utf-8") as f:
                f.write(local)
            options += ["--exclude", f"/{glob_escape(folder)}/**"]
        prefix = f"RCLONE_CONFIG_{name}_"
        quoted = " ".join('"' + u.replace('"', '""') + '"' for u in (self.remote + ":", overlay + ":ro"))
        return f"{name}:", options, {
            **os.environ, prefix + "TYPE": "union", prefix + "UPSTREAMS": quoted,
            # tout ce qui s'écrit va dans Dropbox ; les raccourcis sont en lecture seule
            prefix + "CREATE_POLICY": "ff", prefix + "SEARCH_POLICY": "ff", prefix + "ACTION_POLICY": "epall"}

    def start(self):
        with self.lock:
            self._start()

    def show_links(self):
        with self.lock:
            try:
                show_links(self.path, self.prefs["base"], self.settings.links(self.remote))
            except OSError as e:
                log(f"{self.path} : {e}")

    def _start(self):
        """À appeler hors du fil graphique. Rend la main quand le dossier est prêt."""
        if is_mounted(self.path):
            try:
                os.listdir(self.path)
                return                      # déjà actif, on le reprend
            except OSError:
                fusermount(self.path)       # reste d'un arrêt brutal
        try:
            clear_links(self.path, self.prefs["base"])
            os.makedirs(self.path, exist_ok=True)
            if os.listdir(self.path):
                raise RcloneError(T("Le dossier « {0} » contient déjà des fichiers. Choisissez "
                                    "un dossier vide.",
                                    self.path))
        except OSError as e:
            raise RcloneError(T("Impossible d'utiliser « {0} » : {1}.", self.path, e.strerror)) from None
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        errpath = LOG + ".dossier"
        shown = union, links = self._wanted()
        source, options, env = self._source(union, links)
        with open(errpath, "w", encoding="utf-8") as err:
            self.proc = subprocess.Popen(
                command("mount", source, self.path, *options, "--vfs-cache-mode", "full",
                        "--vfs-cache-max-size", f"{self.prefs['cache_max'] * GO}B",
                        "--vfs-cache-min-free-space", f"{self.prefs['min_free'] * GO}B",
                        "--vfs-cache-max-age", f"{self.prefs['keep']}h" if self.prefs["keep"] else "off",
                        "--cache-dir", CACHE_ROOT,
                        # l'assemblage n'est pas prévenu des changements faits ailleurs : il relit plus souvent
                        "--dir-cache-time", "1m" if union else "5m",
                        "--poll-interval", "30s",
                        # sans Internet, ne pas bloquer longtemps le gestionnaire de fichiers
                        "--low-level-retries", "2", "--contimeout", "10s"),
                stdin=subprocess.DEVNULL, stdout=err, stderr=err, start_new_session=True, env=env)
        self.shown = shown
        end = time.time() + 40
        while time.time() < end and self.proc.poll() is None:
            if is_mounted(self.path):
                return
            time.sleep(0.2)
        self._stop()
        with open(errpath, encoding="utf-8", errors="replace") as f:
            text = f.read()
        log(T("dossier en ligne : ") + text)
        raise RcloneError(friendly(text))

    def alive(self):
        return is_mounted(self.path) and (self.proc is None or self.proc.poll() is None)

    def release(self):
        """Arrêt en douceur : refuse si un programme utilise le dossier."""
        if not is_mounted(self.path):
            return
        for tool in ("fusermount3", "fusermount"):
            if shutil.which(tool):
                if subprocess.run([tool, "-u", self.path], capture_output=True).returncode:
                    raise RcloneError(T("Un fichier du dossier en streaming est ouvert. "
                                        "Fermez-le (ainsi que les fenêtres sur ce dossier), puis "
                                        "réessayez."))
                break
        if self.proc:
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.stop()
        else:
            time.sleep(3)
        self.proc = None

    def restart(self):
        with self.lock:
            if is_mounted(self.path):
                self.release()
                self._start()

    def update_links(self):
        """Met le dossier Dropbox en accord avec les dossiers locaux. Vrai si c'est fait."""
        with self.lock:
            if self.outdated():
                try:
                    self.restart()
                except RcloneError:
                    return False            # un fichier est ouvert : on réessaiera
            elif not is_mounted(self.path):
                self.show_links()
            return not self.outdated()

    def clear_cache(self, need=None):
        """Efface du cache les fichiers les moins récents, jusqu'à need octets (tout si None).
        Les modifications pas encore envoyées à Dropbox sont toujours gardées."""
        with self.lock:
            active = is_mounted(self.path)
            if active:
                self.release()
            if need is None:
                # au passage, l'ancien cache d'un compte qui a changé d'assemblage
                need = float("inf")
            freed = 0
            try:
                for _t, size, dirty, full, card in sorted(cache_files(self.remote)):
                    if freed >= need:
                        break
                    if not dirty:
                        os.remove(full)
                        os.remove(card)
                        freed += size
            finally:
                if active:
                    self._start()
            return freed

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(8)
            except subprocess.TimeoutExpired:
                fusermount(self.path)
                self.proc.terminate()
        if is_mounted(self.path):
            fusermount(self.path)
        self.proc = None
