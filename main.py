"""Mod Reloader para Android (Kivy). Misma logica que la version de escritorio: importa mods, los ordena,
detecta su tipo y ahora tambien los instala en GTA San Andreas (instalador.py)."""
import os
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.graphics import Color, Ellipse
from kivy.properties import BooleanProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget
from kivy.utils import escape_markup, platform

import instalador
import modtipos
import nucleo

GAME_PKG = "com.rockstargames.gtasa"
SD = "/storage/emulated/0"
DATA_DEFECTO = SD + "/Android/data/" + GAME_PKG + "/files"
MODS_DEFECTO = SD + "/ModReloader/mods"

FONDO = (0.07, 0.08, 0.12, 1)
PANEL = (0.13, 0.15, 0.22, 1)
ACENTO = (0.95, 0.55, 0.25, 1)
PELIGRO = (0.75, 0.25, 0.25, 1)
GRIS = (0.62, 0.66, 0.75, 1)
VERDE = (0.18, 0.80, 0.36, 1)
ROJO = (0.88, 0.24, 0.24, 1)


class Circulo(ButtonBehavior, Widget):
    """Interruptor de cada mod: verde = activado (se instala en el juego al lanzarlo), rojo = desactivado."""
    activo = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas:
            self._color = Color(*ROJO)
            self._elipse = Ellipse()
        self.bind(pos=self._dibujar, size=self._dibujar, activo=self._dibujar)
        self._dibujar()

    def _dibujar(self, *_):
        d = min(dp(34), self.width, self.height)
        self._color.rgba = VERDE if self.activo else ROJO
        self._elipse.size = (d, d)
        self._elipse.pos = (self.x + (self.width - d) / 2, self.y + (self.height - d) / 2)


def pedir_permisos(cuando_respondan=None):
    """Almacenamiento (Android 6+). La app apunta a Android 9 para tener acceso clasico a los archivos."""
    if platform != "android":
        return
    try:
        from android.permissions import Permission, request_permissions
        request_permissions([Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE],
                            (lambda permisos, resultados: Clock.schedule_once(lambda dt: cuando_respondan()))
                            if cuando_respondan else None)
    except Exception:
        pass


def lanzar_juego():
    if platform != "android":
        raise ValueError("Solo funciona en el celular")
    from jnius import autoclass
    act = autoclass("org.kivy.android.PythonActivity").mActivity
    intent = act.getPackageManager().getLaunchIntentForPackage(GAME_PKG)
    if intent is None:
        raise ValueError("No encuentro GTA San Andreas instalado")
    act.startActivity(intent)


def boton(texto, cb, color=PANEL, **kw):
    b = Button(text=texto, on_release=lambda *_: cb(), background_normal="", background_color=color,
               font_size=sp(14), **kw)
    return b


