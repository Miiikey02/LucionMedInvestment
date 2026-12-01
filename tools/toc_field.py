"""Rebuild the report's table of contents from its body headings, as a Word TOC field.

- Entries come from every body paragraph with outline level 0, 1 or 2, so new company
  headings are listed automatically.
- The cached entries keep the report's existing TOC look (three line formats cloned from the
  old TOC) and carry page numbers from --pages (a JSON {heading text: page}); headings
  without a known page get 0 for now.
- TOC 1-3 paragraph styles with the same look are added, and the document is set to refresh
  fields when opened, so Word recalculates every page number with its own layout.

Usage: python3 tools/toc_field.py <in.docx> <out.docx> [--pages pages.json]
Also prints the heading list as JSON to <out.docx>.headings.json for page lookup.
"""
import json, re, sys, zipfile, os, shutil
from xml.sax.saxutils import escape, unescape

LEVEL_INDENT = {0: None, 1: '340', 2: '680'}


def paras(x):
    return [(m.start(), m.end()) for m in re.finditer(r'<w:p[ >].*?</w:p>', x, re.S)]


def text_of(p):
    return unescape(''.join(re.findall(r'<w:t(?: [^>]*)?>([^<]*)</w:t>', p)))


def main():
    src, out = sys.argv[1:3]
    opts = dict(zip(sys.argv[3::2], sys.argv[4::2]))
    pages = json.load(open(opts['--pages'])) if opts.get('--pages') else {}
    tmp = out + '.dir'
    shutil.rmtree(tmp, ignore_errors=True)
    zipfile.ZipFile(src).extractall(tmp)
    dp = os.path.join(tmp, 'word', 'document.xml')
    x = open(dp, encoding='utf8').read()

    ps = paras(x)
    toc_idx = [i for i, (s, e) in enumerate(ps) if 'w:leader="dot"' in x[s:e]]
    first, last = toc_idx[0], toc_idx[-1]
    assert toc_idx == list(range(first, last + 1)), 'TOC paragraphs are not contiguous'
    old = [x[s:e] for s, e in ps[first:last + 1]]
    # one template per level, picked by indent
    tpl = {}
    for p in old:
        ind = re.search(r'<w:ind w:left="(\d+)"/>', p)
        lvl = {None: 0, '340': 1, '680': 2}.get(ind.group(1) if ind else None)
        tpl.setdefault(lvl, p)
    old_pages = {}
    for p in old:
        t = re.findall(r'<w:t(?: [^>]*)?>([^<]*)</w:t>', p)
        if len(t) >= 2 and t[-1].isdigit():
            old_pages[''.join(t[:-1])] = t[-1]

    # body headings after the TOC
    body_start = ps[last][1]
    heads = []
    for s, e in ps:
        if s < body_start:
            continue
        m = re.search(r'<w:outlineLvl w:val="([012])"/>', x[s:e])
        if m:
            t = text_of(x[s:e]).strip()
            if t:
                heads.append((int(m.group(1)), t))

    def entry(lvl, t):
        p = tpl[lvl]
        p = p.replace('<w:pPr>', f'<w:pPr><w:pStyle w:val="TOC{lvl + 1}"/>', 1)
        runs = re.findall(r'<w:r>.*?</w:r>', p, re.S)
        label = re.sub(r'<w:t(?: [^>]*)?>[^<]*</w:t>', '<w:t xml:space="preserve">' + escape(t) + '</w:t>', runs[0], count=1)
        num = str(pages.get(t) or old_pages.get(t) or 0)
        page = re.sub(r'<w:t(?: [^>]*)?>[^<]*</w:t>', '<w:t>' + num + '</w:t>', runs[-1], count=1)
        return p[:p.find('<w:r>')] + label + page + '</w:p>'

    new = [entry(l, t) for l, t in heads]
    begin = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
             '<w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u </w:instrText></w:r>'
             '<w:r><w:fldChar w:fldCharType="separate"/></w:r>')
    new[0] = new[0].replace('</w:pPr>', '</w:pPr>' + begin, 1)
    new[-1] = new[-1].replace('</w:p>', '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    x = x[:ps[first][0]] + ''.join(new) + x[ps[last][1]:]
    open(dp, 'w', encoding='utf8').write(x)

    # TOC styles matching the cached look, so a refresh in Word keeps the design
    sp = os.path.join(tmp, 'word', 'styles.xml')
    st = open(sp, encoding='utf8').read()
    if 'w:styleId="TOC1"' not in st:
        font = '<w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>'
        tab = '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9354"/></w:tabs>'
        defs = [
            ('TOC1', '目录 1', '<w:spacing w:before="80" w:after="30" w:line="288" w:lineRule="auto"/>', '<w:b/><w:color w:val="033491"/><w:sz w:val="19"/>'),
            ('TOC2', '目录 2', '<w:spacing w:before="0" w:after="30" w:line="288" w:lineRule="auto"/><w:ind w:left="340"/>', '<w:color w:val="595959"/><w:sz w:val="18"/>'),
            ('TOC3', '目录 3', '<w:spacing w:before="0" w:after="30" w:line="288" w:lineRule="auto"/><w:ind w:left="680"/>', '<w:color w:val="808080"/><w:sz w:val="17"/>'),
        ]
        xml = ''.join(f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="toc {sid[-1]}"/><w:basedOn w:val="Normal"/>'
                      f'<w:next w:val="Normal"/><w:uiPriority w:val="39"/><w:unhideWhenUsed/>'
                      f'<w:pPr>{tab}{sp_}</w:pPr><w:rPr>{font}{rp}</w:rPr></w:style>' for sid, _, sp_, rp in defs)
        st = st.replace('</w:styles>', xml + '</w:styles>')
        open(sp, 'w', encoding='utf8').write(st)

    # refresh fields on open
    sep = os.path.join(tmp, 'word', 'settings.xml')
    se = open(sep, encoding='utf8').read()
    if 'w:updateFields' not in se:
        # schema order: updateFields comes right before hdrShapeDefaults / footnotePr / ... / compat / rsids
        after = ['hdrShapeDefaults', 'footnotePr', 'endnotePr', 'compat', 'docVars', 'rsids', 'm:mathPr', 'attachedSchema',
                 'themeFontLang', 'clrSchemeMapping', 'doNotIncludeSubdocsInStats', 'doNotAutoCompressPictures', 'forceUpgrade',
                 'captions', 'readModeInkLockDown', 'smartTagType', 'sl:schemaLibrary', 'shapeDefaults', 'doNotEmbedSmartTags',
                 'decimalSymbol', 'listSeparator']
        pos = [m.start() for t in after for m in [re.search(r'<(w:)?' + re.escape(t) + r'[ />]', se)] if m]
        at = min(pos) if pos else se.rfind('</w:settings>')
        se = se[:at] + '<w:updateFields w:val="true"/>' + se[at:]
        open(sep, 'w', encoding='utf8').write(se)

    if os.path.exists(out):
        os.remove(out)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(tmp):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, tmp))
    shutil.rmtree(tmp)
    json.dump([{'level': l, 'text': t} for l, t in heads], open(out + '.headings.json', 'w'), ensure_ascii=False)
    print('TOC entries', len(heads), '(was', len(old), ')')


if __name__ == '__main__':
    main()
