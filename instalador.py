"""Instala y quita mods en la carpeta de datos de GTA San Andreas (Android).

- Autos (.dff + .txd ya nombrados como el auto original, ej. infernus.dff): se meten dentro de
  gta3.img, reemplazando esa entrada. Antes de tocar cada una se guarda la original.
- Resto de archivos del mod: se copian a la carpeta de datos del juego con la misma ruta relativa
  (data/, cleo/, anim/, text/...). Si ya existia un archivo, se guarda una copia para poder quitarlo.
- Archivos de PC (.asi/.dll, ENB...) y documentos no se instalan.
Todo lo guardado queda en <carpeta de mods>/.respaldo y el estado en <carpeta de mods>/.instalados.json,
asi que "quitar" deja el juego como estaba (salvo que otro mod instalado use el mismo archivo).
"""
import json
import os
import shutil
import time

import imgv2
import modtipos
import nucleo

ESTADO = ".instalados.json"
ACTIVOS = ".activos.json"                    # {mod: true/false}: el circulo verde/rojo de cada mod
RESPALDO = ".respaldo"

# Archivos sueltos en la raiz del mod (sin carpeta del juego): a donde van segun su extension
_RAIZ = {".cfg": "data", ".dat": "data", ".ide": "data", ".ipl": "data", ".zon": "data",
         ".cs": "cleo", ".csa": "cleo", ".cleo": "cleo", ".ifp": "anim", ".gxt": "text", ".fxt": "text"}


def _estado_path(base):
    return os.path.join(base, ESTADO)


