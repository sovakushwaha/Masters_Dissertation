#!/usr/bin/env python3
"""Add genuine Word TOC, caption, list and cross-reference fields.

Does not overwrite the original assembled draft and does not edit chapter sources.
"""

from __future__ import annotations

import copy
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips

_HERE = Path(__file__).resolve().parent
SRC = _HERE / "MSC_DISSERTATION_ASSEMBLED_WORKING_DRAFT.docx"
DST = _HERE / "MSC_DISSERTATION_WORD_STYLES_LINKED_DRAFT.docx"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

CAPTIONS = {
    "Table 3.1": ("Table", "_RefTable31", "3", "1"),
    "Table 3.2": ("Table", "_RefTable32", "3", "2"),
    "Table 4.1": ("Table", "_RefTable41", "4", "1"),
    "Table 5.1": ("Table", "_RefTable51", "5", "1"),
    "Table 5.2": ("Table", "_RefTable52", "5", "2"),
    "Table 5.3": ("Table", "_RefTable53", "5", "3"),
    "Figure 5.1": ("Figure", "_RefFigure51", "5", "1"),
    "Figure 5.2": ("Figure", "_RefFigure52", "5", "2"),
    "Figure 5.3": ("Figure", "_RefFigure53", "5", "3"),
}


def max_bookmark_id(root):
    ids = [int(el.get(qn("w:id"))) for el in root.iter(W + "bookmarkStart") if el.get(qn("w:id"), "").isdigit()]
    return max(ids) if ids else 0


class Ids:
    def __init__(self, start):
        self.n = start

    def next(self):
        self.n += 1
        return str(self.n)


def rpr(size_half_points=22, italic=False, bold=False, vanish=False, fonts=True):
    pr = OxmlElement("w:rPr")
    if fonts:
        rf = OxmlElement("w:rFonts")
        rf.set(qn("w:ascii"), "Times New Roman")
        rf.set(qn("w:hAnsi"), "Times New Roman")
        rf.set(qn("w:cs"), "Times New Roman")
        pr.append(rf)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size_half_points))
    pr.append(sz)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(size_half_points))
    pr.append(szcs)
    if bold:
        pr.append(OxmlElement("w:b"))
    if italic:
        pr.append(OxmlElement("w:i"))
    if vanish:
        pr.append(OxmlElement("w:vanish"))
    return pr


def run(text, props):
    r = OxmlElement("w:r")
    r.append(copy.deepcopy(props))
    t = OxmlElement("w:t")
    if text[:1].isspace() or text[-1:].isspace():
        t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def field(instr, cached, props, bookmark=None):
    """Return elements for one Word field, optionally wrapped in a bookmark."""
    bits = []

    def add_run(node):
        r = OxmlElement("w:r")
        r.append(copy.deepcopy(props))
        r.append(node)
        bits.append(r)

    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    begin.set(qn("w:dirty"), "true")
    add_run(begin)
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    add_run(instr_el)
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    add_run(sep)
    if cached is not None:
        bits.append(run(cached, props))
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    add_run(end)
    if bookmark:
        start = OxmlElement("w:bookmarkStart")
        start.set(qn("w:id"), bookmark[0])
        start.set(qn("w:name"), bookmark[1])
        finish = OxmlElement("w:bookmarkEnd")
        finish.set(qn("w:id"), bookmark[0])
        return [start, *bits, finish]
    return bits


def insert_after(anchor, elements):
    cursor = anchor
    for el in elements:
        cursor.addnext(el)
        cursor = el
    return cursor


def chapter_number(text):
    match = re.match(r"^(?:Chapter\s+)?(\d+)\b", text.strip())
    if not match:
        return None
    if text.strip().startswith("Appendix"):
        return None
    return int(match.group(1))


