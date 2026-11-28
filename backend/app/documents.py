from __future__ import annotations
from io import BytesIO
from pathlib import Path

SUPPORTED = {".docx", ".pptx", ".xlsx"}

def _color(color):
    try:
        return str(color.rgb) if color and color.rgb else None
    except (AttributeError, TypeError):
        return None

def analyze(filename: str, data: bytes) -> tuple[dict, str]:
    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        from docx import Document
        doc = Document(BytesIO(data)); paragraphs = []; text = []
        for i, p in enumerate(doc.paragraphs):
            if p.text.strip():
                fmt = p.paragraph_format
                text.append(p.text); paragraphs.append({"index": i, "text": p.text, "style": p.style.name if p.style else None, "alignment": str(p.alignment), "outline_level": p.style.outline_level if p.style else None, "spacing_before_pt": fmt.space_before.pt if fmt.space_before else None, "spacing_after_pt": fmt.space_after.pt if fmt.space_after else None, "line_spacing": str(fmt.line_spacing) if fmt.line_spacing else None, "keep_with_next": fmt.keep_with_next, "runs": [{"text": r.text, "bold": r.bold, "italic": r.italic, "underline": r.underline, "font": r.font.name, "size_pt": r.font.size.pt if r.font.size else None, "color": _color(r.font.color)} for r in p.runs]})
        tables = [[[cell.text for cell in row.cells] for row in t.rows] for t in doc.tables]
        table_details = []
        for table in doc.tables:
            borders = {}
            for border in table._tbl.tblPr.xpath("./w:tblBorders/*"):
                borders[border.tag.rsplit("}", 1)[-1]] = {key.rsplit("}", 1)[-1]: value for key, value in border.attrib.items()}
            table_details.append({"style": table.style.name if table.style else None, "rows": len(table.rows), "columns": len(table.columns), "borders": borders})
        sections = [{"page_width_in": round(s.page_width.inches, 2), "page_height_in": round(s.page_height.inches, 2), "margins_in": {k: round(getattr(s, k).inches, 2) for k in ("top_margin", "bottom_margin", "left_margin", "right_margin")}, "header_text": "\n".join(p.text for p in s.header.paragraphs), "footer_text": "\n".join(p.text for p in s.footer.paragraphs)} for s in doc.sections]
        images = [{"index": i + 1, "name": shape._inline.docPr.name, "alt_text": shape._inline.docPr.descr or None, "width_in": round(shape.width.inches, 2), "height_in": round(shape.height.inches, 2), "positioning": "inline document flow"} for i, shape in enumerate(doc.inline_shapes)]
        meta = {"kind": "DOCX", "paragraphs": paragraphs, "tables": tables, "table_details": table_details, "sections": sections, "inline_images": len(images), "images": images}
        header_footer_text = [p.text for section in doc.sections for part in (section.header, section.footer) for p in part.paragraphs]
        header_footer_text += [cell.text for section in doc.sections for part in (section.header, section.footer) for table in part.tables for row in table.rows for cell in row.cells]
        image_text = [image["alt_text"] for image in images if image["alt_text"]]
        return meta, "\n".join(text + [" ".join(c for row in t for c in row) for t in tables] + header_footer_text + image_text)
    if ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(BytesIO(data)); slides = []; all_text = []
        for i, slide in enumerate(prs.slides):
            shapes = []
            for shape in slide.shapes:
                value = shape.text if getattr(shape, "has_text_frame", False) else ""
                text_runs = []
                if getattr(shape, "has_text_frame", False):
                    for paragraph in shape.text_frame.paragraphs:
                        for run in paragraph.runs:
                            color = None
                            try:
                                color = str(run.font.color.rgb) if run.font.color and run.font.color.rgb else None
                            except (AttributeError, TypeError):
                                pass
                            text_runs.append({"text": run.text, "font": run.font.name, "size_pt": run.font.size.pt if run.font.size else None, "bold": run.font.bold, "italic": run.font.italic, "color": color})
                table_data = None
                if getattr(shape, "has_table", False):
                    table_data = [[cell.text for cell in row.cells] for row in shape.table.rows]
                    value = "\n".join(" | ".join(row) for row in table_data)
                if value.strip(): all_text.append(value)
                shapes.append({"type": str(shape.shape_type), "name": shape.name, "x_in": round(shape.left / 914400, 2), "y_in": round(shape.top / 914400, 2), "width_in": round(shape.width / 914400, 2), "height_in": round(shape.height / 914400, 2), "text": value[:2000], "text_runs": text_runs, "is_picture": shape.shape_type == 13, "table": table_data, "image_alt_text": getattr(getattr(shape, "element", None), "nvPicPr", None).cNvPr.get("descr") if shape.shape_type == 13 else None})
            slides.append({"number": i + 1, "layout": slide.slide_layout.name, "shapes": shapes})
        master_details = [{"name": master.name, "layouts": [{"name": layout.name, "placeholders": [{"name": placeholder.name, "type": str(placeholder.placeholder_format.type), "x_in": round(placeholder.left / 914400, 2), "y_in": round(placeholder.top / 914400, 2), "width_in": round(placeholder.width / 914400, 2), "height_in": round(placeholder.height / 914400, 2)} for placeholder in layout.placeholders]} for layout in master.slide_layouts]} for master in prs.slide_masters]
        meta = {"kind": "PPTX", "slide_size_in": [round(prs.slide_width / 914400, 2), round(prs.slide_height / 914400, 2)], "slides": slides, "slide_masters": [m.name for m in prs.slide_masters], "master_details": master_details}
        return meta, "\n".join(all_text)
    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(BytesIO(data), data_only=False); sheets = []; all_text = []
        for ws in wb.worksheets:
            cells = []; nonempty = 0
            for row in ws.iter_rows():
                for c in row:
                    if c.value is not None:
                        nonempty += 1; all_text.append(str(c.value))
                        if len(cells) < 500:
                            cells.append({"cell": c.coordinate, "value": str(c.value)[:500], "style_id": c.style_id, "number_format": c.number_format, "font": {"name": c.font.name, "size": c.font.sz, "bold": c.font.bold, "color": _color(c.font.color)}, "fill": c.fill.fgColor.rgb, "alignment": c.alignment.horizontal, "border": {"left": c.border.left.style, "right": c.border.right.style, "top": c.border.top.style, "bottom": c.border.bottom.style}})
            images = [{"width_px": image.width, "height_px": image.height, "anchor": {"from_col": image.anchor._from.col, "from_row": image.anchor._from.row, "to_col": getattr(getattr(image.anchor, "to", None), "col", None), "to_row": getattr(getattr(image.anchor, "to", None), "row", None)}} for image in ws._images]
            sheets.append({"name": ws.title, "max_row": ws.max_row, "max_column": ws.max_column, "nonempty_cells": nonempty, "merged_ranges": [str(r) for r in ws.merged_cells.ranges], "freeze_panes": str(ws.freeze_panes) if ws.freeze_panes else None, "orientation": ws.page_setup.orientation, "paper_size": ws.page_setup.paperSize, "print_area": str(ws.print_area) if ws.print_area else None, "page_margins_in": {k: getattr(ws.page_margins, k) for k in ("left", "right", "top", "bottom", "header", "footer")}, "column_widths": {key: dim.width for key, dim in ws.column_dimensions.items() if dim.width is not None}, "images": images, "cells": cells})
        return {"kind": "XLSX", "defined_names": list(wb.defined_names), "sheets": sheets}, "\n".join(all_text)
    raise ValueError("Supported document types are DOCX, PPTX and XLSX")

