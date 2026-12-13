import io
import os
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from fpdf import FPDF
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation

# Carpeta segura donde Mochi puede crear, leer y modificar documentos
CARPETA_BASE = Path.home() / "Documents" / "Mochi-Archivos"
CARPETA_BASE.mkdir(parents=True, exist_ok=True)


def _ruta_segura(ruta_relativa: str, extension: str = "") -> Path:
    """Evita que Mochi salga de Mochi-Archivos y asegura la extensión."""
    limpia = (ruta_relativa or "").strip().lstrip("/\\")
    if extension and not limpia.lower().endswith(extension):
        limpia += extension
    base = CARPETA_BASE.resolve()
    destino = (base / limpia).resolve()
    if not destino.is_relative_to(base):
        raise ValueError("Por seguridad solo puedo trabajar dentro de Mochi-Archivos.")
    return destino


def _convertir_valor_excel(valor):
    """Convierte textos numéricos a número y deja fórmulas (=SUMA/SUM) intactas."""
    if not isinstance(valor, str):
        return valor
    v = valor.strip()
    if v.startswith("="):
        return v
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return valor


def _crear_pdf_bytes(titulo: str, contenido: str) -> bytes:
    """Genera un PDF limpio en memoria con soporte de acentos y ñ."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Usa Arial de Windows para soportar UTF-8 completo; si no existe, usa Helvetica
    arial = Path(r"C:\Windows\Fonts\arial.ttf")
    arial_bold = Path(r"C:\Windows\Fonts\arialbd.ttf")
    usa_unicode = False

    if arial.exists():
        pdf.add_font("ArialSys", "", str(arial))
        if arial_bold.exists():
            pdf.add_font("ArialSys", "B", str(arial_bold))
        else:
            pdf.add_font("ArialSys", "B", str(arial))
        fuente = "ArialSys"
        usa_unicode = True
    else:
        fuente = "Helvetica"

    def limpiar(txt: str) -> str:
        if usa_unicode:
            return txt
        return txt.encode("latin-1", "replace").decode("latin-1")

    if titulo.strip():
        pdf.set_font(fuente, "B", 16)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 9, limpiar(titulo.strip()))
        pdf.ln(4)

    pdf.set_font(fuente, "", 11)
    for linea in (contenido or "").splitlines():
        if not linea.strip():
            pdf.ln(4)
            continue
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 6.5, limpiar(linea))

    return bytes(pdf.output())


# ─────────────────────── Navegación ───────────────────────
def crear_carpeta(ruta: str) -> str:
    destino = _ruta_segura(ruta)
    destino.mkdir(parents=True, exist_ok=True)
    return f"Carpeta creada en: {destino}"


def listar_archivos(subcarpeta: str = "") -> str:
    destino = _ruta_segura(subcarpeta)
    if not destino.exists() or not destino.is_dir():
        return f"No encontré la carpeta '{subcarpeta}'."
    elementos = sorted(destino.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not elementos:
        return "La carpeta está vacía."
    return "\n".join(
        f"[Carpeta] {e.name}" if e.is_dir() else f"[Archivo] {e.name}"
        for e in elementos
    )


def abrir_carpeta(subcarpeta: str = "") -> str:
    destino = _ruta_segura(subcarpeta)
    destino.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(str(destino))
        return f"Carpeta abierta en Windows: {destino}"
    return f"La carpeta está en: {destino}"


# ─────────────────────── Lector Universal ───────────────────────
def leer_documento(ruta: str) -> str:
    """Lee archivos .txt, código, .pdf, .docx, .xlsx y .pptx."""
    destino = _ruta_segura(ruta)
    if not destino.exists() or not destino.is_file():
        return f"No encontré el archivo '{ruta}' dentro de Mochi-Archivos."

    ext = destino.suffix.lower()

    if ext == ".pdf":
        lector = PdfReader(str(destino))
        partes = []
        for idx, pagina in enumerate(lector.pages, start=1):
            txt = (pagina.extract_text() or "").strip()
            partes.append(f"--- Página {idx} ---\n{txt}")
        resultado = "\n\n".join(partes).strip()
        if not any(p.replace("---", "").strip() for p in partes):
            return "El PDF no tiene texto seleccionable (parece estar escaneado como imagen)."

    elif ext == ".docx":
        doc = Document(str(destino))
        partes = [p.text for p in doc.paragraphs if p.text.strip()]
        for tabla in doc.tables:
            for fila in tabla.rows:
                partes.append(" | ".join(c.text.strip() for c in fila.cells))
        resultado = "\n".join(partes) or "El documento de Word está vacío."

    elif ext == ".xlsx":
        wb = load_workbook(str(destino), data_only=False)
        partes = []
        for nombre in wb.sheetnames:
            ws = wb[nombre]
            partes.append(f"=== Hoja: {nombre} ===")
            for fila in ws.iter_rows(values_only=True):
                if any(c is not None for c in fila):
                    partes.append(" | ".join("" if c is None else str(c) for c in fila))
        resultado = "\n".join(partes) or "El archivo de Excel está vacío."

    elif ext == ".pptx":
        prs = Presentation(str(destino))
        partes = []
        for idx, slide in enumerate(prs.slides, start=1):
            textos = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        textos.append(t)
                if shape.has_table:
                    for fila in shape.table.rows:
                        textos.append(" | ".join(c.text.strip() for c in fila.cells))
            partes.append(f"--- Diapositiva {idx} ---\n" + "\n".join(textos))
        resultado = "\n\n".join(partes) or "La presentación está vacía."

    else:
        resultado = destino.read_text(encoding="utf-8", errors="replace")

    if len(resultado) > 12000:
        return resultado[:12000] + "\n... [contenido recortado por longitud]"
    return resultado


# ─────────────────────── TXT / Código ───────────────────────
def crear_o_editar_texto(ruta: str, contenido: str, modo: str = "sobrescribir") -> str:
    destino = _ruta_segura(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if modo == "agregar" and destino.exists():
        previo = destino.read_text(encoding="utf-8", errors="replace")
        separador = "\n" if previo and not previo.endswith("\n") else ""
        destino.write_text(previo + separador + contenido, encoding="utf-8")
        return f"Texto agregado al archivo: {destino}"
    destino.write_text(contenido, encoding="utf-8")
    return f"Archivo guardado en: {destino}"


# ─────────────────────── PDF ───────────────────────
def crear_o_editar_pdf(
    ruta: str, contenido: str, titulo: str = "", modo: str = "crear"
) -> str:
    destino = _ruta_segura(ruta, ".pdf")
    destino.parent.mkdir(parents=True, exist_ok=True)
    nuevos_bytes = _crear_pdf_bytes(titulo, contenido)

    if modo == "agregar_pagina" and destino.exists():
        escritor = PdfWriter()
        for pagina in PdfReader(str(destino)).pages:
            escritor.add_page(pagina)
        for pagina in PdfReader(io.BytesIO(nuevos_bytes)).pages:
            escritor.add_page(pagina)
        with open(destino, "wb") as f:
            escritor.write(f)
        return f"Se agregaron páginas nuevas al PDF: {destino}"

    destino.write_bytes(nuevos_bytes)
    return f"PDF creado en: {destino}"


def unir_pdfs(rutas: list[str], ruta_salida: str) -> str:
    if not rutas:
        return "Necesito al menos dos archivos PDF para unir."
    destino = _ruta_segura(ruta_salida, ".pdf")
    destino.parent.mkdir(parents=True, exist_ok=True)
    escritor = PdfWriter()
    for r in rutas:
        origen = _ruta_segura(r, ".pdf")
        if not origen.exists():
            return f"No encontré el PDF '{r}'."
        for pagina in PdfReader(str(origen)).pages:
            escritor.add_page(pagina)
    with open(destino, "wb") as f:
        escritor.write(f)
    return f"PDFs unidos correctamente en: {destino}"


# ─────────────────────── Word (.docx) ───────────────────────
def crear_o_editar_word(
    ruta: str,
    contenido: str = "",
    titulo: str = "",
    modo: str = "crear",
    buscar: str = "",
    reemplazar: str = "",
) -> str:
    destino = _ruta_segura(ruta, ".docx")
    destino.parent.mkdir(parents=True, exist_ok=True)

    if modo == "reemplazar":
        if not destino.exists():
            return f"No encontré el Word '{ruta}' para modificar."
        doc = Document(str(destino))
        cambios = 0
        for p in doc.paragraphs:
            if buscar and buscar in p.text:
                p.text = p.text.replace(buscar, reemplazar)
                cambios += 1
        for tabla in doc.tables:
            for fila in tabla.rows:
                for celda in fila.cells:
                    if buscar and buscar in celda.text:
                        celda.text = celda.text.replace(buscar, reemplazar)
                        cambios += 1
        doc.save(str(destino))
        return f"Word actualizado ({cambios} reemplazos) en: {destino}"

    doc = Document(str(destino)) if (modo == "agregar" and destino.exists()) else Document()

    if titulo.strip():
        doc.add_heading(titulo.strip(), level=1)

    for linea in (contenido or "").splitlines():
        txt = linea.strip()
        if not txt:
            continue
        if txt.startswith(("- ", "* ")):
            doc.add_paragraph(txt[2:].strip(), style="List Bullet")
        else:
            doc.add_paragraph(txt)

    doc.save(str(destino))
    accion = "actualizado" if modo == "agregar" else "creado"
    return f"Documento de Word {accion} en: {destino}"


# ─────────────────────── Excel (.xlsx) ───────────────────────
def crear_o_editar_excel(
    ruta: str,
    modo: str = "crear",
    hoja: str = "Hoja1",
    filas: list[list[str]] | None = None,
    celda: str = "",
    valor: str = "",
) -> str:
    destino = _ruta_segura(ruta, ".xlsx")
    destino.parent.mkdir(parents=True, exist_ok=True)

    if modo == "crear" or not destino.exists():
        wb = Workbook()
        ws = wb.active
        ws.title = hoja or "Hoja1"
    else:
        wb = load_workbook(str(destino))
        if hoja in wb.sheetnames:
            ws = wb[hoja]
        else:
            ws = wb.create_sheet(title=hoja or "Hoja1")

    if modo == "editar_celda":
        if not celda.strip():
            return "Indícame qué celda editar, por ejemplo B2."
        ws[celda.strip().upper()] = _convertir_valor_excel(valor)
        wb.save(str(destino))
        return f"Celda {celda.upper()} actualizada en {destino}"

    for fila in (filas or []):
        ws.append([_convertir_valor_excel(c) for c in fila])

    wb.save(str(destino))
    accion = "creado" if modo == "crear" else "actualizado"
    return f"Excel {accion} en: {destino}"


# ─────────────────────── PowerPoint (.pptx) ───────────────────────
def crear_o_editar_powerpoint(
    ruta: str, diapositivas: list[dict], modo: str = "crear"
) -> str:
    destino = _ruta_segura(ruta, ".pptx")
    destino.parent.mkdir(parents=True, exist_ok=True)

    prs = (
        Presentation(str(destino))
        if (modo == "agregar" and destino.exists())
        else Presentation()
    )

    for idx, diap in enumerate(diapositivas or []):
        titulo = str(diap.get("titulo", "")).strip()
        puntos = diap.get("puntos") or []

        # Primera diapositiva sin viñetas -> portada; el resto -> título y contenido
        usar_portada = (modo == "crear" and idx == 0 and len(puntos) <= 1)
        layout_idx = 0 if usar_portada else min(1, len(prs.slide_layouts) - 1)
        slide = prs.slides.add_slide(prs.slide_layouts[layout_idx])

        if slide.shapes.title:
            slide.shapes.title.text = titulo

        if len(slide.placeholders) > 1 and puntos:
            tf = slide.placeholders[1].text_frame
            tf.clear()
            for i, punto in enumerate(puntos):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = str(punto)

    prs.save(str(destino))
    accion = "actualizada" if modo == "agregar" else "creada"
    return f"Presentación PowerPoint {accion} en: {destino}"


# ─────────────────────── Declaraciones para Gemini ───────────────────────
DECLARACIONES_HERRAMIENTAS = [
    {
        "type": "function",
        "name": "leer_documento",
        "description": "Lee el contenido de cualquier archivo dentro de Mochi-Archivos: .pdf, .docx (Word), .xlsx (Excel), .pptx (PowerPoint), .txt, .py, etc.",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre o ruta relativa del archivo, ej. 'tarea.pdf' o 'reporte.xlsx'."}
            },
            "required": ["ruta"],
        },
    },
    {
        "type": "function",
        "name": "crear_o_editar_texto",
        "description": "Crea, sobrescribe o agrega contenido a archivos de texto o código (.txt, .py, .html, .md, .csv).",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre o ruta relativa, ej. 'notas.txt' o 'script.py'."},
                "contenido": {"type": "string", "description": "Texto o código a guardar."},
                "modo": {"type": "string", "enum": ["sobrescribir", "agregar"], "description": "Usa 'sobrescribir' para crear/reemplazar o 'agregar' para añadir al final."},
            },
            "required": ["ruta", "contenido"],
        },
    },
    {
        "type": "function",
        "name": "crear_o_editar_pdf",
        "description": "Crea un PDF desde cero o agrega páginas nuevas a un PDF existente.",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre del PDF, ej. 'resumen.pdf'."},
                "titulo": {"type": "string", "description": "Título principal del documento o página."},
                "contenido": {"type": "string", "description": "Texto completo del PDF (usa saltos de línea para párrafos)."},
                "modo": {"type": "string", "enum": ["crear", "agregar_pagina"], "description": "'crear' hace un PDF nuevo; 'agregar_pagina' añade páginas al final de uno existente."},
            },
            "required": ["ruta", "contenido"],
        },
    },
    {
        "type": "function",
        "name": "unir_pdfs",
        "description": "Une varios archivos PDF existentes en un solo archivo PDF.",
        "parameters": {
            "type": "object",
            "properties": {
                "rutas": {"type": "array", "items": {"type": "string"}, "description": "Lista ordenada de nombres de PDFs a unir."},
                "ruta_salida": {"type": "string", "description": "Nombre del PDF combinado resultante."},
            },
            "required": ["rutas", "ruta_salida"],
        },
    },
    {
        "type": "function",
        "name": "crear_o_editar_word",
        "description": "Crea un documento de Word (.docx), agrega texto al final o reemplaza texto existente.",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre del archivo Word, ej. 'ensayo.docx'."},
                "titulo": {"type": "string", "description": "Encabezado opcional."},
                "contenido": {"type": "string", "description": "Párrafos del documento (líneas con '- ' se vuelven viñetas)."},
                "modo": {"type": "string", "enum": ["crear", "agregar", "reemplazar"]},
                "buscar": {"type": "string", "description": "Texto exacto a buscar (solo si modo='reemplazar')."},
                "reemplazar": {"type": "string", "description": "Texto nuevo (solo si modo='reemplazar')."},
            },
            "required": ["ruta"],
        },
    },
    {
        "type": "function",
        "name": "crear_o_editar_excel",
        "description": "Crea un Excel (.xlsx), agrega filas nuevas o edita una celda específica. Soporta fórmulas en inglés como '=SUM(B2:B5)'.",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre del archivo Excel, ej. 'gastos.xlsx'."},
                "modo": {"type": "string", "enum": ["crear", "agregar_filas", "editar_celda"]},
                "hoja": {"type": "string", "description": "Nombre de la hoja, por defecto 'Hoja1'."},
                "filas": {
                    "type": "array",
                    "description": "Lista de filas (cada fila es una lista de valores como texto).",
                    "items": {"type": "array", "items": {"type": "string"}},
                },
                "celda": {"type": "string", "description": "Celda a modificar si modo='editar_celda', ej. 'B2'."},
                "valor": {"type": "string", "description": "Nuevo valor o fórmula para la celda."},
            },
            "required": ["ruta", "modo"],
        },
    },
    {
        "type": "function",
        "name": "crear_o_editar_powerpoint",
        "description": "Crea una presentación de PowerPoint (.pptx) desde cero o agrega diapositivas nuevas a una existente.",
        "parameters": {
            "type": "object",
            "properties": {
                "ruta": {"type": "string", "description": "Nombre del archivo PowerPoint, ej. 'exposicion.pptx'."},
                "modo": {"type": "string", "enum": ["crear", "agregar"]},
                "diapositivas": {
                    "type": "array",
                    "description": "Lista de diapositivas con título y puntos.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "titulo": {"type": "string"},
                            "puntos": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["titulo"],
                    },
                },
            },
            "required": ["ruta", "diapositivas"],
        },
    },
    {
        "type": "function",
        "name": "crear_carpeta",
        "description": "Crea una carpeta o subcarpeta dentro de Mochi-Archivos.",
        "parameters": {
            "type": "object",
            "properties": {"ruta": {"type": "string"}},
            "required": ["ruta"],
        },
    },
    {
        "type": "function",
        "name": "listar_archivos",
        "description": "Lista los archivos y carpetas dentro de Mochi-Archivos o una subcarpeta.",
        "parameters": {
            "type": "object",
            "properties": {"subcarpeta": {"type": "string"}},
        },
    },
    {
        "type": "function",
        "name": "abrir_carpeta",
        "description": "Abre la carpeta Mochi-Archivos en el Explorador de Windows.",
        "parameters": {
            "type": "object",
            "properties": {"subcarpeta": {"type": "string"}},
        },
    },
]

_FUNCIONES = {
    "leer_documento": leer_documento,
    "crear_o_editar_texto": crear_o_editar_texto,
    "crear_o_editar_pdf": crear_o_editar_pdf,
    "unir_pdfs": unir_pdfs,
    "crear_o_editar_word": crear_o_editar_word,
    "crear_o_editar_excel": crear_o_editar_excel,
    "crear_o_editar_powerpoint": crear_o_editar_powerpoint,
    "crear_carpeta": crear_carpeta,
    "listar_archivos": listar_archivos,
    "abrir_carpeta": abrir_carpeta,
}


def ejecutar_herramienta(nombre: str, argumentos: dict) -> str:
    funcion = _FUNCIONES.get(nombre)
    if not funcion:
        return f"Herramienta desconocida: {nombre}"
    try:
        return funcion(**argumentos)
    except Exception as e:
        return f"Error al ejecutar {nombre}: {e}"