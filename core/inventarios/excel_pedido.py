import io
import openpyxl
from shared.excel_styles import FORMATO_MONEDA, estilizar_encabezado, autoajustar_columnas


def generar_excel_pedido(sugerencias: list[dict], horizonte_dias: int, sucursal: str) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Pedido {horizonte_dias}d" # type: ignore

    headers = [
        "Clasificación",
        "Código QVET",
        "Producto",
        "Familia",
        "Marca / Línea",
        "Sucursal",
        "Clientes Recurrentes",
        "Consumo Mensual Est.",
        f"Pedido Sugerido ({horizonte_dias} días)",
        "Inversión Est. (Costo)",
    ]
    ws.append(headers) # type: ignore
    estilizar_encabezado(ws, 1)

    etiquetas_abc = {
        "A": "A - Alta Rotación (Mantener Stock)",
        "B": "B - Rotación Media (Stock Justo)",
        "C": "C - Bajo Pedido (Evitar Merma)",
    }

    for item in sugerencias:
        row_idx = ws.max_row + 1 # type: ignore
        ws.append([ # type: ignore
            etiquetas_abc.get(item["clasificacion"], item["clasificacion"]),
            item["cod_articulo"],
            item["producto"],
            item["familia"],
            item["subfamilia"],
            item["sucursales"],
            item["clientes_recurrentes"],
            item["consumo_mensual"],
            item["stock_optimo"],
            item["inversion_estimada"],
        ])
        ws.cell(row=row_idx, column=10).number_format = FORMATO_MONEDA # type: ignore

    autoajustar_columnas(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()