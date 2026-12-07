"""決標資料清洗（階段一，WBS 3.4）：原始資料與整理結果輸出成同一個 Excel，原始檔不修改。

用法（在 repo 根目錄執行；輸入與輸出檔放在 repo 以外或 data/processed/，不進版控）：

    python -m etl.transformers.clean_awards \
        --awards it_awards_complete_2024_2026.csv \
        --vendors gcis_vendor_match_2024-2026.csv \
        --out awards_cleaned.xlsx

--vendors 是商工比對結果，欄位：統編、商工公司名稱、公司狀態、驗證結果。
--review  人工核對清單（選用），原樣放入一個分頁。
--notes   人工查證紀錄（選用），欄位：統編、建議統編、人工查證。只附加，不覆蓋原值。
"""

import argparse
import csv
import re
from datetime import date

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

from etl.transformers.cleaning import clean_text

IT_WORDS = re.compile('資訊|系統|軟體|網站|網頁|資料庫|電腦|數位|資安|平台|平臺|雲端|APP|程式|網路|機房|伺服器', re.I)
PRINTER_WORDS = re.compile('印表機|影印機|事務機|碳粉')
CJK = re.compile(r'[一-鿿]')


def read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def match_name(s):
    s = clean_text(s) or ''
    if not CJK.search(s):
        return s
    n = 1
    while n:
        s, n = re.subn(r'\([^()一-鿿]*\)', '', s)
    return re.sub(r'\s', '', s).replace('臺', '台')


def checksum(t):
    s = sum(sum(divmod(int(d) * w, 10)) for d, w in zip(t, [1, 2, 1, 2, 1, 2, 4, 1]))
    return s % 5 == 0 or (t[6] == '7' and (s + 1) % 5 == 0)


def to_int(s):
    s = (s or '').replace(',', '').strip()
    return int(s) if re.fullmatch(r'-?\d+', s) else None


def to_date(s):
    return date.fromisoformat(s) if s else None


def yes(flag):
    return '是' if flag else ''


def build(raw, vendors, notes):
    """回傳 (案件, 案件x廠商)。不修改輸入；有疑義的列加旗標，不刪除。"""
    by_id = {v['統編']: v for v in vendors}
    cases, links = [], []
    for r in raw:
        key = r['決標公告編號']
        names, ids = r['得標廠商名稱'].split('；'), r['得標廠商統編'].split('；')
        assert len(names) == len(ids), key
        code, _, label = r['標的分類'].partition(' ')
        award, budget = to_int(r['決標金額']), to_int(r['預算金額'])
        remark = r['資料備註']
        cases.append({
            '決標公告編號': key,
            '關聯鍵_機關代碼+案號': f"{r['機關代碼'].strip()}|{r['標案案號'].strip()}",
            '機關代碼': r['機關代碼'].strip(),
            '機關名稱': clean_text(r['機關名稱']),
            '標案案號': r['標案案號'].strip(),
            '標案名稱': clean_text(r['標案名稱']),
            '標的代碼': code,
            '標的名稱': label,
            '招標方式': clean_text(r['招標方式']),
            '決標方式': clean_text(r['決標方式']),
            '公告日期': to_date(r['公告日期']),
            '決標日期': to_date(r['決標日期']),
            '決標金額': award,
            '預算金額': budget,
            '投標廠商數': to_int(r['投標廠商數']),
            '得標廠商家數': len(ids),
            '是否更正': yes(r['是否更正'] == 'True'),
            '原始公告網址': r['原始公告網址'],
            '資料備註': remark,
            '旗標_多家得標': yes(len(ids) > 1),
            '旗標_845維修類': yes(code == '845'),
            '旗標_事務機類': yes(PRINTER_WORDS.search(r['標案名稱'])),
            '旗標_843無資訊詞': yes(code == '843' and not IT_WORDS.search(r['標案名稱'])),
            '旗標_分類與內文不符': yes('標的分類' in remark),
            '旗標_決標日早於2024': yes(r['決標日期'] < '2024-01-01'),
            '旗標_決標金額空白或非正數': yes(award is None or award <= 0),
            '旗標_預算為0': yes(budget == 0),
            '旗標_決標高於預算': yes(bool(budget) and award is not None and award > budget),
            '旗標_決標達預算5倍': yes(bool(budget) and award is not None and award >= budget * 5),
        })
        for seq, (name, tax) in enumerate(zip(names, ids), 1):
            name, tax = name.strip(), tax.strip()
            eight = bool(re.fullmatch(r'\d{8}', tax))
            v = by_id.get(tax, {})
            g = v.get('商工公司名稱', '')
            links.append({
                '決標公告編號': key,
                '廠商序號': seq,
                '原始廠商名稱': name,
                '原始統編': tax,
                '比對用名稱': match_name(name),
                '是否8碼統編': yes(eight),
                '統編檢查碼': ('通過' if checksum(tax) else '不通過') if eight else '',
                '建議統編': notes.get(tax, {}).get('建議統編', ''),
                '商工公司名稱': g,
                '本列名稱比對': '' if not g else ('一致' if match_name(name) == match_name(g) else '不一致'),
                '公司狀態_查詢日': v.get('公司狀態', ''),
                '廠商驗證結果': v.get('驗證結果', '非8碼統編，未查詢'),
            })
    return cases, links


