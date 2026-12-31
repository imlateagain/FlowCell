"""Add brushes to Krita: F:\\Brushes\\PC goes to desktop Krita (Stencil and regular), F:\\Brushes\\Tablet to tablet Krita.

usage: sync_brushes.py pc | tablet | all

Outliers it handles:
- a ready-made bundle whose brushes carry no tag gets a tag named after the bundle, because
  Krita's brush panel lists packs by tag and would otherwise show those brushes only under "All";
- a pack with no brushes but with images (paper grains and other textures) adds the images to
  Krita's textures (patterns);
- an item with nothing Krita can use is named in the summary instead of being skipped silently;
- an updated pack replaces the older file of the same name on the tablet, and the older one is
  kept in the tablet's replaced-brushes folder;
- when two items in a brush folder hold a file of the same name, the newest item's copy is used.
"""
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import types
import zipfile

BRUSHES = Path(r'F:\Brushes')
PC_SOURCE = BRUSHES / 'PC'
TABLET_SOURCE = BRUSHES / 'Tablet'
# The Stencil Assistants Krita keeps its own resources apart from the regular install.
STENCIL = Path(os.environ['LOCALAPPDATA']) / 'Krita-addons' / 'StencilAssistantsPreview' / 'resources'
REGULAR = Path(os.environ['APPDATA']) / 'krita'
DESKTOPS = [('Stencil Krita', STENCIL), ('Regular Krita', REGULAR)]
PLUGIN = REGULAR / 'pykrita' / 'brushport'
DEPS = Path(r'D:\Dev\workspace\Codex\Tablet\krita\brushport-conversion-deps-20261216')
CACHE = Path(os.environ['LOCALAPPDATA']) / 'FlowCell' / 'Krita Brush Sync'
REMOTE = '/sdcard/Android/data/org.krita.debug/files'
# Older versions of files the tablet sync replaced, one folder per run (outside Krita's resources).
REPLACED = '/sdcard/Android/data/org.krita.debug/replaced-brushes'
RUN_STAMP = time.strftime('%Y-%m-%d %H%M%S')
SERIAL = 'R5GL70CXRFB'
MAX_FILE = 256 * 1024 * 1024
KINDS = {'.bundle': '', '.kpp': 'paintoppresets', '.gbr': 'brushes',
         '.gih': 'brushes', '.pat': 'patterns'}
CONVERT = {'.brushset', '.brush', '.abr', '.sut'}
# Images become textures, but only from a pack that has no brushes (elsewhere they are previews).
IMAGES = {'.png', '.jpg', '.jpeg'}
IGNORED = {'.ds_store', 'thumbs.db', 'desktop.ini'}
# English names for brushes whose downloaded set stores them in another language.
NAMES = Path(__file__).with_name('brush-names.json')
# Bump when the way converted packs are built changes, so cached conversions are rebuilt.
FORMAT = 2
MODES = ('pc', 'tablet', 'all')
FAILED, TABLET_MISSING, ALREADY_RUNNING = 1, 2, 3


def digest(data):
    return hashlib.sha256(data).hexdigest()