def configure_styles(document):
    title = document.styles["Title"]
    title.font.name = "Times New Roman"
    title.font.size = Pt(16)
    title.font.bold = True
    title.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    title.font.italic = False
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(12)
    title.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    caption = document.styles["Caption"]
    caption.font.name = "Times New Roman"
    caption.font.size = Pt(11)
    caption.font.italic = True
    caption.font.bold = False
    caption.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
    caption.paragraph_format.space_before = Pt(6)
    caption.paragraph_format.space_after = Pt(8)
    caption.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    for style_name in ("TOC 1", "TOC 2", "Table of Figures"):
        try:
            style = document.styles[style_name]
        except KeyError:
            continue
        style.font.name = "Times New Roman"
        style.font.size = Pt(11)
        style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        style.paragraph_format.tab_stops.add_tab_stop(Cm(16.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)


def mark_title(document):
    target = "An Explainable Machine Learning Framework for Detecting Abnormal Stock-market Price and Trading-Volume Behaviour Before UK Takeover Announcements"
    for para in document.paragraphs:
        if para.text.strip() == target:
            para.style = document.styles["Title"]
            break


def add_chapter_sequences(document):
    props = rpr(vanish=True)
    for para in document.paragraphs:
        if para.style.name != "Heading 1":
            continue
        number = chapter_number(para.text)
        if number is None or number > 7:
            continue
        ppr = para._p.find(W + "pPr")
        bits = field(f" SEQ Chapter \\r {number} \\h ", str(number), props)
        insert_after(ppr, bits)


def caption_paragraphs(document):
    """Body captions only: those after the first real chapter heading."""
    seen_chapter = False
    found = []
    for para in document.paragraphs:
        if para.style.name == "Heading 1" and "1. Introduction" in para.text:
            seen_chapter = True
        if not seen_chapter:
            continue
        match = re.match(r"^(Table|Figure)\s+(\d+\.\d+)\.\s+(.+)$", para.text.strip(), re.S)
        if not match:
            continue
        key = f"{match.group(1)} {match.group(2)}"
        if key not in CAPTIONS:
            continue
        found.append((para, key, match.group(3).strip()))
    return found


def replace_caption(para, key, description, ids):
    label, bookmark, chapter, seq = CAPTIONS[key]
    seq_name = "Table" if label == "Table" else "Figure"
    p = para._p
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    ppr = p.find(W + "pPr")
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p.insert(0, ppr)
    # Caption style.
    pstyle = ppr.find(W + "pStyle")
    if pstyle is None:
        pstyle = OxmlElement("w:pStyle")
        ppr.insert(0, pstyle)
    pstyle.set(qn("w:val"), "Caption")
    props = rpr(italic=True)
    bid = ids.next()
    number_bits = []
    number_bits.append(run(f"{label} ", props))
    number_bits.extend(field(" SEQ Chapter \\c ", chapter, props))
    number_bits.append(run(".", props))
    if seq == "1":
        number_field = f" SEQ {seq_name} \\r 1 \\* ARABIC "
    else:
        number_field = f" SEQ {seq_name} \\* ARABIC "
    number_bits.extend(field(number_field, seq, props))
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), bid)
    start.set(qn("w:name"), bookmark)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), bid)
    cursor = insert_after(ppr, [start, *number_bits, end])
    insert_after(cursor, [run(". " + description, props)])


def delete_manual_lists(document):
    seen_chapter = False
    remove = []
    for para in document.paragraphs:
        if para.style.name == "Heading 1" and "Introduction" in para.text:
            seen_chapter = True
        if seen_chapter:
            continue
        text = para.text.strip()
        if text.startswith("Table ") or text.startswith("Figure "):
            remove.append(para._p)
        elif text.startswith("This list is typed") or text.startswith("This list is not a Word") or text.startswith("The three figures are the saved"):
            remove.append(para._p)
    for el in remove:
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
    return len(remove)


def insert_list_fields(document):
    specs = {
        "List of tables": ' TOC \\h \\z \\c "Table" ',
        "List of figures": ' TOC \\h \\z \\c "Figure" ',
    }
    props = rpr()
    for para in document.paragraphs:
        instr = specs.get(para.text.strip())
        if instr is None or para.style.name != "Heading 1":
            continue
        bits = field(instr, "Update this field in Word to show the list, page numbers and links.", props)
        new_p = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:line"), "360")
        spacing.set(qn("w:lineRule"), "auto")
        spacing.set(qn("w:after"), "160")
        ppr.append(spacing)
        new_p.append(ppr)
        for bit in bits:
            new_p.append(bit)
        para._p.addnext(new_p)


