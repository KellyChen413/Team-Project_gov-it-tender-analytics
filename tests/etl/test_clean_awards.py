import openpyxl

from etl.transformers import clean_awards as a


def award(**over):
    row = {
        '決標公告編號': '00000001', '機關名稱': '測試機關', '標案案號': 'T-1', '標案名稱': '印表機維護',
        '標的分類': '845 維修服務', '招標方式': '公開招標', '公告日期': '2024-01-02', '決標金額': '100',
        '得標廠商名稱': '甲有限公司；乙有限公司', '得標廠商統編': '00000000；A1234*****', '是否更正': 'False',
        '決標日期': '2023-12-31', '決標方式': '最低標', '機關代碼': '1.1', '預算金額': '0',
        '投標廠商數': '1', '原始公告網址': '', '資料備註': '',
    }
    row.update(over)
    return row


def test_split_vendors_keeps_amount_on_case_only():
    cases, links = a.build([award()], [], {})
    assert len(cases) == 1 and len(links) == 2
    assert cases[0]['決標金額'] == 100
    assert '決標金額' not in links[0]
    assert links[1]['是否8碼統編'] == ''


def test_flags():
    case = a.build([award()], [], {})[0][0]
    for name in ('多家得標', '845維修類', '事務機類', '決標日早於2024', '預算為0'):
        assert case['旗標_' + name] == '是', name
    assert case['旗標_決標金額空白或非正數'] == ''


def test_suggested_tax_id_does_not_overwrite():
    notes = {'00000000': {'建議統編': '11111111'}}
    link = a.build([award()], [], notes)[1][0]
    assert (link['原始統編'], link['建議統編']) == ('00000000', '11111111')


def test_match_name_removes_nested_english():
    assert a.match_name('臺灣甲股份有限公司 (A (Taiwan) Co., Ltd.)') == '台灣甲股份有限公司'


def test_text_starting_with_equals_is_not_a_formula(tmp_path):
    out = tmp_path / 'x.xlsx'
    a.write_workbook(out, [('s', [{'k': '=1+1'}], 16)])
    cell = openpyxl.load_workbook(out)['s']['A2']
    assert (cell.value, cell.data_type) == ('=1+1', 's')