def adb(*args, check=True):
    return subprocess.run(['adb', '-P', '5038', *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding='utf-8',
                          errors='replace', check=check, timeout=180)


def tablet_serial():
    try:
        devices = adb('devices').stdout.splitlines()[1:]
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    ready = [line.split()[0] for line in devices if len(line.split()) >= 2
             and line.split()[1] == 'device']
    if SERIAL in ready:
        return SERIAL
    matches = [s for s in ready if s.startswith('adb-' + SERIAL + '-')]
    return matches[0] if len(matches) == 1 else None


KIND_NAMES = {'.zip': 'zip pack', '.bundle': 'Krita bundle', '.brushset': 'Procreate brush set',
              '.brush': 'Procreate brush', '.abr': 'Photoshop brushes', '.sut': 'Clip Studio brush',
              '.kpp': 'brush preset', '.gbr': 'brush tip', '.gih': 'brush tip', '.pat': 'pattern',
              '.png': 'image', '.jpg': 'image', '.jpeg': 'image'}


def describe(root, top, count, what='file'):
    """Name one top-level item of a brush folder for the summary, without listing its brushes."""
    path = root / top
    if path.is_dir():
        return f'{top} (folder, {count} {what}{"" if count == 1 else "s"})'
    kind = KIND_NAMES.get(path.suffix.lower(), 'file')
    if what != 'file':
        return f'{path.stem} ({kind}, {count} {what}{"" if count == 1 else "s"})'
    return f'{path.stem} ({kind})'


def wanted(name):
    suffix = Path(name).suffix.lower()
    return suffix in KINDS or suffix in CONVERT or suffix in IMAGES


def sources(root):
    """Yield (top-level item in the brush folder, file name, bytes) for every brush file and image."""
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if not wanted(path.name) and suffix != '.zip':
            continue
        top = path.relative_to(root).parts[0]
        if path.stat().st_size > MAX_FILE:
            raise ValueError(f'{path} exceeds 256 MiB')
        data = path.read_bytes()
        if suffix != '.zip':
            yield top, path.name, data
            continue
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for item in z.infolist():
                name = Path(item.filename.replace('\\', '/')).name
                if item.is_dir() or not wanted(name) or item.filename.startswith('__MACOSX/'):
                    continue
                if item.file_size > MAX_FILE:
                    raise ValueError(f'{path.name}: {item.filename} exceeds 256 MiB')
                yield top, name, z.read(item)


def other_files(root, top):
    """Names of the files in one top-level item that are neither brushes nor images (shown as left alone)."""
    path = root / top
    if path.is_dir():
        names = [p.name for p in path.rglob('*') if p.is_file()]
    elif path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            names = [Path(i.filename).name for i in z.infolist() if not i.is_dir() and not i.filename.startswith('__MACOSX/')]
    else:
        names = []
    return sorted(n for n in names if not wanted(n) and n.lower() not in IGNORED and not n.startswith('.'))


def converter():
    if not PLUGIN.is_dir() or not DEPS.is_dir():
        raise RuntimeError('BrushPort or its PyQt conversion dependencies are missing on this PC.')
    sys.path.insert(0, str(DEPS))
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    package = types.ModuleType('brushport')
    package.__path__ = [str(PLUGIN)]
    sys.modules['brushport'] = package
    from brushport.engine.procreate import prepare_procreate
    from brushport.engine.abr import prepare_abr
    from brushport.engine.csp import prepare_csp
    from brushport.engine.krita_writer import build_preset, build_bundle
    return app, prepare_procreate, prepare_abr, prepare_csp, build_preset, build_bundle


PRESET_ENTRY = re.compile(
    r'<manifest:file-entry\b[^>]*?manifest:media-type="paintoppresets"[^>]*?(?:/>|>.*?</manifest:file-entry>)', re.S)


def tag_untagged_bundle(data, name):
    """Tag every brush of a ready-made bundle with the bundle's title when none of them has a tag.

    The result is the same bytes every time for the same bundle."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifest = z.read('META-INF/manifest.xml').decode('utf-8')
        entries = PRESET_ENTRY.findall(manifest)
        if not entries or any('<manifest:tag>' in entry for entry in entries):
            return data
        title = Path(name).stem
        if 'meta.xml' in z.namelist():
            found = re.search(r'<dc:title>(.*?)</dc:title>', z.read('meta.xml').decode('utf-8', 'replace'), re.S)
            if found and found.group(1).strip():
                title = html.unescape(found.group(1).strip())
        tags = '\n  <manifest:tags>\n   <manifest:tag>' + html.escape(title, quote=False) + '</manifest:tag>\n  </manifest:tags>\n '

        def add_tag(match):
            entry = match.group(0)
            if entry.endswith('/>'):
                return entry[:-2].rstrip() + '>' + tags + '</manifest:file-entry>'
            return entry[:-len('</manifest:file-entry>')].rstrip() + tags + '</manifest:file-entry>'

        tagged = PRESET_ENTRY.sub(add_tag, manifest).encode('utf-8')
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as o:
            for info in z.infolist():
                o.writestr(info, tagged if info.filename == 'META-INF/manifest.xml' else z.read(info.filename))
    return out.getvalue()


def install_local(root, folder, name, data, replaces=None):
    """Copy data into one Krita resource folder. Returns (path, newly_written).

    replaces: an earlier form of the same file (the untagged bundle) that may be overwritten."""
    target_dir = root / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    ext = target.suffix.lower()
    same = next((p for p in target_dir.iterdir() if p.is_file() and p.suffix.lower() == ext
                 and p.stat().st_size == len(data) and digest(p.read_bytes()) == digest(data)), None)
    if same:
        return same, False
    if (replaces is not None and replaces != data and target.is_file()
            and target.stat().st_size == len(replaces) and digest(target.read_bytes()) == digest(replaces)):
        target.write_bytes(data)
        return target, True
    if target.exists():
        target = target_dir / (target.stem + ' - ' + digest(data)[:16] + target.suffix)
        if target.exists():
            if digest(target.read_bytes()) != digest(data):
                raise FileExistsError(str(target))
            return target, False
    with target.open('xb') as f:
        f.write(data)
    return target, True


def tablet_shell(serial, command, what):
    result = adb('-s', serial, 'shell', command, check=False)
    if result.returncode:
        raise RuntimeError(what + ' failed: ' + (result.stderr or result.stdout).strip())
    return result.stdout


def send_to_tablet(serial, folder, name, data, replaces=None):
    """Copy one file into tablet Krita's resource folder. Returns 'sent', 'updated' or 'present'.

    A different file of the same name on the tablet is an older version: it is moved to
    REPLACED/<this run>/ and the new one takes its place ('updated'). The exception is
    replaces, the untagged form of this same file, which is simply overwritten.
    The file is copied under a temporary name and renamed once verified, so Krita never
    sees half a file."""
    remote = '/'.join([REMOTE, folder, name]).replace('//', '/')
    part = '/'.join([REMOTE, folder, '.' + name + '.sync']).replace('//', '/')
    quoted, quoted_part = shlex.quote(remote), shlex.quote(part)
    probe = adb('-s', serial, 'shell', 'if [ -e ' + quoted + ' ]; then sha256sum ' + quoted + '; else echo MISSING; fi', check=False)
    if probe.returncode or not probe.stdout.split():
        raise RuntimeError('could not check the tablet: ' + probe.stderr.strip())
    remote_hash = probe.stdout.split()[0].lower()
    older = False
    if remote_hash != 'missing':
        if remote_hash == digest(data):
            return 'present'
        older = replaces is None or replaces == data or remote_hash != digest(replaces)
    staging = CACHE / 'to-tablet'
    staging.mkdir(parents=True, exist_ok=True)
    local = staging / name
    local.write_bytes(data)
    try:
        result = adb('-s', serial, 'push', str(local), part, check=False)
        if result.returncode:
            raise RuntimeError('tablet copy failed: ' + result.stderr.strip())
        if tablet_shell(serial, 'sha256sum ' + quoted_part, 'tablet check').split()[0].lower() != digest(data):
            raise RuntimeError('tablet copy verification failed')
        if older:
            keep = '/'.join([REPLACED, RUN_STAMP, folder]).replace('//', '/')
            tablet_shell(serial, 'mkdir -p ' + shlex.quote(keep) + ' && mv ' + quoted + ' ' + shlex.quote(keep + '/' + name),
                         'saving the older ' + name)
        tablet_shell(serial, 'mv -f ' + quoted_part + ' ' + quoted, 'putting ' + name + ' in place')
    except Exception:
        adb('-s', serial, 'shell', 'rm -f ' + quoted_part, check=False)
        raise
    finally:
        local.unlink(missing_ok=True)
    return 'updated' if older else 'sent'


def claim_single_run():
    """Hold a lock for this run; Windows releases it when the process ends, even after a crash."""
    import msvcrt
    handle = open(CACHE / '.sync.lock', 'a')
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


def progress(text):
    """Tell the button's window what is happening right now (it polls this file)."""
    path = os.environ.get('BRUSH_SYNC_PROGRESS')
    if path:
        try:
            Path(path).write_text(text, encoding='utf-8')
        except OSError:
            pass


def safe_name(text, limit=120):
    """Make text usable as a file name on Windows and Android."""
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(text)).strip(' .')
    return text[:limit].strip(' .') or 'Brush'


