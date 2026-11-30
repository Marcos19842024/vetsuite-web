# -*- coding: utf-8 -*-
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from shared.archivos import resolver_path_seguro

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.get("/ver/{ruta:path}")
def ver_archivo(ruta: str):
    archivo = resolver_path_seguro(ruta)
    if not archivo:
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    media_type = "application/pdf" if archivo.suffix.lower() == ".pdf" else (
        "application/xml" if archivo.suffix.lower() == ".xml" else None
    )
    return FileResponse(
        archivo,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{archivo.name}"'},
    )