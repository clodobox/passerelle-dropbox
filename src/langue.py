"""Traductions / translations.

Les textes du code sont en français et servent de clé ; lang/<code>.json donne leur traduction.
The French text in the code is the key; lang/<code>.json holds its translation.
To add a language: copy lang/en.json to lang/<code>.json and translate the values.
"""
import json
import os

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                          "passerelle-dropbox")
SETTINGS = os.path.join(CONFIG_DIR, "reglages.json")
_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def available():
    """{code: nom de la langue}"""
    found = {"fr": "Français"}
    for name in sorted(os.listdir(_FOLDER)):
        if name.endswith(".json"):
            found[name[:-5]] = _load(os.path.join(_FOLDER, name)).get("_name", name[:-5])
    return found


def _choose():
    """Choix de l'utilisateur, sinon langue du système, sinon anglais."""
    wanted = [os.environ.get("PASSERELLE_LANG"), _load(SETTINGS).get("lang")]
    system = next((os.environ[v] for v in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(v)), "")
    if system.split(".")[0] not in ("", "C", "POSIX"):
        wanted += os.environ.get("LANGUAGE", "").split(":")
    wanted.append(system)
    known = available()
    for w in wanted:
        code = (w or "").split(".")[0].split("_")[0].lower()
        if code in known:
            return code
    return "en"


CODE = _choose()
_texts = {} if CODE == "fr" else _load(os.path.join(_FOLDER, CODE + ".json"))
DECIMAL = "," if CODE == "fr" else _texts.get("_decimal", ".")


def T(text, *values):
    """Traduit text, puis y place les valeurs : T("Envoi de {0}", nom)."""
    text = _texts.get(text) or text
    return text.format(*values) if values else text
