# -*- coding: utf-8 -*-
"""Control de acceso por IP para VetSuite Web."""
from fastapi import HTTPException, Request
from shared.json_store import guardar_json, leer_json
from shared.rutas import IP_PERMISOS

MODULOS_DISPONIBLES = [
    "ingresos",
    "egresos",
    "corte_semanal",
    "servicios_externos",
    "recordatorios",
    "convenios",
    "cuentas_por_cobrar",
    "costos_servicios",
    "rh",
    "finanzas_personales",
    "inventarios"
]

NOMBRES_MODULOS = {
    "ingresos": "Ingresos",
    "egresos": "Egresos",
    "corte_semanal": "Corte Semanal",
    "servicios_externos": "Servicios Externos",
    "recordatorios": "Recordatorios",
    "convenios": "Convenios",
    "cuentas_por_cobrar": "Cuentas por Cobrar",
    "costos_servicios": "Costos de Servicios",
    "rh": "Recursos Humanos",
    "finanzas_personales": "Finanzas Personales",
    "inventarios": "Inventarios"
}

_ALIASES_LEGACY = {
    "corte semanal": "corte_semanal",
    "servicios externos": "servicios_externos",
    "cuentas por cobrar": "cuentas_por_cobrar",
    "costos de servicios": "costos_servicios",
    "finanzas personales": "finanzas_personales"
}

_DEFAULT = {
    "modulos": list(MODULOS_DISPONIBLES),
    "ips": {
        "127.0.0.1": {
            "nombre": "Servidor / Administrador",
            "modulos": list(MODULOS_DISPONIBLES),
        }
    },
    "admin_ips": ["127.0.0.1"],
    "default_deny": True,
}


def _normalizar_modulo(nombre: str) -> str:
    m = (nombre or "").strip().lower()
    return _ALIASES_LEGACY.get(m, m)


def _normalizar_lista_modulos(lista: list) -> list[str]:
    out = []
    for item in lista or []:
        m = _normalizar_modulo(item)
        if m in MODULOS_DISPONIBLES and m not in out:
            out.append(m)
    return out


def cargar() -> dict:
    data = leer_json(IP_PERMISOS, _DEFAULT)
    data["modulos"] = list(MODULOS_DISPONIBLES)
    # Compatibilidad con clave vieja "admin ips"
    admins = data.get("admin_ips") or data.get("admin ips") or ["127.0.0.1"]
    data["admin_ips"] = list(dict.fromkeys(admins))
    data.pop("admin ips", None)

    ips_norm = {}
    for ip, valor in (data.get("ips") or {}).items():
        if isinstance(valor, list):
            ips_norm[ip] = {"nombre": "", "modulos": _normalizar_lista_modulos(valor)}
        elif isinstance(valor, dict):
            ips_norm[ip] = {
                "nombre": (valor.get("nombre") or "").strip(),
                "modulos": _normalizar_lista_modulos(valor.get("modulos") or []),
            }
    data["ips"] = ips_norm
    return data


def guardar(cfg: dict) -> bool:
    return guardar_json(IP_PERMISOS, cfg)


def modulos_permitidos(ip: str) -> list[str]:
    cfg = cargar()
    entrada = cfg["ips"].get(ip)
    if entrada is not None:
        return list(entrada.get("modulos", []))
    if not cfg.get("default_deny", True):
        return list(MODULOS_DISPONIBLES)
    return []


def es_admin(ip: str) -> bool:
    return ip in cargar().get("admin_ips", [])


def modulo_de_path(path: str) -> str | None:
    for m in MODULOS_DISPONIBLES:
        if path == f"/{m}" or path.startswith(f"/{m}/"):
            return m
    return None


def requiere_admin(request: Request) -> str:
    ip = request.client.host if request.client else ""
    if not es_admin(ip):
        raise HTTPException(status_code=403, detail="No autorizado")
    return ip