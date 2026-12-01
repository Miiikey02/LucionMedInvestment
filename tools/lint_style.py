"""Check company profile text against the LUCION house-style rules and fix the mechanical ones.

Usage: python3 tools/lint_style.py <profiles.json> [--fix out.json]
Reports per company: colons, dashes, ~ ranges, Arabic clinical phases, missing CJK/Latin spacing,
banned phrases, 作者推断, empty or 「—」 cells. With --fix it applies only safe mechanical fixes
(spacing, Arabic phase numerals, ~ to 至, 作者推断 to 推断); colons and dashes need rewording and are
only reported.
"""
import json, re, sys

BANNED = ['值得关注的是', '总而言之', '颠覆性', '强大的', '炙手可热', '一枝独秀', '本质是在赌', '关于', '作者推断', '【判断】']
CJK = r'[一-鿿]'
LAT = r'[A-Za-z0-9]'
PHASE = {'1': 'I', '2': 'II', '3': 'III', '4': 'IV'}


def fix_text(s):
    s = s.replace('（作者推断）', '（推断）').replace('作者推断', '推断')
    s = re.sub(r'(\d)\s*[~～]\s*(\d)', r'\1 至 \2', s)
    s = re.sub(r'([123])/([123])\s*期', lambda m: f'{PHASE[m.group(1)]}/{PHASE[m.group(2)]} 期', s)
    s = re.sub(r'(?<![\d.A-Za-z])([1-4])\s*([ab]?)\s*期', lambda m: f'{PHASE[m.group(1)]}{m.group(2)} 期', s)
    s = re.sub(f'({CJK})({LAT})', r'\1 \2', s)
    s = re.sub(f'({LAT})({CJK})', r'\1 \2', s)
    s = re.sub(r' {2,}', ' ', s)
    return s


def issues(s):
    out = []
    if '：' in s or re.search(f'{CJK}:', s): out.append('冒号')
    if re.search(r'[—–]', s): out.append('破折号')
    if re.search(r'\d\s*[~～]\s*\d', s): out.append('~区间')
    if re.search(r'(?<![\d.A-Za-z])[1-4]\s*[ab]?\s*期', s): out.append('阿拉伯期别')
    if re.search(f'{CJK}{LAT}|{LAT}{CJK}', s): out.append('中英间距')
    for b in BANNED:
        if b in s: out.append('套话:' + b)
    if s.strip() in ('—', '-', ''): out.append('空或横线')
    return out


def fields(c):
    for k in ('tech', 'financing', 'bd', 'model'):
        yield f'overview.{k}', c['overview'], k
    for k in ('core_team', 'investors', 'assessment'):
        yield f'team.{k}', c['team'], k
    for i in range(len(c['analysis'])):
        yield f'analysis[{i}]', c['analysis'], i


def main():
    data = json.load(open(sys.argv[1]))
    fix = '--fix' in sys.argv
    total = 0
    for c in data['companies']:
        found = []
        for label, obj, k in fields(c):
            if fix:
                obj[k] = fix_text(obj[k])
            iss = issues(obj[k])
            if iss:
                found.append(f'{label}:{",".join(sorted(set(iss)))}')
        if 'assessment' in c['team'] and '推断' not in c['team']['assessment']:
            found.append('team.assessment:缺推断标注')
        if len(c['analysis']) < 2:
            found.append(f'analysis:{len(c["analysis"])}段')
        if found:
            total += len(found)
            print(c['name'], '|', '; '.join(found))
    if fix:
        json.dump(data, open(sys.argv[sys.argv.index('--fix') + 1], 'w'), ensure_ascii=False, indent=1)
    print('issues', total)


if __name__ == '__main__':
    main()