def pack_name(root, top):
    """A pack is named after its top-level item in the brush folder: a folder, or a file without its extension."""
    path = root / top
    return path.name if path.is_dir() else path.stem


def load_names():
    if not NAMES.exists():
        return {}
    names = json.loads(NAMES.read_text(encoding='utf-8'))
    return {k: v for k, v in names.items() if not k.startswith('_')}


def convert_pack(pack, members, qt, names):
    """Convert every brush file of one pack into a single bundle titled after the pack.

    Krita lists a preset by its file name, so each preset file is named after its brush."""
    _, procreate, abr, csp, preset, bundle = qt
    items, used, approximations, problems = [], set(), 0, []
    for number_in_pack, (name, data) in enumerate(members, 1):
        progress(f'Converting {pack}\n(file {number_in_pack} of {len(members)}: {name})')
        ext = Path(name).suffix.lower()
        prepare = procreate if ext in ('.brushset', '.brush') else abr if ext == '.abr' else csp
        try:
            _, jobs = prepare(data, name)
        except Exception as e:
            problems.append(f'{name}: {e}')
            continue
        if not jobs:
            problems.append(f'{name}: no brushes found')
            continue
        for job in jobs:
            try:
                brush = job()
            except Exception as e:
                problems.append(f'{name}: {e}')
                continue
            if not brush or brush.get('error'):
                problems.append(f'{name}: ' + (brush.get('error', 'empty brush') if brush else 'empty brush'))
                continue
            approximations += len(brush.get('notes', []))
            brush['name'] = names.get(brush['name'], brush['name'])
            kpp, _, resources, _ = preset(brush, '%03d' % len(items))
            stem = candidate = safe_name(brush['name'])
            number = 2
            while candidate.lower() in used:
                candidate = f'{stem} {number}'
                number += 1
            used.add(candidate.lower())
            items.append((kpp, candidate + '.kpp', resources))
    if not items:
        raise ValueError('nothing in this pack could be converted: ' + '; '.join(problems[:3]))
    return bundle(pack, items), approximations, problems


