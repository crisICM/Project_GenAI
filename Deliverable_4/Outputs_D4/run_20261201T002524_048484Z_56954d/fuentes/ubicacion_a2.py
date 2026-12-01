"""Usa predicciones de ubicación ya generadas por el piloto local de Ministral."""

import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path

import herramientas as h


CAMPOS = ("direccion_objetivo", "referencias_acceso")


def clave_mensaje(mensaje):
    # El piloto de ubicación conservó los mensajes sin espacios exteriores.
    return mensaje.replace("\r\n", "\n").replace("\r", "\n").strip()


def cargar_predicciones(ruta, variante, archivos, encoding):
    columna = f"{variante}_respuesta"
    predicciones = {}
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo, delimiter=";")
        if not {"mensaje", columna}.issubset(lector.fieldnames or ()):
            raise ValueError(f"CSV inválido: se necesitan mensaje y {columna}.")
        for fila in lector:
            clave = clave_mensaje(fila["mensaje"] or "")
            if not clave or clave in predicciones:
                raise ValueError("El CSV tiene un mensaje vacío o duplicado.")
            predicciones[clave] = fila[columna] or ""

    seleccion = {
        p.name: clave_mensaje(p.read_bytes().decode(encoding))
        for p in archivos
    }
    faltan = [nombre for nombre, clave in seleccion.items() if clave not in predicciones]
    if faltan:
        raise ValueError("No hay predicciones para estos mensajes exactos: " + ", ".join(faltan))

    return lector_predicciones(predicciones, variante), {"variante": variante, "archivo": str(ruta), "columna": columna}


def lector_predicciones(predicciones, variante):
    def obtener(mensaje):
        bruto = predicciones[clave_mensaje(mensaje)]
        detalle = {"variante": variante, "respuesta": bruto}
        try:
            bloque = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", bruto.strip(), re.IGNORECASE)
            salida = h.parsear_json(bloque[1] if bloque else bruto)
            if (not isinstance(salida, dict) or set(salida) != set(CAMPOS)
                    or any(v is not None and (not isinstance(v, str) or not v.strip())
                           for v in salida.values())):
                raise ValueError("Se esperaban exactamente dos campos de texto o null.")
        except (ValueError, TypeError) as exc:
            detalle["motivo_conservar_a2_original"] = str(exc)
            return None, detalle
        return salida, detalle

    return obtener


def generar_predicciones(adaptador, python_a2, variante, archivos, encoding):
    for ruta in (python_a2, adaptador / "adapter_config.json",
                 adaptador / "adapter_model.safetensors", adaptador.parent / "prompt.txt"):
        if not ruta.is_file():
            raise ValueError(f"No se encuentra {ruta}")
    mensajes = list(dict.fromkeys(
        clave_mensaje(archivo.read_bytes().decode(encoding)) for archivo in archivos
    ))
    if not all(mensajes):
        raise ValueError("Hay un mensaje vacío en los casos seleccionados.")
    worker = Path(__file__).with_name("inferir_a2.py")
    with tempfile.TemporaryDirectory() as carpeta:
        solicitud = Path(carpeta) / "solicitud.json"
        salida = Path(carpeta) / "predicciones.json"
        solicitud.write_text(json.dumps({
            "adaptador": str(adaptador), "variante": variante, "mensajes": mensajes,
        }, ensure_ascii=False), encoding="utf-8")
        proceso = subprocess.run([str(python_a2), str(worker), str(solicitud), str(salida)])
        if proceso.returncode:
            raise ValueError("La inferencia de ubicación se detuvo. Revisa el error anterior.")
        predicciones = json.loads(salida.read_text(encoding="utf-8"))
    if set(predicciones) != set(mensajes) or not all(isinstance(v, str) for v in predicciones.values()):
        raise ValueError("Las predicciones no coinciden con los mensajes enviados.")
    metadata = {"variante": variante, "adaptador": str(adaptador)}
    return lector_predicciones(predicciones, variante), metadata, {
        "inferir_a2.py": worker.read_bytes(),
        "prompt_ubicacion_a2.txt": (adaptador.parent / "prompt.txt").read_bytes(),
        "adapter_config_a2.json": (adaptador / "adapter_config.json").read_bytes(),
        "predicciones_a2.json": json.dumps(predicciones, ensure_ascii=False, indent=2).encode(),
    }