def cargar_estado(base=None):
    try:
        with open(_estado_path(base or nucleo.mods_dir()), "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _guardar_estado(base, est):
    os.makedirs(base, exist_ok=True)
    tmp = _estado_path(base) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(est, f, indent=1, ensure_ascii=False)
    os.replace(tmp, _estado_path(base))


def cargar_activos(base=None):
    try:
        with open(os.path.join(base or nucleo.mods_dir(), ACTIVOS), "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def esta_activo(name, base=None):
    return bool(cargar_activos(base).get(name))


def fijar_activo(name, valor, base=None):
    base = base or nucleo.mods_dir()
    act = cargar_activos(base)
    if valor:
        act[name] = True
    else:
        act.pop(name, None)
    os.makedirs(base, exist_ok=True)
    tmp = os.path.join(base, ACTIVOS + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(act, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(base, ACTIVOS))


def _ultimo_cambio(carpeta):
    t = 0
    for r, _d, fns in os.walk(carpeta):
        for fn in fns:
            if fn != nucleo.COVER_NAME:
                try:
                    t = max(t, os.path.getmtime(os.path.join(r, fn)))
                except OSError:
                    pass
    return t


def sincronizar(data, base=None):
    """Deja el juego igual que los circulos: los mods en verde instalados, los en rojo quitados.
    Sigue aunque uno falle. Devuelve {"instalados": [...], "quitados": [...], "errores": [(mod, texto)]}."""
    base = base or nucleo.mods_dir()
    activos = cargar_activos(base)
    est = cargar_estado(base)
    mods = set(nucleo.list_mods())
    res = {"instalados": [], "quitados": [], "errores": []}
    for name in list(est):                                  # primero quitar: libera los autos que otro mod puede querer
        if not activos.get(name) or name not in mods:
            try:
                quitar(name, data, base)
                res["quitados"].append(name)
            except Exception as ex:
                res["errores"].append((name, str(ex)))
    est = cargar_estado(base)
    for name in sorted(mods):
        if not activos.get(name):
            continue
        if name in est and _ultimo_cambio(os.path.join(base, name)) <= est[name].get("hora", 0):
            continue                                        # ya esta puesto y no cambio
        try:
            instalar(name, data, base)
            res["instalados"].append(name)
        except Exception as ex:
            res["errores"].append((name, str(ex)))
    return res


def instalado(name, base=None):
    return name in cargar_estado(base)


def comprobar_data(data):
    """Revisa que la carpeta de datos del juego exista y se pueda escribir; si no, explica por que."""
    if not data or not os.path.isdir(data):
        raise ValueError("No encuentro la carpeta de datos del juego:\n%s\n\nRevisala en Config. En Android 11 o "
                         "mas nuevo, Android no deja a las apps entrar en Android/data de otra app." % (data or "(vacia)"))
    prueba = os.path.join(data, ".modreloader_prueba")
    try:
        with open(prueba, "w") as f:
            f.write("x")
        os.remove(prueba)
    except OSError:
        raise ValueError("No puedo escribir en la carpeta de datos del juego:\n%s\n\nEn Android 11 o mas nuevo, "
                         "Android bloquea Android/data para las apps; en Android 10 o menos revisa el permiso "
                         "de almacenamiento." % data)


def buscar_img(data, nombre="gta3.img"):
    """gta3.img dentro de la carpeta de datos (models/gta3.img o hasta 3 niveles mas abajo)."""
    for rel in (("models", nombre), (nombre,)):
        p = os.path.join(data, *rel)
        if os.path.isfile(p):
            return p
    base = data.rstrip(os.sep).count(os.sep)
    for r, dirs, fns in os.walk(data):
        if r.count(os.sep) - base >= 3:
            dirs[:] = []
        for fn in fns:
            if fn.lower() == nombre:
                return os.path.join(r, fn)
    return None


def _archivos_mod(carpeta):
    out = []
    for r, _d, fns in os.walk(carpeta):
        for fn in fns:
            if fn == nucleo.COVER_NAME:
                continue
            out.append(os.path.relpath(os.path.join(r, fn), carpeta).replace(os.sep, "/"))
    return out


def _destino(rel):
    """Ruta relativa dentro de la carpeta de datos del juego, o None si ese archivo no se instala."""
    partes = rel.split("/")
    if modtipos.es_solo_pc(rel) or modtipos.clasificar(rel) is None:
        return None
    if len(partes) > 1 and partes[0].lower() in modtipos.CARPETAS_JUEGO:
        return rel
    if len(partes) == 1:
        carpeta = _RAIZ.get(os.path.splitext(rel)[1].lower())
        return carpeta + "/" + rel if carpeta else None
    return None


def _autos(carpeta):
    """{"infernus.dff": ruta relativa en el mod, ...} de los autos que reemplazan a uno del juego."""
    res, sin_nombre = {}, []
    for a in modtipos.detectar_autos(_archivos_mod(carpeta)):
        if not a["reemplaza"]:
            sin_nombre.append(a["nombre"])
            continue
        res[a["reemplaza"] + ".dff"] = a["dff"]
        if a["txd"]:
            res[a["reemplaza"] + ".txd"] = a["txd"]
    return res, sin_nombre


def _copiar_a_img(img, base, nombres):
    """nombres = {entrada del img: ruta de un archivo}. Guarda la original antes de cambiarla."""
    resp = os.path.join(base, RESPALDO, "img")
    os.makedirs(resp, exist_ok=True)
    datos = {}
    for nom, ruta in nombres.items():
        guardada = os.path.join(resp, nom)
        if not os.path.exists(guardada):
            orig = imgv2.leer(img, nom)
            if orig is None:
                raise ValueError("gta3.img no tiene %s: ese auto no existe en tu juego" % nom)
            with open(guardada, "wb") as f:
                f.write(orig)
        with open(ruta, "rb") as f:
            datos[nom] = f.read()
    imgv2.reemplazar(img, datos)


def instalar(name, data, base=None):
    """Instala el mod en el juego. Devuelve {"archivos": n, "autos": [...], "omitidos": [...]}."""
    base = base or nucleo.mods_dir()
    carpeta = os.path.join(base, name)
    if not os.path.isdir(carpeta):
        raise ValueError("El mod no existe")
    comprobar_data(data)
    est = cargar_estado(base)
    if name in est:
        quitar(name, data, base)                       # reinstalar = quitar y volver a poner
        est = cargar_estado(base)
    autos, sin_nombre = _autos(carpeta)
    if sin_nombre:
        raise ValueError("El auto \"%s\" no tiene nombre de un auto del juego. Reimporta el mod y elige cual "
                         "auto reemplazar." % sin_nombre[0])
    img = None
    if autos:
        img = buscar_img(data)
        if not img:
            raise ValueError("No encuentro gta3.img dentro de la carpeta de datos, y los autos van dentro.")
    reg = {"archivos": [], "autos": {}, "hora": time.time()}
    omitidos = []
    prop = {rel for rel in autos.values()}
    try:
        for rel in _archivos_mod(carpeta):
            if rel in prop:
                continue
            dest_rel = _destino(rel)
            if not dest_rel:
                omitidos.append(rel)
                continue
            dest = os.path.join(data, *dest_rel.split("/"))
            origen = os.path.join(carpeta, *rel.split("/"))
            respaldo = None
            if os.path.isfile(dest):
                respaldo = os.path.join(RESPALDO, name, *dest_rel.split("/"))
                rp = os.path.join(base, respaldo)
                os.makedirs(os.path.dirname(rp), exist_ok=True)
                shutil.copy2(dest, rp)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(origen, dest)
            reg["archivos"].append({"dest": dest_rel, "respaldo": respaldo})
        if autos:
            _copiar_a_img(img, base, {n: os.path.join(carpeta, *r.split("/")) for n, r in autos.items()})
            reg["autos"] = {n: r for n, r in autos.items()}
    except BaseException:
        est[name] = reg                                # lo hecho hasta aqui queda registrado para poder quitarlo
        _guardar_estado(base, est)
        quitar(name, data, base)
        raise
    est[name] = reg
    _guardar_estado(base, est)
    return {"archivos": len(reg["archivos"]), "autos": sorted(n for n in autos if n.endswith(".dff")),
            "omitidos": omitidos}


def quitar(name, data, base=None):
    """Quita el mod del juego y restaura lo que habia. Devuelve cuantos archivos se restauraron/borraron."""
    base = base or nucleo.mods_dir()
    est = cargar_estado(base)
    reg = est.pop(name, None)
    if reg is None:
        raise ValueError("Ese mod no esta instalado en el juego")
    comprobar_data(data)
    hechos = 0
    for a in reversed(reg.get("archivos", [])):
        dest = os.path.join(data, *a["dest"].split("/"))
        try:
            if a.get("respaldo"):
                shutil.copy2(os.path.join(base, a["respaldo"]), dest)
            elif os.path.isfile(dest):
                os.remove(dest)
            hechos += 1
        except OSError:
            pass
    shutil.rmtree(os.path.join(base, RESPALDO, name), ignore_errors=True)
    nombres = reg.get("autos", {})
    if nombres:
        img = buscar_img(data)
        if img:
            resp = os.path.join(base, RESPALDO, "img")
            vuelven = {}
            for nom in nombres:
                otro = next((m for m, r in est.items() if nom in r.get("autos", {})), None)
                if otro:                               # otro mod instalado usa ese auto: queda el suyo
                    vuelven[nom] = os.path.join(base, otro, *est[otro]["autos"][nom].split("/"))
                elif os.path.isfile(os.path.join(resp, nom)):
                    vuelven[nom] = os.path.join(resp, nom)
            if vuelven:
                datos = {}
                for nom, ruta in vuelven.items():
                    with open(ruta, "rb") as f:
                        datos[nom] = f.read()
                imgv2.reemplazar(img, datos)
                hechos += len(datos)
            for nom in nombres:
                if not any(nom in r.get("autos", {}) for r in est.values()):
                    try:
                        os.remove(os.path.join(resp, nom))
                    except OSError:
                        pass
    _guardar_estado(base, est)
    return hechos