class Run:
    """What one run added, and what went wrong."""

    def __init__(self):
        self.qt = None
        self.names = load_names()
        self.approximations = 0
        self.failures = []
        self.textures = set()   # (root, top) whose images went in as textures
        self.tagged = set()     # (root, top) whose bundle got a tag
        self.unusable = {}      # root -> top-level items with nothing Krita can use
        self.leftover = {}      # (root, top) -> other files in a texture pack, left alone
        self.superseded = {}    # root -> same-named files skipped for a newer item's copy
        self.updated = {}       # (root, top) -> files that replaced an older version on the tablet

    def files(self, root):
        """Return ready-made Krita files [(top, where, name, folder, data, original)] and convertible packs {top: [(name, data, hash)]}.

        original is the file as found; data differs from it when an untagged bundle got a tag."""
        ready, packs, images, seen = [], {}, {}, set()
        for top, name, data in sources(root):
            where = top if name == top else f'{top} → {name}'
            source_hash = digest(data)
            if source_hash in seen:
                continue
            seen.add(source_hash)
            ext = Path(name).suffix.lower()
            if ext in IMAGES:
                images.setdefault(top, []).append((where, name, data))
                continue
            if ext in CONVERT:
                packs.setdefault(top, []).append((name, data, source_hash))
                continue
            original = data
            if ext == '.bundle':
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as z:
                        if 'META-INF/manifest.xml' not in z.namelist():
                            raise ValueError('not a Krita resource bundle')
                    data = tag_untagged_bundle(data, name)
                except (zipfile.BadZipFile, ValueError, UnicodeDecodeError) as e:
                    self.failures.append(f'{where}: {e}')
                    continue
                if data != original:
                    self.tagged.add((root, top))
            ready.append((top, where, name, KINDS[ext], data, original))
        with_brushes = {r[0] for r in ready} | set(packs)
        for top, found in images.items():
            if top in with_brushes:
                continue  # images next to brushes are previews, not textures
            self.textures.add((root, top))
            self.leftover[(root, top)] = other_files(root, top)
            ready += [(top, where, name, 'patterns', data, data) for where, name, data in found]
        used = with_brushes | set(images)
        self.unusable[root] = sorted(p.name for p in root.iterdir()
                                     if p.name not in used and p.name.lower() not in IGNORED and not p.name.startswith('.'))
        return self.one_per_name(root, ready), packs

    def one_per_name(self, root, ready):
        """Settle different files that share a name, since Krita's folder can hold only one.

        From different items in the brush folder, the newest item wins: an updated pack dropped in
        next to the old one replaces it, instead of the two taking turns on every click.
        Within one item, the others are kept under a name ending in part of their hash."""
        groups = {}
        for entry in ready:
            groups.setdefault((entry[3], entry[2].lower()), []).append(entry)
        kept = []
        for entries in groups.values():
            tops = {entry[0] for entry in entries}
            if len(tops) > 1:
                newest = max(tops, key=lambda top: (root / top).stat().st_mtime)
                self.superseded.setdefault(root, []).extend(
                    f'{entry[2]} in {entry[0]} (the newer {newest} has it too)' for entry in entries if entry[0] != newest)
                entries = [entry for entry in entries if entry[0] == newest]
            kept.append(entries[0])
            for top, where, name, folder, data, original in entries[1:]:
                path = Path(name)
                kept.append((top, where, f'{path.stem} - {digest(data)[:16]}{path.suffix}', folder, data, original))
        return kept

    def pack_bundle(self, root, top, members):
        """Convert one pack (or reuse its cached conversion). Returns (bundle file name, bundle bytes)."""
        pack = pack_name(root, top)
        hashes = [h for _, _, h in members]
        key = digest(json.dumps([FORMAT, pack, sorted(hashes), self.names], ensure_ascii=False, sort_keys=True).encode('utf-8'))
        cache = CACHE / (key + '.bundle')
        if not cache.exists():
            if self.qt is None:
                self.qt = converter()
            data, notes, problems = convert_pack(pack, [(n, d) for n, d, _ in members], self.qt, self.names)
            self.approximations += notes
            self.failures.extend(f'{top} → {problem} (skipped; the rest of the pack was added)' for problem in problems)
            try:
                with cache.open('xb') as f:
                    f.write(data)
            except FileExistsError:
                pass
        return safe_name(pack) + '.bundle', cache.read_bytes()

    def to_pc(self):
        """Add everything in F:\\Brushes\\PC to the Stencil and regular Krita. Returns {top: files added}."""
        added = {}

        def install(top, name, folder, data, original, count):
            new = False
            for _, root in DESKTOPS:
                _, wrote = install_local(root, folder, name, data, original)
                new = new or (wrote and root == STENCIL)
            if new:
                added[top] = added.get(top, 0) + count

        ready, packs = self.files(PC_SOURCE)
        for top, where, name, folder, data, original in ready:
            try:
                install(top, name, folder, data, original, 1)
            except Exception as e:
                self.failures.append(f'{where}: {e}')
        for top, members in packs.items():
            try:
                name, data = self.pack_bundle(PC_SOURCE, top, members)
                progress(f'Adding {pack_name(PC_SOURCE, top)} to Krita on this PC')
                install(top, name, '', data, data, len(members))
            except Exception as e:
                self.failures.append(f'{top}: {e}')
        return added

    def to_tablet(self, serial):
        """Send everything in F:\\Brushes\\Tablet to tablet Krita. Returns {top: files sent}."""
        sent = {}

        def note(top, name, result, count):
            if result != 'present':
                sent[top] = sent.get(top, 0) + count
            if result == 'updated':
                self.updated.setdefault((TABLET_SOURCE, top), []).append(name)

        ready, packs = self.files(TABLET_SOURCE)
        for top, where, name, folder, data, original in ready:
            try:
                progress(f'Checking {name} on the tablet')
                note(top, name, send_to_tablet(serial, folder, name, data, original), 1)
            except Exception as e:
                self.failures.append(f'{where}: {e}')
        for top, members in packs.items():
            try:
                name, data = self.pack_bundle(TABLET_SOURCE, top, members)
                progress(f'Sending {pack_name(TABLET_SOURCE, top)} to the tablet')
                note(top, name, send_to_tablet(serial, '', name, data), len(members))
            except Exception as e:
                self.failures.append(f'{top}: {e}')
        return sent


