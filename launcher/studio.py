"""Моды нашей студии: каталог и jar-файлы лежат в репозитории mods, ставятся в сборку."""
import base64
import os
from urllib.parse import quote

from . import content, game, instances
from .util import CACHE, download, get_json, read_json, safe_join, write_json

REPO = "Ne-collab228/mods"
# Второй адрес — CDN с копией репозитория: выручает, когда raw.githubusercontent.com не отвечает.
BASES = (f"https://raw.githubusercontent.com/{REPO}/main/", f"https://cdn.jsdelivr.net/gh/{REPO}@main/")
SOURCE = "hvoya"


def _urls(path):
    return [base + quote(path) for base in BASES]


def catalog():
    """catalog.json из репозитория; без сети — последняя сохранённая копия."""
    cache = os.path.join(CACHE, "studio.json")
    for url in _urls("catalog.json"):
        try:
            data = get_json(url, timeout=15)
            write_json(cache, data)
            return data
        except Exception as e:  # noqa: BLE001 — пробуем следующий адрес
            print("studio catalog", url, e)
    data = read_json(cache)
    if data:
        return data
    raise RuntimeError("Каталог модов Hvoya сейчас недоступен. Проверьте интернет и попробуйте позже.")


def _fits(version, mc, loader):
    loaders = ("quilt", "fabric") if loader == "quilt" else (loader,)
    return mc in version["minecraft"] and version["loader"] in loaders


def _pick(mod, inst):
    """Первая подходящая версия: в каталоге новые стоят сверху."""
    return next((v for v in mod["versions"] if _fits(v, inst["mc"], inst["loader"])), None)


def _installed(inst_id, mod_id):
    """(ключ файла, запись content.json) установленного мода или None."""
    gd = instances.game_dir(inst_id)
    for key, m in content.load_meta(inst_id)["files"].items():
        p = os.path.join(gd, key)
        if m.get("source") == SOURCE and m.get("project") == mod_id and (os.path.exists(p) or os.path.exists(p + ".disabled")):
            return key, m
    return None


def _icon(mod):
    if not mod.get("icon"):
        return ""
    path = os.path.join(CACHE, "studio", quote(mod["id"], safe="") + ".png")
    try:
        if not os.path.isfile(path):
            download(_urls(mod["icon"]), path, timeout=15)
        with open(path, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    except Exception as e:  # noqa: BLE001 — без картинки можно обойтись
        print("studio icon", e)
        return ""


def overview():
    """Для окна «Моды Hvoya»: моды и их состояние в каждой подходящей сборке."""
    data = catalog()
    insts = instances.list_all()
    mods = []
    for mod in data.get("mods", []):
        states = {}
        for inst in insts:
            v = _pick(mod, inst)
            if not v:
                continue
            have = _installed(inst["id"], mod["id"])
            states[inst["id"]] = None if not have else "installed" if have[1].get("version") == v["version"] else "update"
        mods.append({"id": mod["id"], "name": mod["name"], "description": mod.get("description", ""),
                     "howto": mod.get("howto", ""), "icon": _icon(mod), "version": mod["versions"][0]["version"],
                     "minecraft": sorted({m for v in mod["versions"] for m in v["minecraft"]}, reverse=True),
                     "loader": mod["versions"][0]["loader"], "instances": states})
    return {"studio": data.get("studio", "Hvoya Studio"), "mods": mods}


def install(mod_id, inst_id, task):
    """Ставит или обновляет мод. Без inst_id создаёт под него новую сборку."""
    mod = next((m for m in catalog().get("mods", []) if m["id"] == mod_id), None)
    if not mod:
        raise RuntimeError("Такого мода больше нет в каталоге")
    if inst_id:
        inst = instances.get(inst_id)
        version = _pick(mod, inst)
        if not version:
            raise RuntimeError(f"Нет версии для {inst['mc']} {inst['loader']}")
        if game.is_running(inst_id):
            raise RuntimeError("Сначала закройте игру")
    else:
        version = mod["versions"][0]
        mc = version["minecraft"][0]
        inst_id = instances.create(f"Hvoya {mc}", mc, version["loader"])["id"]

    name = os.path.basename(version["file"])
    if not name.endswith(".jar") or not version.get("sha1"):
        raise RuntimeError("Ошибка в каталоге модов: неверный файл")

    present = {content._norm(i) for i in content.installed_mod_ids(inst_id, with_disabled=False)}  # noqa: SLF001
    for dep in mod.get("requires", []):
        if content._norm(dep["modId"]) not in present:  # noqa: SLF001
            task.set_status(f"Загрузка {dep['name']}")
            content.install_project("modrinth", "mod", inst_id, dep["project"], None, task)

    task.set_status(f"Загрузка {mod['name']}")
    gd = instances.game_dir(inst_id)
    dest = safe_join(os.path.join(gd, "mods"), name)
    old = _installed(inst_id, mod_id)
    download(_urls(version["file"]), dest, version["sha1"])

    with content._lock:  # noqa: SLF001
        meta = content.load_meta(inst_id)
        if old:  # убираем прежнюю версию, в том числе выключенную
            meta["files"].pop(old[0], None)
            for p in (os.path.join(gd, old[0]), os.path.join(gd, old[0]) + ".disabled"):
                if os.path.exists(p) and os.path.abspath(p) != dest:
                    os.remove(p)
        meta["files"][f"mods/{name}"] = {
            "source": SOURCE, "project": mod_id, "version": version["version"], "versionName": version["version"],
            "title": mod["name"], "icon": ""}
        content.save_meta(inst_id, meta)
    return {"inst": inst_id, "title": mod["name"]}
