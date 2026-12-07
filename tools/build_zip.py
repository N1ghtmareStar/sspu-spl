import os, zipfile

root = r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl'
out = r'C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\SSPU-SPL-Season02.zip'
include = [
    'index.html', 'schedule.html', 'standings.html', 'data.html', 'teams.html',
    'team.html', 'handbook.html', 'archive.html', 'archive-team.html', 'records.html', 'admin.html',
    'README.md', 'start.bat', 'start-director.bat', 'requirements-broadcast.txt', 'robots.txt', '.nojekyll',
    'broadcast.html', 'broadcast-plan.md', 'director.html',
    '第二届SP.League赛事细则.docx',
    'tools/build_data.py', 'tools/import_archive_csv.py', 'tools/broadcast_server.py',
]
for folder in ('assets', 'data'):
    for dirpath, _, files in os.walk(os.path.join(root, folder)):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, '/')
        if rel_dir.startswith('data/paipu-cache'):
            continue
        for name in files:
            rel = os.path.join(rel_dir, name).replace(os.sep, '/')
            if rel in ('data/broadcast-screen.png', 'data/broadcast-state.json'):
                continue
            include.append(rel)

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
