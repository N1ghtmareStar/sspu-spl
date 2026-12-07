import os, zipfile

root = r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl'
out = r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\SSPU-SPL-Season02.zip'
include = [
    'index.html', 'schedule.html', 'standings.html', 'data.html', 'teams.html',
    'team.html', 'handbook.html', 'archive.html', 'archive-team.html', 'records.html', 'admin.html',
    'README.md', 'start.bat', 'robots.txt', '.nojekyll',
    'broadcast.html', 'broadcast-plan.md',
    '第二届SP.League赛事细则.docx',
    'tools/build_data.py', 'tools/import_archive_csv.py',
]
for folder in ('assets', 'data'):
    for dirpath, _, files in os.walk(os.path.join(root, folder)):
        for name in files:
            full = os.path.join(dirpath, name)
            include.append(os.path.relpath(full, root).replace(os.sep, '/'))

with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for rel in include:
        full = os.path.join(root, rel)
        if not os.path.exists(full):
            raise SystemExit('missing ' + rel)
        z.write(full, rel)

with zipfile.ZipFile(out) as z:
    names = z.namelist()
    print(len(names), os.path.getsize(out))
    print('\n'.join(names[:12]))