class ModReloader(App):
    title = "Mod Reloader"
    icon = "assets/icon.png"

    def build(self):
        Window.clearcolor = FONDO
        Window.softinput_mode = "below_target"
        nucleo.CONFIG = os.path.join(self.user_data_dir, "config.json")
        cfg = nucleo.load_config()
        if platform == "android":
            cfg.setdefault("mods", MODS_DEFECTO)
            cfg.setdefault("data", DATA_DEFECTO)
        else:
            cfg.setdefault("mods", nucleo.DEFAULT_MODS_DIR)
            cfg.setdefault("data", os.path.join(os.path.expanduser("~"), "ModReloader", "data"))
        nucleo.save_config(cfg)
        self.sel = None
        self.espera = None
        self.filas = {}
        self.kinds = {}

        raiz = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        cab = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        cab.add_widget(Label(text="Mod Reloader", bold=True, font_size=sp(20), halign="left",
                             size_hint_x=0.55, text_size=(None, None)))
        self.contador = Label(text="", font_size=sp(12), color=GRIS, halign="right")
        cab.add_widget(self.contador)
        raiz.add_widget(cab)

        sv = ScrollView(do_scroll_x=False)
        self.lista = GridLayout(cols=1, size_hint_y=None, spacing=dp(6))
        self.lista.bind(minimum_height=self.lista.setter("height"))
        sv.add_widget(self.lista)
        raiz.add_widget(sv)

        det = ScrollView(size_hint_y=None, height=dp(120), do_scroll_x=False)
        self.detalle = Label(text="", font_size=sp(12), color=GRIS, halign="left", valign="top",
                             size_hint_y=None, markup=True)
        self.detalle.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                          texture_size=lambda w, v: setattr(w, "height", max(v[1], dp(120))))
        det.add_widget(self.detalle)
        raiz.add_widget(det)

        fila1 = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        fila1.add_widget(boton("+ Importar mod", self.importar_archivo, ACENTO))
        fila1.add_widget(boton("+ Carpeta", self.importar_carpeta))
        raiz.add_widget(fila1)
        fila2 = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        fila2.add_widget(boton("Aplicar cambios", self.aplicar))
        fila2.add_widget(boton("Lanzar juego", self.lanzar, ACENTO))
        raiz.add_widget(fila2)
        fila3 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        fila3.add_widget(boton("Borrar mod", self.borrar_sel, PELIGRO))
        fila3.add_widget(boton("Config", self.abrir_config))
        raiz.add_widget(fila3)

        Clock.schedule_once(lambda dt: pedir_permisos(self.refrescar), 0.5)
        self.refrescar()
        return raiz

    # ---------- ventanas ----------
    def aviso(self, titulo, texto):
        cont = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(10))
        lb = Label(text=texto, font_size=sp(13), halign="left", valign="top")
        lb.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        cont.add_widget(lb)
        p = Popup(title=titulo, content=cont, size_hint=(0.92, 0.6))
        cont.add_widget(boton("OK", p.dismiss, size_hint_y=None, height=dp(44)))
        p.open()

    def preguntar(self, titulo, texto, cb, valor=""):
        cont = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(10))
        lb = Label(text=texto, font_size=sp(13), halign="left", valign="top")
        lb.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        cont.add_widget(lb)
        ti = TextInput(text=valor, multiline=False, size_hint_y=None, height=dp(44), font_size=sp(15))
        cont.add_widget(ti)
        fila = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        p = Popup(title=titulo, content=cont, size_hint=(0.92, 0.6), auto_dismiss=False)
        fila.add_widget(boton("Cancelar", p.dismiss))
        fila.add_widget(boton("Aceptar", lambda: (p.dismiss(), cb(ti.text.strip())), ACENTO))
        cont.add_widget(fila)
        p.open()
        Clock.schedule_once(lambda dt: setattr(ti, "focus", True), 0.2)

    def confirmar(self, titulo, texto, cb):
        cont = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(10))
        lb = Label(text=texto, font_size=sp(13), halign="left", valign="top")
        lb.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        cont.add_widget(lb)
        fila = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        p = Popup(title=titulo, content=cont, size_hint=(0.92, 0.5))
        fila.add_widget(boton("Cancelar", p.dismiss))
        fila.add_widget(boton("Si", lambda: (p.dismiss(), cb()), ACENTO))
        cont.add_widget(fila)
        p.open()

    def elegir(self, titulo, carpeta, cb, inicio=None):
        """Selector de archivos/carpetas. carpeta=True elige la carpeta abierta; False elige un archivo comprimido."""
        ini = next((p for p in (inicio, SD, os.path.expanduser("~")) if p and os.path.isdir(p)), "/")
        if carpeta:
            fc = FileChooserListView(path=ini, dirselect=True,
                                     filters=[lambda d, f: os.path.isdir(os.path.join(d, f))])
        else:
            fc = FileChooserListView(path=ini, filters=[lambda d, f: os.path.isdir(os.path.join(d, f))
                                                        or nucleo.is_archive(f)])
        cont = BoxLayout(orientation="vertical", spacing=dp(6))
        ruta = Label(text=ini, size_hint_y=None, height=dp(24), font_size=sp(11), color=GRIS)
        fc.bind(path=lambda w, v: setattr(ruta, "text", v))
        cont.add_widget(ruta)
        cont.add_widget(fc)
        fila = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        p = Popup(title=titulo, content=cont, size_hint=(0.96, 0.9))

        def ok():
            if carpeta:
                sel = fc.selection[0] if fc.selection and os.path.isdir(fc.selection[0]) else fc.path
            else:
                if not fc.selection or os.path.isdir(fc.selection[0]):
                    return
                sel = fc.selection[0]
            p.dismiss()
            cb(sel)
        fila.add_widget(boton("Cancelar", p.dismiss))
        fila.add_widget(boton("Elegir esta carpeta" if carpeta else "Elegir", ok, ACENTO))
        cont.add_widget(fila)
        p.open()

    # ---------- trabajo en segundo plano ----------
    def correr(self, texto, trabajo, listo):
        if self.espera:
            return
        cont = BoxLayout(orientation="vertical", padding=dp(14))
        cont.add_widget(Label(text=texto, font_size=sp(14)))
        self.espera = Popup(title="Mod Reloader", content=cont, size_hint=(0.8, 0.25), auto_dismiss=False)
        self.espera.open()

        def hilo():
            try:
                r, e = trabajo(), None
            except Exception as ex:                                  # se muestra en pantalla
                r, e = None, ex
            Clock.schedule_once(lambda dt: self.fin(listo, r, e))
        threading.Thread(target=hilo, daemon=True).start()

    def fin(self, listo, r, e):
        if self.espera:
            self.espera.dismiss()
            self.espera = None
        self.refrescar()
        if e is not None:
            self.aviso("Error", str(e) or e.__class__.__name__)
        elif listo:
            listo(r)

    # ---------- lista ----------
    def asegurar_carpeta(self):
        """Crea la carpeta de mods si hace falta (en el primer arranque el permiso puede tardar en llegar)."""
        try:
            os.makedirs(nucleo.load_config().get("mods") or nucleo.DEFAULT_MODS_DIR, exist_ok=True)
        except OSError:
            pass

    def refrescar(self):
        self.asegurar_carpeta()
        mods = nucleo.list_mods()
        base = nucleo.mods_dir()
        est = instalador.cargar_estado(base) if os.path.isdir(base) else {}
        self.contador.text = "%d/%d mods" % (len(mods), nucleo.MAX_MODS)
        if self.sel not in mods:
            self.sel = None
        self.lista.clear_widgets()
        self.kinds = {}
        if not mods:
            self.lista.add_widget(Label(text="Todavia no hay mods.\nImporta un .zip o una carpeta.",
                                        size_hint_y=None, height=dp(90), color=GRIS, halign="center"))
        self.filas = {}
        activos = instalador.cargar_activos(base) if os.path.isdir(base) else {}
        for m in mods:
            k = self.kinds[m] = nucleo.mod_kinds(base, m)
            etiqueta = modtipos.etiqueta(k["tipos"], 2) or "sin clasificar"
            marca = "  [color=66dd88]en el juego[/color]" if m in est else ""
            fila = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(4))
            c = Circulo(size_hint_x=None, width=dp(52), activo=bool(activos.get(m)))
            c.bind(on_release=lambda w, m=m: self.alternar(m, w))
            b = ToggleButton(text="%s%s\n[size=%d][color=aab0c0]%s[/color][/size]" % (
                                 escape_markup(m), marca, int(sp(11)), escape_markup(etiqueta)),
                             markup=True, group="mods", allow_no_selection=True,
                             halign="left", valign="middle", background_normal="",
                             background_down="", background_color=PANEL, font_size=sp(15),
                             state="down" if m == self.sel else "normal")
            b.bind(size=lambda w, v: setattr(w, "text_size", (v[0] - dp(16), v[1])))
            b.bind(on_release=lambda w, m=m: self.elegido(m, w))
            fila.add_widget(c)
            fila.add_widget(b)
            self.filas[m] = b
            self.lista.add_widget(fila)
        self.pintar_detalle()

    def alternar(self, nombre, circulo):
        """Click en el circulo: verde <-> rojo. Se aplica en el juego al lanzarlo (o con "Aplicar cambios")."""
        circulo.activo = not circulo.activo
        try:
            instalador.fijar_activo(nombre, circulo.activo)
        except OSError as ex:
            circulo.activo = not circulo.activo
            self.aviso("Error", "No se pudo guardar: %s" % ex)
            return
        self.sel = nombre
        for n, b in self.filas.items():
            b.state = "down" if n == nombre else "normal"
        self.pintar_detalle()

    def elegido(self, nombre, boton_):
        self.sel = nombre if boton_.state == "down" else None
        self.pintar_detalle()

    def pintar_detalle(self):
        for b in self.filas.values():
            b.background_color = (0.2, 0.24, 0.36, 1) if b.state == "down" else PANEL
        if not self.sel:
            self.detalle.text = ("Toca el circulo de un mod: [color=2ecc5c]verde[/color] = se activa en el juego, "
                                 "[color=e03c3c]rojo[/color] = desactivado.\nSe aplica al lanzar el juego.\n\nCarpeta de mods: %s"
                                 % escape_markup(nucleo.mods_dir()))
            return
        k = self.kinds.get(self.sel) or {"tipos": [], "avisos": []}
        n, tam = nucleo.mod_meta(self.sel)
        base = nucleo.mods_dir()
        lineas = ["[b]%s[/b]" % escape_markup(self.sel),
                  "%d archivos · %s" % (n, nucleo.human_size(tam)),
                  "Tipo: " + (escape_markup(", ".join(k["tipos"])) or "sin clasificar"),
                  "Circulo: " + ("[color=2ecc5c]verde, activado[/color]" if instalador.esta_activo(self.sel, base)
                                 else "[color=e03c3c]rojo, desactivado[/color]"),
                  "En el juego ahora: " + ("[color=66dd88]puesto[/color]" if instalador.instalado(self.sel, base)
                                           else "no puesto")]
        lineas += ["[color=f0a050]• %s[/color]" % escape_markup(a) for a in k["avisos"]]
        self.detalle.text = "\n".join(lineas)

    # ---------- acciones ----------
    def importar_archivo(self):
        self.elegir("Elige el mod (.zip, .rar, .7z...)", False,
                    lambda p: self.correr("Importando…", lambda: nucleo.import_archive(p), self.importado))

    def importar_carpeta(self):
        self.elegir("Elige la carpeta del mod", True,
                    lambda p: self.correr("Importando…", lambda: nucleo.import_folder(p), self.importado))

    def importado(self, nombre):
        self.sel = nombre
        self.refrescar()
        self.preguntar_autos(nombre)

    def preguntar_autos(self, nombre, texto=None):
        """Autos con nombre propio (lambo.dff): pregunta cual auto del juego reemplazan y renombra los archivos."""
        nuevos = [a for a in self.kinds.get(nombre, {}).get("autos", []) if not a["reemplaza"]]
        if not nuevos:
            return
        a = nuevos[0]
        msg = texto or ("El auto \"%s\" no tiene nombre de un auto del juego.\n\nEscribe el auto que quieres "
                        "reemplazar (ej: infernus, turismo, cheetah, elegy...). Se renombran sus .dff y .txd. "
                        "Cancelar lo deja como esta." % a["nombre"])

        def listo(resp):
            if not resp:
                return
            try:
                nucleo.reemplazar_auto(nucleo.mods_dir(), nombre, a["nombre"], resp)
            except ValueError as ex:
                self.preguntar_autos(nombre, "%s\n\nPrueba con otro nombre." % ex)
                return
            except OSError as ex:
                self.aviso("Error", "No se pudo renombrar: %s" % ex)
                return
            self.refrescar()
            self.preguntar_autos(nombre)                   # por si hay mas autos sin nombre
        self.preguntar("Reemplazar auto", msg, listo)

    def necesita_sel(self):
        if not self.sel:
            self.aviso("Mod Reloader", "Primero elige un mod de la lista.")
        return self.sel

    def data_dir(self):
        return nucleo.load_config().get("data") or ""

    def resumen(self, r):
        partes = []
        if r["instalados"]:
            partes.append("Puestos en el juego: " + ", ".join(r["instalados"]))
        if r["quitados"]:
            partes.append("Quitados del juego: " + ", ".join(r["quitados"]))
        if not partes and not r["errores"]:
            partes.append("Todo estaba al dia.")
        if r["errores"]:
            partes.append("Con problemas:\n" + "\n".join("- %s: %s" % (n, e) for n, e in r["errores"]))
        return "\n\n".join(partes)

    def aplicar(self):
        """Pone en el juego los mods en verde y quita los en rojo."""
        self.correr("Aplicando cambios…", lambda: instalador.sincronizar(self.data_dir()),
                    lambda r: self.aviso("Cambios aplicados" if not r["errores"] else "Aplicado con problemas",
                                         self.resumen(r)))

    def borrar_sel(self):
        m = self.necesita_sel()
        if not m:
            return

        def hacer():
            try:
                if instalador.instalado(m):
                    instalador.quitar(m, self.data_dir())
                import shutil
                shutil.rmtree(os.path.join(nucleo.mods_dir(), m), ignore_errors=True)
                instalador.fijar_activo(m, False)
            except Exception as ex:
                self.aviso("Error", str(ex))
            self.sel = None
            self.refrescar()
        self.confirmar("Borrar mod", "¿Borrar \"%s\"? Si esta instalado en el juego, tambien se quita." % m, hacer)

    def lanzar(self):
        """Primero deja el juego como dicen los circulos (verde puesto, rojo quitado) y despues lo abre."""
        base = nucleo.mods_dir()
        activos = instalador.cargar_activos(base)
        hay_trabajo = bool(instalador.cargar_estado(base)) or any(activos.values())
        if not hay_trabajo:
            self.abrir_juego()
            return

        def listo(r):
            if r["errores"]:
                self.confirmar("Hubo problemas", self.resumen(r) + "\n\n¿Lanzar el juego igual?", self.abrir_juego)
            else:
                self.abrir_juego()
        self.correr("Preparando mods…", lambda: instalador.sincronizar(self.data_dir()), listo)

    def abrir_juego(self):
        try:
            lanzar_juego()
        except Exception as ex:
            self.aviso("Mod Reloader", str(ex))

    def abrir_config(self):
        cfg = nucleo.load_config()
        cont = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(6))
        campos = {}
        for clave, etiqueta in (("mods", "Carpeta de mods"), ("data", "Carpeta de datos del juego")):
            cont.add_widget(Label(text=etiqueta, size_hint_y=None, height=dp(22), font_size=sp(12),
                                  color=GRIS, halign="left"))
            fila = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
            ti = TextInput(text=cfg.get(clave, ""), multiline=False, font_size=sp(12))
            campos[clave] = ti
            fila.add_widget(ti)
            fila.add_widget(boton("...", lambda t=ti: self.elegir("Elige la carpeta", True,
                                                                  lambda p: setattr(t, "text", p), t.text),
                                  size_hint_x=None, width=dp(48)))
            cont.add_widget(fila)
        nota = Label(text="Los mods se guardan en la carpeta de mods. La carpeta de datos es donde GTA San "
                          "Andreas guarda sus archivos (normalmente Android/data/%s/files)." % GAME_PKG,
                     font_size=sp(11), color=GRIS, halign="left", valign="top")
        nota.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        cont.add_widget(nota)
        p = Popup(title="Config", content=cont, size_hint=(0.96, 0.7))

        def guardar():
            cfg2 = nucleo.load_config()
            for k, ti in campos.items():
                cfg2[k] = ti.text.strip()
            try:
                os.makedirs(cfg2["mods"], exist_ok=True)
            except OSError as ex:
                self.aviso("Error", "No se pudo crear la carpeta de mods: %s" % ex)
                return
            nucleo.save_config(cfg2)
            p.dismiss()
            self.refrescar()
        fila = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        fila.add_widget(boton("Cancelar", p.dismiss))
        fila.add_widget(boton("Guardar", guardar, ACENTO))
        cont.add_widget(fila)
        p.open()


if __name__ == "__main__":
    ModReloader().run()