def main(mode):
    want_pc, want_tablet = mode in ('pc', 'all'), mode in ('tablet', 'all')
    for needed, path in ((want_pc, PC_SOURCE), (want_tablet, TABLET_SOURCE), (want_pc, STENCIL)):
        if needed and not path.is_dir():
            raise RuntimeError(f'Folder unavailable: {path}')
    CACHE.mkdir(parents=True, exist_ok=True)
    lock = claim_single_run()
    if lock is None:
        print('Another brush sync is already running. Its window will list what it added.')
        return ALREADY_RUNNING
    run = Run()
    pc_added = tablet_sent = None
    if want_pc:
        progress('Checking F:\\Brushes\\PC for new brushes')
        pc_added = run.to_pc()
    serial = None
    if want_tablet:
        progress('Checking whether the tablet is connected')
        serial = tablet_serial()
        if serial:
            progress('Checking F:\\Brushes\\Tablet against the tablet')
            tablet_sent = run.to_tablet(serial)
    print(summary(want_tablet, serial, pc_added, tablet_sent, run))
    if run.failures:
        return FAILED
    return TABLET_MISSING if want_tablet and not serial else 0


def summary(want_tablet, serial, pc_added, tablet_sent, run):
    def bullets(root, items):
        lines = []
        for top, count in items.items():
            if (root, top) in run.textures:
                line = describe(root, top, count, 'texture')
            else:
                line = describe(root, top, count)
            if (root, top) in run.tagged:
                line += ' - tagged so it shows in the brush list'
            if run.leftover.get((root, top)):
                line += ' - left alone: ' + ', '.join(run.leftover[(root, top)])
            if run.updated.get((root, top)):
                line += ' - replaced the older ' + ', '.join(run.updated[(root, top)])
            lines.append('  • ' + line)
        return lines

    def skipped(root):
        lines = []
        if run.unusable.get(root):
            lines.append('  Nothing Krita can use, left alone: ' + ', '.join(run.unusable[root]))
        if run.superseded.get(root):
            lines.append('  Skipped older copies: ' + '; '.join(run.superseded[root]))
        return lines

    lines = []
    if pc_added is not None:
        if pc_added:
            lines.append('Added to Krita on this PC:')
            lines += bullets(PC_SOURCE, pc_added)
        else:
            lines.append('Nothing new for Krita on this PC.')
        lines += skipped(PC_SOURCE)
    if want_tablet:
        if lines:
            lines.append('')
        if not serial:
            lines.append('Tablet: not connected. Connect it and click again.')
        elif tablet_sent:
            lines.append('Sent to the tablet:')
            lines += bullets(TABLET_SOURCE, tablet_sent)
        else:
            lines.append('Nothing new for the tablet.')
        if serial:
            lines += skipped(TABLET_SOURCE)
    if pc_added or tablet_sent:
        lines.append('')
        lines.append('Restart Krita' + (' on the tablet' if tablet_sent and not pc_added else '') + ' to see the new brushes.')
        if run.approximations:
            lines.append(f'BrushPort approximated {run.approximations} settings while converting.')
    if run.failures:
        lines.append('')
        lines.append('Problems:')
        lines += ['  • ' + failure for failure in run.failures]
    return '\n'.join(lines)


if __name__ == '__main__':
    chosen = sys.argv[1].lower() if len(sys.argv) > 1 else 'all'
    if chosen not in MODES:
        print(f'Unknown mode {chosen!r}: use pc, tablet or all.')
        sys.exit(FAILED)
    try:
        sys.exit(main(chosen))
    except Exception as exc:
        print('Brush sync failed: ' + str(exc))
        sys.exit(FAILED)
