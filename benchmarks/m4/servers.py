"""Server recipes for the local macOS benchmark. No global configuration."""
import gzip
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager
from importlib.metadata import distribution
from pathlib import Path

HOST = '127.0.0.1'
SERVERS = ('apache', 'rclone', 'webdav', 'dufs', 'wsgidav', 'nginx', 'blood')
MODULES = ('mpm_prefork', 'unixd', 'authz_core', 'dav', 'dav_fs')


def command(name, d, port, args):
    root = d / 'root'
    bins = args.bin_dir
    if name == 'apache':
        # -X keeps the single worker in the measured process.
        cfg = ''.join(f'LoadModule {m}_module /usr/libexec/apache2/mod_{m}.so\n'
                      for m in MODULES)
        cfg += f'''ServerRoot "{d}"
ServerName {HOST}
Listen {HOST}:{port}
PidFile "{d}/httpd.pid"
ErrorLog "{d}/error.log"
LogLevel warn
DavLockDB "{d}/dav-lock"
DocumentRoot "{root}"
<Directory "{root}">
    Require all granted
    Dav On
</Directory>
'''
        (d / 'httpd.conf').write_text(cfg)
        return ['/usr/sbin/httpd', '-X', '-d', str(d), '-f', str(d / 'httpd.conf')]
    if name == 'nginx':
        # Single foreground worker. Only the upstream built-in DAV module.
        (d / 'logs').mkdir()
        cfg = f'''daemon off;
master_process off;
worker_processes 1;
pid nginx.pid;
error_log error.log warn;
events {{ worker_connections 256; }}
http {{
    access_log off;
    client_max_body_size 8m;
    server {{
        listen {HOST}:{port};
        root "{root}";
        location / {{
            dav_methods PUT DELETE MKCOL COPY MOVE;
            create_full_put_path on;
        }}
    }}
}}
'''
        (d / 'nginx.conf').write_text(cfg)
        return [str(bins/'nginx'), '-p', str(d)+'/', '-c', str(d/'nginx.conf')]
    if name == 'rclone':
        (d / 'rclone.conf').touch()
        return [str(bins/'rclone'), 'serve', 'webdav', str(root), '--addr', f'{HOST}:{port}',
                '--config', str(d/'rclone.conf'), '--vfs-cache-mode', 'off',
                '--poll-interval', '0', '--log-level', 'ERROR']
    if name == 'webdav':
        cfg = dict(address=HOST, port=port, directory=str(root), permissions='CRUD', users=[])
        (d / 'webdav.json').write_text(json.dumps(cfg, indent=2))
        return [str(bins/'webdav'), '-c', str(d/'webdav.json')]
    if name == 'dufs':
        return [str(bins/'dufs'), '-b', HOST, '-p', str(port), '--allow-upload',
                '--allow-delete', '--log-format', '', str(root)]
    if name == 'wsgidav':
        return [str(Path(sys.prefix) / 'bin/wsgidav'), '--no-config', '--server', 'cheroot',
                '--host', HOST, '--port', str(port), '--root', str(root),
                '--auth', 'anonymous', '-qqq']
    if name == 'blood':
        return [str(args.blood), str(root), '--port', str(port)]
    raise ValueError(name)


def stop(proc, sample):
    if proc.poll() is not None:
        raise RuntimeError('early exit')

    def expired(*_):
        raise TimeoutError('SIGTERM deadline')

    prior = signal.signal(signal.SIGALRM, expired)
    try:
        signal.alarm(5)
        t = time.perf_counter_ns()
        os.kill(proc.pid, signal.SIGTERM)
        code = proc.wait()
        sample.extend([time.perf_counter_ns() - t, code])
    except TimeoutError:
        proc.kill()
        proc.wait()
        sample.extend([None, None])
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prior)


@contextmanager
def start(name, d, args, seed, sample):
    for folder in ('root', 'home', 'tmp'):
        (d / folder).mkdir()
    if seed:
        (d / 'root/ready.bin').write_bytes(seed)
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
        argv = command(name, d, port, args)
        home = str(d / 'home')
        env = dict(HOME=home, TMPDIR=str(d / 'tmp')+'/', LC_ALL='C',
                   PATH='/usr/bin:/bin:/usr/sbin:/sbin', PYTHONNOUSERSITE='1',
                   XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home)
    with (d / 'server.log').open('wb') as log:
        t = time.perf_counter_ns()
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, cwd=d, stdout=log,
                                stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            yield proc, port, t
        finally:
            stop(proc, sample)


def payload(name, args):
    if name == 'apache':
        paths = {'httpd': Path('/usr/sbin/httpd')}
        for m in MODULES:
            paths[f'modules/mod_{m}.so'] = Path(f'/usr/libexec/apache2/mod_{m}.so')
        return paths
    if name == 'wsgidav':
        paths = {}
        for package in ('WsgiDAV', 'cheroot', 'defusedxml', 'Jinja2', 'PyYAML',
                        'MarkupSafe', 'jaraco.functools', 'json5', 'more-itertools'):
            dist = distribution(package)
            for f in dist.files:
                if '__pycache__' in f.parts or f.suffix == '.pyc' or any(
                        part.endswith('.dist-info') for part in f.parts):
                    continue
                path = dist.locate_file(f).resolve(strict=True)
                rel = path.relative_to(Path(sys.prefix).resolve())
                if rel.parts[0] != 'bin' or path.name == 'wsgidav':
                    paths[str(rel)] = path
        return paths
    if name == 'blood':
        return {'blood-dav': args.blood}
    return {name: args.bin_dir / name}


def archive_size(files):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, filename='', mode='wb', mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode='w|', format=tarfile.GNU_FORMAT) as tar:
            for key, path in sorted(files.items()):
                info = tarfile.TarInfo(key)
                info.size = path.stat().st_size
                info.mode = 0o755 if os.access(path, os.X_OK) else 0o644
                with path.open('rb') as src:
                    tar.addfile(info, src)
    return buf.tell()


def sizes(name, args):
    files = payload(name, args)
    result = dict(server=name, kind='SIZE', raw=sum(p.stat().st_size for p in files.values()),
                  archive=archive_size(files))
    if name == 'blood':
        # Test the actual make release output. Use a separate copy only for size estimates.
        with args.blood.open('rb') as f:
            result['gzip'] = len(subprocess.check_output(['/usr/bin/gzip', '-n', '-9', '-c'], stdin=f))
        with tempfile.TemporaryDirectory(prefix='m4-size-') as tmp:
            copy = Path(tmp) / 'blood-dav'
            subprocess.run(['/usr/bin/strip', '-o', copy, args.blood], check=True)
            result['stripped'] = copy.stat().st_size
            result['stripped_archive'] = archive_size({'blood-dav': copy})
    return result
