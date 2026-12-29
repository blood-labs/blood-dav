"""Build child arguments for locally installed reference servers. No installers."""
import os
from pathlib import Path
import socket
import subprocess
import sys


def apache(binary, root, user, password, env):
    """macOS system Apache in one unprivileged process with disposable state."""
    tmp = root.parent
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    subprocess.run(["/usr/sbin/htpasswd", "-ciB", "users", user], input=password + "\n",
                   text=True, cwd=tmp, env=env, check=True, capture_output=True)
    modules = ("mpm_worker", "unixd", "authn_core", "authn_file", "authz_core", "authz_user",
               "auth_basic", "dav", "dav_fs")
    loads = "\n".join(f"LoadModule {m}_module /usr/libexec/apache2/mod_{m}.so" for m in modules)
    config = tmp / "httpd.conf"
    config.write_text(f"""ServerRoot "{tmp}"
{loads}
ServerName 127.0.0.1
Listen 127.0.0.1:{port}
DefaultRuntimeDir "{tmp}"
PidFile httpd.pid
ErrorLog errors.log
User #{os.geteuid()}
Group #{os.getegid()}
ServerLimit 1
ThreadsPerChild 32
MaxRequestWorkers 32
DavLockDB locks
DocumentRoot "{root}"
<Directory />
  AllowOverride None
  Require all denied
</Directory>
<Directory "{root}">
  Options None
  DAV On
  FileETag Digest
  AuthType Basic
  AuthName "{user}"
  AuthUserFile "{tmp}/users"
  Require valid-user
</Directory>
""")
    return [binary, "-X", "-f", str(config)], port


def prepare(args, mode, root, env):
    binary = str(args.binary)
    username, password = env["BLOOD_DAV_AUTH"].split(":", 1)
    target = "--memory" if mode == "memory" else str(root)
    if args.adapter:
        return [str(args.adapter), binary, target, "--port", "0"], None
    if args.server == "blood-dav":
        return [binary, target, "--port", "0"], None
    if args.server == "apache":
        return apache(binary, root, username, password, env)
    if args.server == "rclone":
        env.update(RCLONE_USER=username, RCLONE_PASS=password, RCLONE_REALM=username)
        target = ":memory:" if mode == "memory" else str(root)
        return [binary, "serve", "webdav", target, "--addr", "127.0.0.1:0",
                "--config", "/dev/null", "--cache-dir", str(root.parent)], None
    raise ValueError("missing adapter")


def check_args(parser, args):
    if args.server == "blood-dav":
        if args.adapter:
            parser.error("adapters are only for reference servers")
        args.binary = args.binary or Path("build/blood-dav")
    else:
        if not args.binary or not args.version_label:
            parser.error("provide the reference --binary and --version-label")
        if not args.adapter:
            if args.server == "apache":
                if sys.platform != "darwin" or os.geteuid() == 0 or args.mode != "disk":
                    parser.error("Apple Apache requires non-root macOS and --mode disk")
            elif args.server != "rclone":
                parser.error("this reference server requires --adapter")