def write_workbook(out, sheets):
    wb = openpyxl.Workbook(write_only=True)
    BOLD, FILL = Font(bold=True), PatternFill('solid', fgColor='DDEBF7')

    def sheet(title, records, widths=16):
        if not records:
            return
        ws = wb.create_sheet(title)
        cols = list(records[0])
        ws.freeze_panes = 'A2'
        for i in range(1, len(cols) + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = widths
        ws.auto_filter.ref = f'A1:{openpyxl.utils.get_column_letter(len(cols))}{len(records) + 1}'

        def cell(value, header=False):
            c = WriteOnlyCell(ws, value=value)
            if isinstance(value, str):
                c.data_type = 's'  # 文字一律存為文字，避免被當成公式
            if header:
                c.font, c.fill = BOLD, FILL
            return c

        ws.append([cell(k, True) for k in cols])
        for rec in records:
            ws.append([cell(rec[k]) for k in cols])

    for title, records, width in sheets:
        sheet(title, records, width)
    wb.save(out)


def main(argv=None):
    p = argparse.ArgumentParser(description='決標資料清洗')
    p.add_argument('--awards', required=True)
    p.add_argument('--vendors', required=True)
    p.add_argument('--review')
    p.add_argument('--notes')
    p.add_argument('--out', required=True)
    args = p.parse_args(argv)

    raw, vendors = read(args.awards), read(args.vendors)
    review = read(args.review) if args.review else []
    notes = {n['統編']: n for n in read(args.notes)} if args.notes else {}
    cases, links = build(raw, vendors, notes)

    for v in vendors:
        n = notes.get(v['統編'], {})
        v.update({'建議統編': n.get('建議統編', ''), '人工查證': n.get('人工查證', '')})
        for col in ('得標次數', '資本額'):
            if col in v:
                v[col] = to_int(v[col])

    counts = {k: sum(c[k] == '是' for c in cases) for k in cases[0] if k.startswith('旗標_')}
    info = [
        ('原始資料', f'{len(raw)} 列，原值以文字存放'),
        ('清洗後_案件', f'{len(cases)} 列。一列一則決標公告；金額只在這張加總'),
        ('清洗後_案件x廠商', f'{len(links)} 列。多家得標拆開，用決標公告編號對回案件'),
        ('廠商比對', f'{len(vendors)} 列。公司名稱與狀態為查詢日當天'),
        ('清洗規則', '文字做 NFKC 與去多餘空白（全形標點會變半形）；有疑義的列加旗標，不刪除'),
    ] + [(k, f'{n} 筆') for k, n in counts.items()]

    write_workbook(args.out, [
        ('說明', [{'項目': a, '內容': b} for a, b in info], 40),
        ('原始資料', raw, 16),
        ('清洗後_案件', cases, 16),
        ('清洗後_案件x廠商', links, 16),
        ('廠商比對', vendors, 16),
        ('人工核對清單', review, 16),
    ])
    print(f'{args.out}：案件 {len(cases)}，案件x廠商 {len(links)}，廠商 {len(vendors)}')
    print(counts)


if __name__ == '__main__':
    main()
