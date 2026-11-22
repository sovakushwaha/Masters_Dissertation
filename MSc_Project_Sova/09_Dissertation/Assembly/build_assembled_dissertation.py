#!/usr/bin/env python3
"""Assemble the working dissertation. Does not edit the chapter drafts."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from docx.table import Table

ROOT = Path(__file__).resolve().parents[2]
DRAFTS = ROOT / "09_Dissertation" / "Working_Drafts"
OUT = ROOT / "09_Dissertation" / "Assembly"
FIG = ROOT / "07_Figures"

CHAPTERS = [
    DRAFTS / "Chapter_1_Introduction_Draft_v2.md",
    DRAFTS / "CHAPTER_2_LITERATURE_REVIEW_WORKING_DRAFT.md",
    DRAFTS / "CHAPTER_3_RESEARCH_DESIGN_UPDATED_WORKING_DRAFT.md",
    DRAFTS / "CHAPTER_4_IMPLEMENTATION_CONCISE_DRAFT.md",
    DRAFTS / "CHAPTER_5_TESTING_RESULTS_EVALUATION_WORKING_DRAFT.md",
    DRAFTS / "CHAPTER_6_DISCUSSION_WORKING_DRAFT.md",
    DRAFTS / "CHAPTER_7_CONCLUSION_FUTURE_WORK_WORKING_DRAFT.md",
]

# Longest match first. Anchor is the bibliography bookmark.
CITATIONS = [
    ("Cao, Chen and Griffin, 2005, pp. 1106–1107", "cao2005"),
    ("Cao, Chen and Griffin, 2005, pp. 1107–1108", "cao2005"),
    ("Cao, Chen and Griffin, 2005, pp. 1078–1080", "cao2005"),
    ("Cao, Chen and Griffin, 2005, pp. 1075, 1107–1108", "cao2005"),
    ("Cao, Chen and Griffin, 2005, p. 1075", "cao2005"),
    ("Cao, Chen and Griffin (2005, pp. 1106–1107)", "cao2005"),
    ("Cao, Chen and Griffin (2005, pp. 1107–1108)", "cao2005"),
    ("Cao, Chen and Griffin (2005, pp. 1078–1080)", "cao2005"),
    ("Cao, Chen and Griffin (2005, pp. 1075, 1107–1108)", "cao2005"),
    ("Cao, Chen and Griffin (2005, p. 1075)", "cao2005"),
    ("Cao, Chen and Griffin (2005)", "cao2005"),
    ("Cao, Chen and Griffin, 2005", "cao2005"),
    ("Panetsidou, Synapis and Tsalavoutas (2022)", "panetsidou2022"),
    ("Panetsidou, Synapis and Tsalavoutas, 2022", "panetsidou2022"),
    ("Jayaraman, Frye and Sabherwal (2001)", "jayaraman2001"),
    ("Jayaraman, Frye and Sabherwal, 2001", "jayaraman2001"),
    ("Holland and Hodgkinson (1994)", "holland1994"),
    ("Holland and Hodgkinson, 1994", "holland1994"),
    ("Jarrell and Poulsen (1989)", "jarrell1989"),
    ("Jarrell and Poulsen, 1989", "jarrell1989"),
    ("Financial Conduct Authority (2026)", "fca2026"),
    ("Financial Conduct Authority, 2026", "fca2026"),
    ("The Financial Conduct Authority (2026)", "fca2026"),
    ("The FCA (2026)", "fca2026"),
    ("Liu, Ting and Zhou (2008)", "liu2008"),
    ("Liu, Ting and Zhou, 2008", "liu2008"),
    ("Crépey et al. (2022)", "crepey2022"),
    ("Crépey et al., 2022", "crepey2022"),
    ("Mazzarisi et al. (2024)", "mazzarisi2024"),
    ("Mazzarisi et al., 2024", "mazzarisi2024"),
    ("Mazzarisi et al. (2022)", "mazzarisi2022"),
    ("Mazzarisi et al., 2022", "mazzarisi2022"),
    ("The Takeover Panel (no date)", "panelnd"),
    ("The Takeover Panel, no date", "panelnd"),
    ("LiveCharts (no date)", "livechartsnd"),
    ("LiveCharts, no date", "livechartsnd"),
    ("yfinance (no date)", "yfinancend"),
    ("yfinance, no date", "yfinancend"),
    ("Meulbroek (1992)", "meulbroek1992"),
    ("Meulbroek, 1992", "meulbroek1992"),
    ("Murray (1994)", "murray1994"),
    ("Murray, 1994", "murray1994"),
]

REFERENCES = [
    {
        "id": "cao2005",
        "bib": "cao2005",
        "harvard": "Cao, C., Chen, Z. and Griffin, J.M. (2005) ‘Informational content of option volume prior to takeovers’, The Journal of Business, 78(3), pp. 1073–1109. Available at: https://doi.org/10.1086/429654.",
        "url": "https://doi.org/10.1086/429654",
        "url_label": "https://doi.org/10.1086/429654",
        "note": "The published article was read. Printed pages run from 1073 to 1109.",
        "entry_type": "article",
        "authors": "Cao, Charles and Chen, Zhi and Griffin, John M.",
        "year": "2005",
        "title": "Informational content of option volume prior to takeovers",
        "journal": "The Journal of Business",
        "volume": "78",
        "number": "3",
        "pages": "1073--1109",
        "doi": "10.1086/429654",
    },
    {
        "id": "crepey2022",
        "bib": "crepey2022arxiv",
        "harvard_prefix": "Crépey, S., Lehdili, N., Madhar, N. and Thomas, M. (2022) ",
        "harvard_title": "Anomaly detection on financial time series by principal component analysis and neural networks",
        "harvard_suffix": ". arXiv:2209.11686v2. Available at: https://arxiv.org/abs/2209.11686 (Accessed: 12 November 2026).",
        "url": "https://arxiv.org/abs/2209.11686",
        "url_label": "https://arxiv.org/abs/2209.11686",
        "note": "This preprint, dated 26 October 2022, is the text that was read. The journal PDF was not opened. The journal version is Algorithms, 15(10), article 385, https://doi.org/10.3390/a15100385. Its title uses “in” where the preprint uses “on”.",
        "entry_type": "misc",
        "authors": "Crépey, Stéphane and Lehdili, Noureddine and Madhar, Nassim and Thomas, Maud",
        "year": "2022",
        "title": "Anomaly detection on financial time series by principal component analysis and neural networks",
        "doi": "",
        "eprint": "2209.11686",
        "archiveprefix": "arXiv",
        "url_field": "https://arxiv.org/abs/2209.11686",
    },
    {
        "id": "fca2026",
        "bib": "fca2026",
        "harvard_prefix": "Financial Conduct Authority (2026) ",
        "harvard_title": "Abnormal trading volume ratio",
        "harvard_suffix": ". Available at: https://www.fca.org.uk/data/abnormal-trading-volume-ratio (Accessed: 12 November 2026).",
        "url": "https://www.fca.org.uk/data/abnormal-trading-volume-ratio",
        "url_label": "https://www.fca.org.uk/data/abnormal-trading-volume-ratio",
        "note": "The webpage was read. It was last updated on 6 January 2026. The project test is FCA-inspired and is not the FCA’s own statistic.",
        "entry_type": "misc",
        "authors": "{Financial Conduct Authority}",
        "year": "2026",
        "title": "Abnormal trading volume ratio",
        "url_field": "https://www.fca.org.uk/data/abnormal-trading-volume-ratio",
    },
    {
        "id": "holland1994",
        "bib": "holland1994",
        "harvard": "Holland, K.M. and Hodgkinson, L. (1994) ‘The pre-announcement share price behaviour of UK takeover targets’, Journal of Business Finance & Accounting, 21(4), pp. 467–490. Available at: https://doi.org/10.1111/j.1468-5957.1994.tb00331.x.",
        "url": "https://doi.org/10.1111/j.1468-5957.1994.tb00331.x",
        "url_label": "https://doi.org/10.1111/j.1468-5957.1994.tb00331.x",
        "note": "The publisher abstract was visible on 12 November 2026. The article was not opened.",
        "entry_type": "article",
        "authors": "Holland, K. M. and Hodgkinson, L.",
        "year": "1994",
        "title": "The pre-announcement share price behaviour of UK takeover targets",
        "journal": "Journal of Business Finance & Accounting",
        "volume": "21",
        "number": "4",
        "pages": "467--490",
        "doi": "10.1111/j.1468-5957.1994.tb00331.x",
    },
    {
        "id": "jarrell1989",
        "bib": "jarrell1989",
        "harvard": "Jarrell, G.A. and Poulsen, A.B. (1989) ‘Stock trading before the announcement of tender offers: insider trading or market anticipation?’, The Journal of Law, Economics, and Organization, 5(2), pp. 225–248. Available at: https://doi.org/10.1093/oxfordjournals.jleo.a036969.",
        "url": "https://doi.org/10.1093/oxfordjournals.jleo.a036969",
        "url_label": "https://doi.org/10.1093/oxfordjournals.jleo.a036969",
        "note": "Bibliographic details were checked. No abstract and no full text were available. The article was not read.",
        "entry_type": "article",
        "authors": "Jarrell, Gregg A. and Poulsen, Annette B.",
        "year": "1989",
        "title": "Stock trading before the announcement of tender offers: insider trading or market anticipation?",
        "journal": "The Journal of Law, Economics, and Organization",
        "volume": "5",
        "number": "2",
        "pages": "225--248",
        "doi": "10.1093/oxfordjournals.jleo.a036969",
    },
    {
        "id": "jayaraman2001",
        "bib": "jayaraman2001",
        "harvard": "Jayaraman, N., Frye, M.B. and Sabherwal, S. (2001) ‘Informed trading around merger announcements: an empirical test using transaction volume and open interest in options market’, Financial Review, 36(2), pp. 45–74. Available at: https://doi.org/10.1111/j.1540-6288.2001.tb00010.x.",
        "url": "https://doi.org/10.1111/j.1540-6288.2001.tb00010.x",
        "url_label": "https://doi.org/10.1111/j.1540-6288.2001.tb00010.x",
        "note": "The repository abstract at https://stars.library.ucf.edu/scopus2000/358 was read on 12 November 2026. The article PDF was not available.",
        "entry_type": "article",
        "authors": "Jayaraman, Narayanan and Frye, Melissa B. and Sabherwal, Sanjiv",
        "year": "2001",
        "title": "Informed trading around merger announcements: an empirical test using transaction volume and open interest in options market",
        "journal": "Financial Review",
        "volume": "36",
        "number": "2",
        "pages": "45--74",
        "doi": "10.1111/j.1540-6288.2001.tb00010.x",
    },
    {
        "id": "liu2008",
        "bib": "liu2008",
        "harvard": "Liu, F.T., Ting, K.M. and Zhou, Z.-H. (2008) ‘Isolation forest’, 2008 Eighth IEEE International Conference on Data Mining, Pisa, Italy, 15–19 December, pp. 413–422. Los Alamitos: IEEE. Available at: https://doi.org/10.1109/ICDM.2008.17.",
        "url": "https://cs.nju.edu.cn/zhouzh/zhouzh.files/publication/icdm08b.pdf",
        "url_label": "https://cs.nju.edu.cn/zhouzh/zhouzh.files/publication/icdm08b.pdf",
        "note": "The text read was the author PDF at the link above (Accessed: 12 November 2026). The IEEE PDF was not opened, so page pinpoints follow the author text. The DOI https://doi.org/10.1109/ICDM.2008.17 identifies the conference paper.",
        "entry_type": "inproceedings",
        "authors": "Liu, Fei Tony and Ting, Kai Ming and Zhou, Zhi-Hua",
        "year": "2008",
        "title": "Isolation forest",
        "booktitle": "2008 Eighth IEEE International Conference on Data Mining",
        "pages": "413--422",
        "doi": "10.1109/ICDM.2008.17",
        "url_field": "https://cs.nju.edu.cn/zhouzh/zhouzh.files/publication/icdm08b.pdf",
    },
    {
        "id": "livechartsnd",
        "bib": "livechartsnd",
        "harvard_prefix": "LiveCharts (no date) ",
        "harvard_title": "Tesco - (TSCO) historic share price data",
        "harvard_suffix": ". Available at: https://www.livecharts.co.uk/share_prices/historic-data-TSCO (Accessed: 11 November 2026).",
        "url": "https://www.livecharts.co.uk/share_prices/historic-data-TSCO",
        "url_label": "https://www.livecharts.co.uk/share_prices/historic-data-TSCO",
        "note": "Cited for the provider description of the historic-price pages. The page does not define the volume column as shares traded.",
        "entry_type": "misc",
        "authors": "{LiveCharts}",
        "year": "",
        "title": "Tesco - (TSCO) historic share price data",
        "url_field": "https://www.livecharts.co.uk/share_prices/historic-data-TSCO",
    },
    {
        "id": "mazzarisi2022",
        "bib": "mazzarisi2022",
        "harvard_prefix": "Mazzarisi, P., Ravagnani, A., Deriu, P., Lillo, F., Medda, F. and Russo, A. (2022) ",
        "harvard_title": "A machine learning approach to support decision in insider trading detection",
        "harvard_suffix": ". Quaderni FinTech no. 11. Rome: Commissione Nazionale per le Società e la Borsa. Available at: https://www.consob.it/documents/1912911/1933915/FinTech_11.pdf/eebb010d-e5e8-9f75-9e77-b2a1407e418f (Accessed: 12 November 2026).",
        "url": "https://www.consob.it/documents/1912911/1933915/FinTech_11.pdf/eebb010d-e5e8-9f75-9e77-b2a1407e418f",
        "url_label": "https://www.consob.it/documents/1912911/1933915/FinTech_11.pdf/eebb010d-e5e8-9f75-9e77-b2a1407e418f",
        "note": "This Consob working paper is the Mazzarisi text used in Chapters 2, 3 and 6. It was not compared line by line with arXiv:2212.05912v1, which was also opened.",
        "entry_type": "techreport",
        "authors": "Mazzarisi, Piero and Ravagnani, Adele and Deriu, Paola and Lillo, Fabrizio and Medda, Francesca and Russo, Antonio",
        "year": "2022",
        "title": "A machine learning approach to support decision in insider trading detection",
        "institution": "Commissione Nazionale per le Società e la Borsa",
        "number": "Quaderni FinTech 11",
        "url_field": "https://www.consob.it/documents/1912911/1933915/FinTech_11.pdf/eebb010d-e5e8-9f75-9e77-b2a1407e418f",
    },
    {
        "id": "mazzarisi2024",
        "bib": "mazzarisi2024",
        "harvard": "Mazzarisi, P., Ravagnani, A., Deriu, P., Lillo, F., Medda, F. and Russo, A. (2024) ‘A machine learning approach to support decision in insider trading detection’, EPJ Data Science, 13, article 66. Available at: https://doi.org/10.1140/epjds/s13688-024-00500-2.",
        "url": "https://doi.org/10.1140/epjds/s13688-024-00500-2",
        "url_label": "https://doi.org/10.1140/epjds/s13688-024-00500-2",
        "note": "Chapter 1 cites this journal article. The 2024 PDF was not opened. Later chapters use the 2022 Consob working paper for claims about the study, and they say so. “Article 66” is the article number, not a printed page.",
        "entry_type": "article",
        "authors": "Mazzarisi, Piero and Ravagnani, Adele and Deriu, Paola and Lillo, Fabrizio and Medda, Francesca and Russo, Antonio",
        "year": "2024",
        "title": "A machine learning approach to support decision in insider trading detection",
        "journal": "EPJ Data Science",
        "volume": "13",
        "pages": "66",
        "doi": "10.1140/epjds/s13688-024-00500-2",
    },
    {
        "id": "meulbroek1992",
        "bib": "meulbroek1992",
        "harvard": "Meulbroek, L.K. (1992) ‘An empirical analysis of illegal insider trading’, The Journal of Finance, 47(5), pp. 1661–1699. Available at: https://doi.org/10.1111/j.1540-6261.1992.tb04679.x.",
        "url": "https://doi.org/10.1111/j.1540-6261.1992.tb04679.x",
        "url_label": "https://doi.org/10.1111/j.1540-6261.1992.tb04679.x",
        "note": "The abstract on the DOI record was visible on 12 November 2026. The article was not opened.",
        "entry_type": "article",
        "authors": "Meulbroek, Lisa K.",
        "year": "1992",
        "title": "An empirical analysis of illegal insider trading",
        "journal": "The Journal of Finance",
        "volume": "47",
        "number": "5",
        "pages": "1661--1699",
        "doi": "10.1111/j.1540-6261.1992.tb04679.x",
    },
    {
        "id": "murray1994",
        "bib": "murray1994",
        "harvard": "Murray, P.G. (1994) ‘Pre-announcement share price run-ups and abnormal trading volume in takeover target’s shares: a test of the market speculation hypothesis’, Pacific-Basin Finance Journal, 2(2–3), pp. 319–348. Available at: https://doi.org/10.1016/0927-538X(94)90023-X.",
        "url": "https://doi.org/10.1016/0927-538X(94)90023-X",
        "url_label": "https://doi.org/10.1016/0927-538X(94)90023-X",
        "note": "The publisher abstract was visible on 12 November 2026. The article was not opened.",
        "entry_type": "article",
        "authors": "Murray, Paul G.",
        "year": "1994",
        "title": "Pre-announcement share price run-ups and abnormal trading volume in takeover target's shares: a test of the market speculation hypothesis",
        "journal": "Pacific-Basin Finance Journal",
        "volume": "2",
        "number": "2--3",
        "pages": "319--348",
        "doi": "10.1016/0927-538X(94)90023-X",
    },
    {
        "id": "panetsidou2022",
        "bib": "panetsidou2022",
        "harvard": "Panetsidou, S., Synapis, A. and Tsalavoutas, I. (2022) ‘Price run-ups and insider trading laws under different regulatory environments’, Review of Quantitative Finance and Accounting, 59(2), pp. 601–639. Available at: https://doi.org/10.1007/s11156-022-01052-0.",
        "url": "https://eprints.gla.ac.uk/265920/2/265920.pdf",
        "url_label": "https://eprints.gla.ac.uk/265920/2/265920.pdf",
        "note": "The text read was the University of Glasgow accepted manuscript at the link above (Accessed: 12 November 2026). The cover says the published version may differ. The published PDF was not opened. The DOI https://doi.org/10.1007/s11156-022-01052-0 identifies the journal article.",
        "entry_type": "article",
        "authors": "Panetsidou, Styliani and Synapis, Angelos and Tsalavoutas, Ioannis",
        "year": "2022",
        "title": "Price run-ups and insider trading laws under different regulatory environments",
        "journal": "Review of Quantitative Finance and Accounting",
        "volume": "59",
        "number": "2",
        "pages": "601--639",
        "doi": "10.1007/s11156-022-01052-0",
        "url_field": "https://eprints.gla.ac.uk/265920/2/265920.pdf",
    },
    {
        "id": "panelnd",
        "bib": "takeoverpanelnd",
        "harvard_prefix": "The Takeover Panel (no date) ",
        "harvard_title": "Transaction statistics",
        "harvard_suffix": ". Available at: https://www.thetakeoverpanel.org.uk/communications/transaction-statistics (Accessed: 12 November 2026).",
        "url": "https://www.thetakeoverpanel.org.uk/communications/transaction-statistics",
        "url_label": "https://www.thetakeoverpanel.org.uk/communications/transaction-statistics",
        "note": "The page was opened. The six local annual workbooks are the event files actually used.",
        "entry_type": "misc",
        "authors": "{The Takeover Panel}",
        "year": "",
        "title": "Transaction statistics",
        "url_field": "https://www.thetakeoverpanel.org.uk/communications/transaction-statistics",
    },
    {
        "id": "yfinancend",
        "bib": "yfinancend",
        "harvard_prefix": "yfinance (no date) ",
        "harvard_title": "yfinance.download",
        "harvard_suffix": ". Available at: https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html (Accessed: 12 November 2026).",
        "url": "https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html",
        "url_label": "https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html",
        "note": "Cited only as the collection route named in the specification. It is not the source of the 177 modelled series.",
        "entry_type": "misc",
        "authors": "{yfinance}",
        "year": "",
        "title": "yfinance.download",
        "url_field": "https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html",
    },
]


def set_run_font(run, name, size, bold=False, italic=False, color=None):
    run.bold = bold
    run.italic = italic
    run.font.name = name
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(attr), name)


def shade_cell(cell, hex_color):
    tc = cell._tc
    tcpr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    shd.set(qn("w:val"), "clear")
    tcpr.append(shd)


def add_bookmark(paragraph, name, bookmark_id):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def add_internal_link(paragraph, text, anchor, size=11, bold=False, italic=False):
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("w:anchor"), anchor)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rstyle = OxmlElement("w:rStyle")
    rstyle.set(qn("w:val"), "Hyperlink")
    rpr.append(rstyle)
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), "Times New Roman")
    fonts.set(qn("w:hAnsi"), "Times New Roman")
    rpr.append(fonts)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size * 2))
    rpr.append(sz)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(size * 2))
    rpr.append(szcs)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    run.append(t)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def add_external_link(paragraph, text, url, size=11, italic=False):
    part = paragraph.part
    rel_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), "Times New Roman")
    fonts.set(qn("w:hAnsi"), "Times New Roman")
    rpr.append(fonts)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size * 2))
    rpr.append(sz)
    if italic:
        rpr.append(OxmlElement("w:i"))
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    run.append(t)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def add_page_field(paragraph):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)
    set_run_font(run, "Times New Roman", 11)


def add_toc_field(paragraph):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = r' TOC \o "1-2" \h \z \u '
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "Open this document in Word and update fields to fill the table of contents."
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(text)
    run._r.append(fld_end)
    set_run_font(run, "Times New Roman", 11)


def style_paragraph(paragraph, size=11, after=8, before=0, center=False, italic=False):
    pf = paragraph.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_after = Pt(after)
    pf.space_before = Pt(before)
    if center:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in paragraph.runs:
        set_run_font(run, "Times New Roman", size, italic=italic or run.italic, bold=run.bold)


def add_plain_run(paragraph, text, size=11, bold=False, italic=False):
    if text == "":
        return
    run = paragraph.add_run(text)
    set_run_font(run, "Times New Roman", size, bold=bold, italic=italic)


def split_citations(text):
    pieces = [(text, None)]
    for needle, anchor in CITATIONS:
        new_pieces = []
        for chunk, existing in pieces:
            if existing is not None or needle not in chunk:
                new_pieces.append((chunk, existing))
                continue
            parts = chunk.split(needle)
            for i, part in enumerate(parts):
                if part:
                    new_pieces.append((part, None))
                if i < len(parts) - 1:
                    new_pieces.append((needle, anchor))
        pieces = new_pieces
    return pieces


def add_marked_text(paragraph, text, size=11, bold=False, italic=False):
    """Render *italic* and **bold** markers, then link known citations."""
    pattern = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            write_cited(paragraph, text[pos:match.start()], size, bold, italic)
        token = match.group(0)
        if token.startswith("**"):
            write_cited(paragraph, token[2:-2], size, True, italic)
        else:
            write_cited(paragraph, token[1:-1], size, bold, True)
        pos = match.end()
    if pos < len(text):
        write_cited(paragraph, text[pos:], size, bold, italic)


def write_cited(paragraph, text, size, bold, italic):
    for chunk, anchor in split_citations(text):
        if anchor:
            add_internal_link(paragraph, chunk, anchor, size=size, bold=bold, italic=italic)
        else:
            add_plain_run(paragraph, chunk, size=size, bold=bold, italic=italic)


def body_paragraph(document, text, size=11, after=8, center=False, italic=False, bold=False):
    paragraph = document.add_paragraph()
    style_paragraph(paragraph, size=size, after=after, center=center)
    add_marked_text(paragraph, text, size=size, bold=bold, italic=italic)
    return paragraph


def heading(document, text, level):
    paragraph = document.add_heading(text, level=level)
    for run in paragraph.runs:
        set_run_font(run, "Arial", 16 if level == 1 else 13, bold=True)
    paragraph.paragraph_format.space_before = Pt(16 if level == 1 else 12)
    paragraph.paragraph_format.space_after = Pt(8)
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    return paragraph


def add_table(document, rows):
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.text = ""
            p = cell.paragraphs[0]
            add_marked_text(p, value, size=10, bold=(r == 0))
            for run in p.runs:
                set_run_font(run, "Times New Roman", 10, bold=(r == 0 or run.bold))
            if r == 0:
                shade_cell(cell, "E7EEF5")
    document.add_paragraph()
    return table


def parse_table(block):
    rows = []
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    width = max(len(r) for r in rows)
    return [r + [""] * (width - len(r)) for r in rows]


def resolve_image(raw):
    name = raw.strip()
    if name.startswith("../../07_Figures/"):
        path = FIG / name.split("07_Figures/", 1)[1]
    else:
        path = (DRAFTS / name).resolve()
    return path


def blocks_for(path):
    text = path.read_text()
    # Stop before a chapter reference list or the non-submission note.
    text = re.split(r"\n## References\b|\n## Researcher review notes", text)[0]
    chunks = re.split(r"\n\s*\n", text.strip())
    kept = []
    for chunk in chunks:
        stripped = chunk.strip()
        if not stripped:
            continue
        if stripped.startswith("Internal ") or "This is not submission text" in stripped[:400]:
            continue
        kept.append(stripped)
    return kept


UNCAPTIONED = {
    "Reason for the hold": "Table 3.1. Reasons the 112 queued cases were not in the first model run. The source draft presents this table without a number. The counts are those in the draft.",
    "Role": "Table 3.2. Sessions in the event-centred window. The source draft presents this table without a number.",
}

ITALIC_TITLES = [
    "The Journal of Business",
    "Journal of Business Finance & Accounting",
    "The Journal of Law, Economics, and Organization",
    "Financial Review",
    "The Journal of Finance",
    "Pacific-Basin Finance Journal",
    "Review of Quantitative Finance and Accounting",
    "EPJ Data Science",
    "2008 Eighth IEEE International Conference on Data Mining",
]


def add_with_italics_and_links(paragraph, text, size=11):
    """Plain reference text, with known publication titles in italics and http addresses linked."""
    pattern = re.compile(r"(https?://[^\s]+|" + "|".join(re.escape(t) for t in ITALIC_TITLES) + r")")
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            add_plain_run(paragraph, text[pos:match.start()], size=size)
        token = match.group(0)
        if token.startswith("http"):
            url = token.rstrip(").,")
            add_external_link(paragraph, url, url, size=size)
            tail = token[len(url):]
            if tail:
                add_plain_run(paragraph, tail, size=size)
        else:
            add_plain_run(paragraph, token, size=size, italic=True)
        pos = match.end()
    if pos < len(text):
        add_plain_run(paragraph, text[pos:], size=size)


def render_chapter(document, path, stats):
    for block in blocks_for(path):
        if block.startswith("# "):
            heading(document, block[2:].strip(), 1)
            stats["words"] += len(block[2:].split())
            continue
        if block.startswith("## "):
            heading(document, block[3:].strip(), 2)
            stats["words"] += len(block[3:].split())
            continue
        if block.startswith("!["):
            match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", block)
            if not match:
                body_paragraph(document, block)
                continue
            image = resolve_image(match.group(2))
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = paragraph.add_run()
            run.add_picture(str(image), width=Inches(6.0))
            stats["figures"].append(match.group(1))
            continue
        lines = block.splitlines()
        if lines and all(line.strip().startswith("|") for line in lines if line.strip()):
            rows = parse_table(block)
            caption = UNCAPTIONED.get(rows[0][0])
            if caption:
                body_paragraph(document, caption, bold=True, after=4)
                stats["captions"].append(caption)
                stats["words"] += len(caption.split())
            add_table(document, rows)
            stats["words"] += len(re.sub(r"[|*]", " ", block).split())
            continue
        if lines and all(line.strip().startswith("- ") for line in lines):
            for line in lines:
                paragraph = document.add_paragraph(style="List Bullet")
                style_paragraph(paragraph)
                add_marked_text(paragraph, line.strip()[2:])
                stats["words"] += len(line.split())
            continue
        if lines and all(re.match(r"\d+\.\s", line.strip()) for line in lines):
            for line in lines:
                paragraph = document.add_paragraph()
                style_paragraph(paragraph)
                add_marked_text(paragraph, line.strip())
                stats["words"] += len(line.split())
            continue
        caption = block.startswith("**Table ") or block.startswith("**Figure ") or block.startswith("*Source:")
        paragraph = body_paragraph(document, block, italic=block.startswith("*") and block.endswith("*") and not block.startswith("**"))
        if caption and block.startswith("**"):
            stats["captions"].append(re.sub(r"\*+", "", block.split("**", 2)[-1] if False else block))
        stats["words"] += len(re.sub(r"[*]", "", block).split())


def write_reference(document, ref, bookmark_ids):
    paragraph = document.add_paragraph()
    style_paragraph(paragraph, after=2)
    paragraph.paragraph_format.left_indent = Cm(1.25)
    paragraph.paragraph_format.first_line_indent = Cm(-1.25)
    add_bookmark(paragraph, ref["id"], bookmark_ids[ref["id"]])
    if "harvard" in ref:
        before, url, after = ref["harvard"].partition(ref["url_label"])
        add_marked_text(paragraph, before.replace("The Journal of Business", "*The Journal of Business*").replace("Journal of Business Finance & Accounting", "*Journal of Business Finance & Accounting*").replace("The Journal of Law, Economics, and Organization", "*The Journal of Law, Economics, and Organization*").replace("Financial Review", "*Financial Review*").replace("The Journal of Finance", "*The Journal of Finance*").replace("Pacific-Basin Finance Journal", "*Pacific-Basin Finance Journal*").replace("Review of Quantitative Finance and Accounting", "*Review of Quantitative Finance and Accounting*").replace("EPJ Data Science", "*EPJ Data Science*"))
        # The simple replace above may have missed italics if harvard string uses plain titles.
        # Rebuild cleanly.
    # Clear runs created by add_marked_text if we used the branch poorly.
    # Write references in a dedicated function instead.


def write_reference_clean(document, ref, bookmark_ids):
    paragraph = document.add_paragraph()
    pf = paragraph.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_after = Pt(2)
    pf.left_indent = Cm(1.25)
    pf.first_line_indent = Cm(-1.25)
    add_bookmark(paragraph, ref["id"], bookmark_ids[ref["id"]])
    if "harvard" in ref:
        text = ref["harvard"]
        label = ref["url_label"]
        before, _, after = text.partition(label)
        add_with_italics_and_links(paragraph, before)
        add_external_link(paragraph, label, ref["url"])
        add_with_italics_and_links(paragraph, after)
    else:
        add_plain_run(paragraph, ref["harvard_prefix"])
        add_plain_run(paragraph, ref["harvard_title"], italic=True)
        suffix = ref["harvard_suffix"]
        label = ref["url_label"]
        before, _, after = suffix.partition(label)
        add_plain_run(paragraph, before)
        add_external_link(paragraph, label, ref["url"])
        add_plain_run(paragraph, after)
    note = document.add_paragraph()
    style_paragraph(note, size=10, after=10)
    note.paragraph_format.left_indent = Cm(1.25)
    add_with_italics_and_links(note, ref["note"], size=10)


def bib_escape(value):
    return value.replace("&", r"\&")


def write_bib(path):
    lines = [
        "% Structured reference database for this dissertation.",
        "% This is BibTeX. It is not a Zotero library and it is not a Word citation field.",
        "% Each key matches a bookmark in the assembled Word document.",
        "",
    ]
    for ref in REFERENCES:
        kind = ref["entry_type"]
        lines.append(f"@{kind}{{{ref['bib']},")
        lines.append(f"  author = {{{bib_escape(ref['authors'])}}},")
        if ref.get("year"):
            lines.append(f"  year = {{{ref['year']}}},")
        lines.append(f"  title = {{{bib_escape(ref['title'])}}},")
        for key in ("journal", "booktitle", "volume", "number", "pages", "institution", "doi", "eprint", "archiveprefix"):
            if ref.get(key):
                lines.append(f"  {key} = {{{bib_escape(ref[key])}}},")
        url = ref.get("url_field") or ref["url"]
        lines.append(f"  url = {{{url}}},")
        lines.append(f"  note = {{{bib_escape(ref['note'])}}},")
        lines.append("}")
        lines.append("")
    path.write_text("\n".join(lines))


def configure(document):
    section = document.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.54)
    section.right_margin = Cm(2.54)
    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    pf = normal.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    for style_name, size in (("Heading 1", 16), ("Heading 2", 13)):
        style = document.styles[style_name]
        style.font.name = "Arial"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
        style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_field(footer)
    settings = document.settings.element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    document = Document()
    configure(document)
    core = document.core_properties
    core.title = "An Explainable Machine Learning Framework for Detecting Abnormal Stock-market Price and Trading-Volume Behaviour Before UK Takeover Announcements"
    core.author = "Sova Kumari Kushwaha"
    core.category = "Working draft, not for submission"
    core.comments = (
        "Assembled working draft. In-text citations are hyperlinks to bibliography bookmarks. "
        "They are not Word or Zotero citation fields. Cursor assisted with assembly."
    )

    for line in [
        "University of the West of Scotland",
        "School of Computing, Engineering and Physical Sciences",
        "MSc Information Technology with Data Analytics",
    ]:
        body_paragraph(document, line, center=True, after=2)
    document.add_paragraph()
    body_paragraph(
        document,
        "An Explainable Machine Learning Framework for Detecting Abnormal Stock-market Price and Trading-Volume Behaviour Before UK Takeover Announcements",
        size=16,
        center=True,
        bold=True,
        after=12,
    )
    for line in [
        "Sova Kumari Kushwaha",
        "Banner number: B01852052",
        "Supervisor: Dr Raja Ujjan",
        "Working draft assembled on 12 November 2026",
        "This title page is not the official Brightspace front sheet. Replace it with the template downloaded from Brightspace before submission.",
    ]:
        body_paragraph(document, line, center=True, after=2)

    document.add_page_break()
    heading(document, "Originality and generative-AI declaration", 1)
    body_paragraph(
        document,
        "Placeholder. This is not the university’s declaration and it is not signed. Download “Declaration of originality and use of generative AI” from the MSc Project Brightspace site and replace this page with that form.",
    )
    body_paragraph(
        document,
        "Record to carry onto that form: Cursor, an AI coding assistant, was used to help prepare literature notes, check saved results, draft chapters and assemble this file. The student must read the text, check the evidence, and state accurately what the tool did and what the student decided. A local comparison of wording is not a Turnitin result.",
    )

    document.add_page_break()
    heading(document, "Abstract", 1)
    body_paragraph(
        document,
        "Placeholder. Write the abstract after the chapters have been revised. The handbook limit is 200 words. Do not submit this sentence.",
    )

    document.add_page_break()
    heading(document, "Contents", 1)
    toc = document.add_paragraph()
    add_toc_field(toc)
    body_paragraph(
        document,
        "The contents list is a Word table-of-contents field. In Word, select it and update the field. Until then, Word may show only the sentence above. It is not a manually typed contents list.",
    )

    document.add_page_break()
    heading(document, "List of tables", 1)
    for item in [
        "Table 3.1. Reasons the 112 queued cases were not in the first model run.",
        "Table 3.2. Sessions in the event-centred window.",
        "Table 4.1. Features calculated by the modelling script.",
        "Table 5.1. Event-level flags in the first experiment (177 events).",
        "Table 5.2. Agreement between the price-and-volume Isolation Forest and the Welch test (177 events).",
        "Table 5.3. Flags on the 157 paired windows.",
    ]:
        body_paragraph(document, item, after=4)
    body_paragraph(
        document,
        "This list is typed from the chapter captions. It is not a Word list-of-tables field, so it will not update itself if a caption changes.",
        italic=True,
    )
    heading(document, "List of figures", 1)
    for item in [
        "Figure 5.1. Agreement between the two main screens. The bars count the 177 events.",
        "Figure 5.2. Feature context for the predetermined example, LXi REIT on 14 December 2023.",
        "Figure 5.3. Sensitivity of the price-and-volume flags. The left panel is 177 events. The right panel is 157 pairs.",
    ]:
        body_paragraph(document, item, after=4)
    body_paragraph(
        document,
        "The three figures are the saved project images. No new plot was drawn. This list is not a Word list-of-figures field.",
        italic=True,
    )

    stats = {"words": 0, "figures": [], "captions": []}
    for path in CHAPTERS:
        document.add_page_break()
        render_chapter(document, path, stats)

    document.add_page_break()
    heading(document, "References", 1)
    body_paragraph(
        document,
        "Cite Them Right Harvard. Each in-text citation in the chapters is a hyperlink to a bookmark at the matching entry below. These are not Word citation fields and they are not connected to Zotero. The web address in each entry is a clickable link. A note under an entry says which version was read.",
    )
    bookmark_ids = {ref["id"]: i + 1 for i, ref in enumerate(REFERENCES)}
    for ref in REFERENCES:
        write_reference_clean(document, ref, bookmark_ids)

    document.add_page_break()
    heading(document, "Appendix A. Critical self-evaluation", 1)
    body_paragraph(document, "Sova Kumari Kushwaha")
    body_paragraph(document, "Banner number: B01852052")
    body_paragraph(
        document,
        "Placeholder. The handbook asks for about 1,000 words, written by the student, judging decisions, learning, strengths, challenges and limits. Do not paste the preparation note into this appendix. That note is evidence and questions, not a personal reflection.",
    )
    document.add_page_break()
    heading(document, "Appendix B. Approved project specification", 1)
    body_paragraph(
        document,
        "Insert the signed specification here: B01852052_Sova_Kushwaha_MSc_Project_Specification_2026-27.docx. It has not been retyped into this file.",
    )
    document.add_page_break()
    heading(document, "Appendix C. Computing artefact", 1)
    body_paragraph(
        document,
        "The handbook asks for a public link to the computing artefact. No repository address is recorded in this assembly. Add the link when the repository is ready. Do not invent one.",
    )

    out = OUT / "MSC_DISSERTATION_ASSEMBLED_WORKING_DRAFT.docx"
    document.save(out)
    write_bib(OUT / "REFERENCES_VERIFIED.bib")
    print("saved", out)
    print("chapter_words", stats["words"])
    print("figures", len(stats["figures"]))
    print("refs", len(REFERENCES))


if __name__ == "__main__":
    main()