def refresh_contents_field(document):
    for el in document.element.iter(W + "instrText"):
        if el.text and "TOC" in el.text and "\\c" not in el.text:
            el.text = ' TOC \\o "1-3" \\h \\z \\u '
            # mark the begin field dirty if present in the same paragraph
            parent = el.getparent().getparent()
            for fld in parent.iter(W + "fldChar"):
                if fld.get(qn("w:fldCharType")) == "begin":
                    fld.set(qn("w:dirty"), "true")


def replace_cross_references(document):
    """Replace plain-text mentions that point at a real caption. Leave caption fields alone."""
    props = rpr()
    replaced = 0
    # Longer keys first so 5.10 would not be an issue; our keys are fixed length.
    keys = sorted(CAPTIONS, key=len, reverse=True)
    for para in list(document.paragraphs):
        if para.style is not None and para.style.name == "Caption":
            continue
        for t_el in list(para._p.iter(W + "t")):
            if t_el.getparent().tag == W + "r" and ancestor_is_hyperlink(t_el):
                continue
            if ancestor_is_hyperlink(t_el):
                continue
            text = t_el.text or ""
            if not any(key in text for key in keys):
                continue
            # Split this text node around the first matching key, repeat.
            parent_r = t_el.getparent()
            while True:
                found = None
                for key in keys:
                    pos = (t_el.text or "").find(key)
                    if pos >= 0:
                        found = (pos, key)
                        break
                if not found:
                    break
                pos, key = found
                label, bookmark, _chapter, _seq = CAPTIONS[key]
                before = t_el.text[:pos]
                after = t_el.text[pos + len(key):]
                t_el.text = before
                if before[:1].isspace() or before[-1:].isspace():
                    t_el.set(qn("xml:space"), "preserve")
                local_props = copy_rpr(parent_r)
                ref_bits = field(f" REF {bookmark} \\h ", key, local_props if local_props is not None else props)
                cursor = parent_r
                for bit in ref_bits:
                    cursor.addnext(bit)
                    cursor = bit
                if after:
                    new_r = OxmlElement("w:r")
                    existing = parent_r.find(W + "rPr")
                    if existing is not None:
                        new_r.append(copy.deepcopy(existing))
                    new_t = OxmlElement("w:t")
                    if after[:1].isspace() or after[-1:].isspace():
                        new_t.set(qn("xml:space"), "preserve")
                    new_t.text = after
                    new_r.append(new_t)
                    cursor.addnext(new_r)
                    t_el = new_t
                    parent_r = new_r
                else:
                    break
                replaced += 1
    return replaced


def ancestor_is_hyperlink(el):
    node = el
    while node is not None:
        if node.tag == W + "hyperlink":
            return True
        node = node.getparent()
    return False


def copy_rpr(run_el):
    found = run_el.find(W + "rPr")
    return copy.deepcopy(found) if found is not None else None


def main():
    shutil.copy(SRC, DST)
    document = Document(DST)
    configure_styles(document)
    mark_title(document)
    ids = Ids(max_bookmark_id(document.element))
    add_chapter_sequences(document)
    captions = caption_paragraphs(document)
    if len(captions) != 9:
        raise SystemExit(f"Expected 9 body captions, found {len(captions)}: {[c[1] for c in captions]}")
    for para, key, description in captions:
        replace_caption(para, key, description, ids)
    removed = delete_manual_lists(document)
    insert_list_fields(document)
    refresh_contents_field(document)
    replaced = replace_cross_references(document)
    document.save(DST)
    print("captions", len(captions))
    print("removed_manual", removed)
    print("cross_refs", replaced)


if __name__ == "__main__":
    main()