def _replace_paragraph_runs(paragraph, replacements: list[dict[str, str]]) -> int:
    runs = paragraph.runs
    changed = 0
    for item in replacements:
        old, new = item["find"], item["replace"]
        if not old:
            continue
        combined = "".join(run.text for run in runs)
        positions = []
        cursor = 0
        while True:
            start = combined.find(old, cursor)
            if start < 0:
                break
            positions.append(start)
            cursor = start + len(old)
        for start in reversed(positions):
            parts = [run.text for run in runs]
            end = start + len(old)
            offsets = []
            cursor = 0
            for i, part in enumerate(parts):
                offsets.append((cursor, cursor + len(part)))
                cursor += len(part)
            first = next((i for i, (left, right) in enumerate(offsets) if left <= start < right), None)
            last = next((i for i, (left, right) in reversed(list(enumerate(offsets))) if left < end <= right), None)
            if first is None or last is None:
                break
            first_offset = start - offsets[first][0]
            last_offset = end - offsets[last][0]
            if first == last:
                runs[first].text = parts[first][:first_offset] + new + parts[first][last_offset:]
            else:
                runs[first].text = parts[first][:first_offset] + new
                for i in range(first + 1, last):
                    runs[i].text = ""
                runs[last].text = parts[last][last_offset:]
            changed += 1
    return changed


