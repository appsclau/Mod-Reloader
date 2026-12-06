"""Lectura y reemplazo de archivos dentro de un .img de GTA San Andreas (formato VER2, ej. gta3.img).

Un .img es un directorio de entradas de 32 bytes (posicion en sectores de 2048, tamaño en sectores,
nombre de 24 bytes) seguido de los datos. Reemplazar un auto = cambiar infernus.dff/infernus.txd por
los del mod. Si el archivo nuevo cabe en el hueco del original se escribe ahi; si no, se agrega al
final del .img y la entrada apunta alli (el hueco viejo queda sin usar). Solo libreria estandar.
"""
import os
import struct

SECTOR = 2048
_MAGIC = b"VER2"


class ImgError(ValueError):
    pass


def _directorio(f):
    f.seek(0)
    cab = f.read(8)
    if len(cab) < 8 or cab[:4] != _MAGIC:
        raise ImgError("No es un .img de GTA San Andreas (VER2)")
    n = struct.unpack("<I", cab[4:])[0]
    if n > 200000:
        raise ImgError("El .img parece dañado")
    raw = f.read(n * 32)
    if len(raw) < n * 32:
        raise ImgError("El .img parece dañado")
    entradas = {}
    for i in range(n):
        off, stream, _arch, nombre = struct.unpack_from("<IHH24s", raw, i * 32)
        nombre = nombre.split(b"\0", 1)[0].decode("latin-1").lower()
        entradas[nombre] = (i, off, stream)
    return entradas


def nombres(img):
    """Lista de los nombres de archivo del .img (en minusculas)."""
    with open(img, "rb") as f:
        return sorted(_directorio(f))


def leer(img, nombre):
    """Bytes de un archivo del .img, o None si no esta."""
    with open(img, "rb") as f:
        e = _directorio(f).get(nombre.lower())
        if not e:
            return None
        f.seek(e[1] * SECTOR)
        return f.read(e[2] * SECTOR)


def reemplazar(img, archivos):
    """Reemplaza archivos del .img. archivos = {nombre: bytes}. Si falta alguno de los nombres no
    cambia nada y avisa cuales. Devuelve la lista de nombres reemplazados."""
    with open(img, "r+b") as f:
        ent = _directorio(f)
        faltan = sorted(n for n in archivos if n.lower() not in ent)
        if faltan:
            raise ImgError("El .img no tiene: " + ", ".join(faltan))
        for nombre, datos in archivos.items():
            i, off, stream = ent[nombre.lower()]
            sectores = max(1, -(-len(datos) // SECTOR))
            if sectores > 0xFFFF:
                raise ImgError("%s es demasiado grande para un .img" % nombre)
            if sectores <= stream:
                destino = off
            else:
                f.seek(0, os.SEEK_END)
                fin = f.tell()
                destino = -(-fin // SECTOR)
                if destino * SECTOR > fin:
                    f.write(b"\0" * (destino * SECTOR - fin))
            f.seek(destino * SECTOR)
            f.write(datos + b"\0" * (sectores * SECTOR - len(datos)))
            f.seek(8 + i * 32)
            f.write(struct.pack("<IHH", destino, sectores, 0))
            ent[nombre.lower()] = (i, destino, sectores)
    return list(archivos)