def replace_text(filename: str, data: bytes, replacements: list[dict[str, str]], *, with_count: bool = False):
    ext = Path(filename).suffix.lower(); stream = BytesIO(data)
    changed = 0
    if ext == ".docx":
        from docx import Document
        doc = Document(stream)
        paragraphs = list(doc.paragraphs) + [p for t in doc.tables for row in t.rows for cell in row.cells for p in cell.paragraphs]
        for section in doc.sections:
            paragraphs += list(section.header.paragraphs) + list(section.footer.paragraphs)
            paragraphs += [p for t in section.header.tables + section.footer.tables for row in t.rows for cell in row.cells for p in cell.paragraphs]
        for p in paragraphs: changed += _replace_paragraph_runs(p, replacements)
        out = BytesIO(); doc.save(out); result = out.getvalue(); return (result, changed) if with_count else result
    if ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(stream)
        for slide in prs.slides:
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    for p in shape.text_frame.paragraphs: changed += _replace_paragraph_runs(p, replacements)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        for cell in row.cells:
                            for p in cell.text_frame.paragraphs: changed += _replace_paragraph_runs(p, replacements)
        out = BytesIO(); prs.save(out); result = out.getvalue(); return (result, changed) if with_count else result
    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(stream)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        for item in replacements:
                            if item["find"]:
                                count = cell.value.count(item["find"])
                                cell.value = cell.value.replace(item["find"], item["replace"])
                                changed += count
        out = BytesIO(); wb.save(out); result = out.getvalue(); return (result, changed) if with_count else result
    raise ValueError("Unsupported file type")

def generate(title: str, content: str, ext: str) -> tuple[bytes, str]:
    out = BytesIO(); ext = ext.lower().lstrip(".")
    if ext == "docx":
        from docx import Document
        doc = Document(); doc.add_heading(title, 0)
        for line in content.splitlines():
            if line.strip(): doc.add_paragraph(line)
        doc.save(out); media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif ext == "pptx":
        from pptx import Presentation
        prs = Presentation(); chunks = [x.strip() for x in content.split("\n\n") if x.strip()] or [content]
        for i, chunk in enumerate(chunks):
            slide = prs.slides.add_slide(prs.slide_layouts[1 if len(prs.slide_layouts) > 1 else 0])
            if slide.shapes.title: slide.shapes.title.text = title if i == 0 else f"{title} - {i + 1}"
            boxes = [s for s in slide.placeholders if s != slide.shapes.title]
            if boxes: boxes[0].text = chunk
        prs.save(out); media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif ext == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook(); ws = wb.active; ws.title = "Generated"; ws.append([title])
        ws["A1"].font = Font(bold=True, color="FFFFFF", size=14); ws["A1"].fill = PatternFill("solid", fgColor="155E75")
        for line in content.splitlines(): ws.append([line])
        ws.column_dimensions["A"].width = 80; wb.save(out); media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else: raise ValueError("Format must be docx, pptx, or xlsx")
    return out.getvalue(), media
