"""Small authenticated loopback transport for the existing profile/configurator.

No directory handler, requested paths, shell, uploads or network lookups. Imported
only for the explicitly local server command; standalone report files stay static.
"""
from collections import deque
from contextlib import redirect_stdout, redirect_stderr
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
from html import escape
import io
from io import StringIO
import ipaddress
import json
import math
from pathlib import Path
import secrets
import socketserver
import sys
import time
import threading
from urllib.parse import parse_qs, urlsplit

from .config import config_from_yaml, read_config, validate_config
from .configure import build_schema, render_page
from .connectors import CSVConnector
from .models import ProfilingResult, SchemaContract

MAX_BODY = 65536
# Whole-request read budget. Each read already times out after READ_TIMEOUT, but a
# client trickling a byte per read would otherwise hold the one-request-at-a-time
# loop forever, so idle expiry never ran and Stop could not get through.
READ_TIMEOUT = 2
REQUEST_DEADLINE = 10  # seconds; also never past the session's idle expiry (Handler.setup)
_GUARD_INSTALLED = False
_DENIED = []
# Profiling redirects the process's stdout/stderr; the desktop launcher (spec 031)
# takes this same lock so its own captured runs never interleave with a rerun.
PROFILE_LOCK = threading.RLock()


def _loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError):
        return False


def network_guard(event, args):
    """Process-wide guard: no DNS or socket address beyond numeric loopback."""
    denied = False
    if event in {'socket.connect', 'socket.bind', 'socket.sendto'}:
        address = args[-1]
        denied = not isinstance(address, tuple) or not _loopback(address[0])
    elif event in {'socket.getaddrinfo', 'socket.gethostbyname'}:
        denied = not _loopback(args[0])
    elif event in {'socket.gethostbyaddr', 'socket.getnameinfo', 'urllib.Request'}:
        denied = True
    if denied:
        _DENIED.append(event)
        raise RuntimeError('outbound networking disabled in guide serve')


def install_network_guard():
    global _GUARD_INSTALLED
    if not _GUARD_INSTALLED:
        sys.addaudithook(network_guard)
        _GUARD_INSTALLED = True


class Session:
    """Only startup paths can reach the profiler; request content is config only."""
    def __init__(self, data, out, config=None, *, idle_timeout=1800):
        if not math.isfinite(idle_timeout) or idle_timeout <= 0:
            raise ValueError('idle timeout must be positive and finite')
        self.data = Path(data)
        self.fixed_data = self.data.resolve(strict=True)
        self.out = Path(out).resolve()
        self.idle_timeout = idle_timeout
        self.token = secrets.token_urlsafe(32)
        self.origin = None
        self.stopped = False
        self.last_active = time.monotonic()
        self.events = deque(maxlen=200)
        self.raw = read_config(config) if config else {}
        self.rerun(json_to_yaml(self.raw))

    def check_paths(self):
        if self.data.resolve(strict=True) != self.fixed_data:
            raise ValueError('startup data path changed')
        if self.out.resolve() != self.out:
            raise ValueError("startup output directory changed")
        if not self.out.parent.exists():
            # Resolve/create the chosen directory only at startup; no request paths.
            self.out.parent.mkdir(parents=True, exist_ok=True)
        for name in ('server-config.yaml', 'serve.log', 'report.html', 'report.md', 'guide-profile.json'):
            p = self.out / name
            if p.is_symlink() or (p.exists() and (p.stat().st_nlink != 1 or p.resolve() == self.fixed_data)):
                raise ValueError('unsafe fixed output destination')
        if self.out.exists() and not self.out.is_dir():
            raise ValueError('output must be a directory')

    def log(self, action):
        # Fixed event labels only; no request line, token, config or data in logs.
        self.events.append(action)
        self.check_paths()
        (self.out / 'serve.log').write_text('\n'.join(self.events)+'\n', encoding='utf-8')

    def rerun(self, contents):
        if len(contents.encode('utf-8')) > MAX_BODY:
            raise ValueError('configuration is too large')
        raw = config_from_yaml(contents)
        cfg = validate_config(raw)
        self.check_paths()
        from .reshape import apply as reshape_apply
        data = reshape_apply(CSVConnector(self.data, SchemaContract(**cfg['schema'])).load(), cfg)
        validate_config(raw, list(data.frame.columns))
        before = len(_DENIED)
        self.out.mkdir(parents=True, exist_ok=True)
        config = self.out / 'server-config.yaml'
        config.write_text(contents, encoding='utf-8', newline='\n')
        from .cli import main
        with PROFILE_LOCK, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            code = main(['profile', str(self.data), '--config', str(config), '--out', str(self.out)])
        if code or len(_DENIED) != before:
            raise ValueError('profile failed; review the configuration locally')
        result = ProfilingResult.load(self.out / 'guide-profile.json')
        if result.document['source']['sha256'] != data.source['sha256']:
            raise ValueError('CSV changed during profile; retry with a stable file')
        self.schema = build_schema(result.document, data.frame, raw)
        self.raw = raw
        self.last_active = time.monotonic()
        self.log('profile completed')

    def page(self):
        page = render_page(self.schema)
        url = '/report?token=' + self.token
        toolbar = ('<section id="local-session"><h2>Local rerun session</h2>'
                   '<p>This session uses the startup CSV and output directory only. '
                   'Idle expiry: '+str(self.idle_timeout)+' seconds. Saved reports work after Stop.</p>'
                   '<button id="rerun" type="button" hidden>Rerun with this configuration</button> '
                   '<button id="stop" type="button" hidden>Stop local server</button>'
                   '<p id="session-status" role="status">Ready</p>'
                   '<noscript><p>JavaScript is off: copy YAML and use the profile command below; Stop from the terminal with Ctrl+C.</p></noscript>'
                   '<iframe id="local-report" title="Standalone profile report" sandbox="allow-scripts" '
                   'style="width:100%;height:70vh;border:1px solid currentColor" src="'+escape(url, quote=True)+'"></iframe></section>')
        script = '''<script>
(function(){
const token=TOKEN;
const state=document.getElementById('session-status');let reportTab=null;
// A tab that shows the sandboxed report has an opaque origin, so this page cannot write into it.
// Replace it with a blank page first (about:blank takes this page's origin), then write the status,
// so a stale report never stays on screen while a rerun runs or after one fails.
async function show(tab,text){
 if(!tab||tab.closed)return;
 const write=()=>{tab.document.title='Fathom: '+text;tab.document.body.textContent=text;};
 try{write();return;}catch(e){}
 try{tab.location.replace('about:blank');}catch(e){return;}
 for(let i=0;i<40;i++){await new Promise(r=>setTimeout(r,25));try{if(tab.document.body&&tab.document.URL==='about:blank'){write();return;}}catch(e){}}
}
document.getElementById('rerun').hidden=false;document.getElementById('stop').hidden=false;
async function send(route,body){
 const response=await fetch('/'+route+'?token='+token,{method:'POST',headers:{'Content-Type':'application/yaml'},body:body,credentials:'omit',cache:'no-store'});
 if(!response.ok)throw new Error('Request rejected ('+response.status+'). Check the configuration.');
 return response.json();
}
document.getElementById('rerun').onclick=async function(){
 this.disabled=true;state.textContent='Profiling the fixed local CSV…';
 // Spec 038: open the tab during the click (popup blockers allow it then), fill it once the profile is done.
 // One tab is reused across reruns (this page keeps the handle). /report is served with a CSP sandbox,
 // so the report runs in an opaque origin: it cannot read this page or navigate it.
 let tab=reportTab&&!reportTab.closed?reportTab:null,blocked=false;
 if(!tab){tab=window.open('','fathom-updated-report');if(tab)reportTab=tab;else blocked=true;}
 await show(tab,'Profiling the fixed local CSV…');
 try{const answer=await send('rerun',document.getElementById('yaml').textContent);const frame=document.getElementById('local-report');await new Promise(resolve=>{frame.onload=resolve;frame.src=answer.report;});
  if(tab&&!tab.closed){tab.location.replace(answer.report);tab.focus();state.textContent='Report updated and opened in a new tab.';}
  else if(blocked){state.textContent='Report updated below. Your browser blocked the new tab; allow pop-ups for this page to open it there.';}
  else{state.textContent='Report updated below. The report tab was closed; Rerun opens a new one.';}}
 catch(e){state.textContent=e.message;await show(tab,'Rerun failed: '+e.message+' The previous report is not current.');}finally{this.disabled=false;}
};
document.getElementById('stop').onclick=async function(){try{await send('stop','');state.textContent='Stopped. Saved reports remain available on disk.';document.getElementById('rerun').disabled=true;this.disabled=true;}catch(e){state.textContent=e.message;}};
})();</script>'''.replace('TOKEN', json.dumps(self.token))
        # Controls exist only in this ephemeral response, never in saved HTML.
        frame_at = toolbar.index('<iframe')
        controls = toolbar[:frame_at]+'<p>After Rerun, the updated report opens in a new tab (and below).</p><a href="#live-report">Read updated report</a></section>'
        frame = '<section id="live-report"><h2>Updated standalone report</h2>'+toolbar[frame_at:]
        return page.replace('<p class="legend">', controls+'<p class="legend">', 1).replace('Nothing here changes the data or runs new analysis.', 'Controls edit YAML only; Rerun runs the fixed local profile.').replace('</body>', frame+script+'</body>')


def json_to_yaml(raw):
    import yaml
    return yaml.safe_dump(raw, sort_keys=False, allow_unicode=True)


class LocalServer(HTTPServer):
    def server_bind(self):
        # HTTPServer's default calls getfqdn: avoid reverse lookup entirely.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(READ_TIMEOUT)
        return connection, address


class _DeadlineReader(io.RawIOBase):
    """Socket reads that share one deadline: the request line, headers and body together."""
    def __init__(self, connection, deadline):
        self.connection, self.deadline = connection, deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('request deadline passed')
        self.connection.settimeout(min(left, READ_TIMEOUT))
        return self.connection.recv_into(buffer)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args):
        pass  # Base handler would leak token-bearing request URLs.

    @property
    def session(self):
        return self.server.session

    def setup(self):
        super().setup()
        # The whole-request cap, but never past the session's own idle expiry: a trickled
        # request must not keep an aged session alive (FTH-SERVE-REQ-B@1).
        s = self.session
        deadline = min(time.monotonic()+REQUEST_DEADLINE, s.last_active+s.idle_timeout)
        self.rfile.close()  # the base reader; the socket itself stays open
        self.rfile = io.BufferedReader(_DeadlineReader(self.connection, deadline))

    def respond(self, status, body, content_type='text/plain; charset=utf-8', sandbox=False):
        if isinstance(body, str): body = body.encode('utf-8')
        self.connection.settimeout(READ_TIMEOUT)  # the read deadline may have left a shorter one
        self.send_response(status)
        for name, value in {
            'Content-Type': content_type, 'Content-Length': str(len(body)),
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'Connection': 'close',
            'Content-Security-Policy': "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src data:; connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'" + ('; sandbox allow-scripts' if sandbox else ''),
        }.items(): self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
        self.close_connection = True

    def send_error(self, code, message=None, explain=None):
        self.respond(code, 'Request rejected')

    def parse_request(self):
        if not super().parse_request(): return False
        if self.request_version == 'HTTP/0.9':
            # No headers to check Host/Origin against (and none parsed to read).
            self.respond(400, 'Request rejected'); return False
        s = self.session
        host = self.headers.get_all('Host', [])
        origins = self.headers.get_all('Origin', [])
        if host != [s.origin.removeprefix('http://')] or len(origins) > 1 or (origins and origins != [s.origin]) or (self.command == 'POST' and origins != [s.origin]):
            self.respond(403, 'Host/Origin rejected'); return False
        try:
            u = urlsplit(self.path)
            params = parse_qs(u.query, keep_blank_values=True, strict_parsing=True)
            token = params.get('token', [])
            valid = (self.path.startswith('/') and not self.path.startswith('//') and not u.scheme and not u.netloc and not u.fragment and set(params) == {'token'} and len(token) == 1 and hmac.compare_digest(token[0], s.token))
        except (ValueError, TypeError): valid = False
        if not valid:
            self.respond(403, 'Session token rejected'); return False
        self.route = u.path
        s.last_active = time.monotonic()
        return True

    def do_GET(self):
        if self.route == '/':
            self.respond(200, self.session.page(), 'text/html; charset=utf-8')
        elif self.route == '/report':
            self.session.check_paths()
            self.respond(200, (self.session.out / 'report.html').read_bytes(), 'text/html; charset=utf-8', sandbox=True)
        else: self.respond(404, 'Unknown resource')

    def do_POST(self):
        if self.route not in {'/rerun', '/stop'}:
            self.respond(404, 'Unknown resource'); return
        lengths = self.headers.get_all('Content-Length', [])
        if self.headers.get_all('Transfer-Encoding', []) or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            self.respond(400, 'A single bounded Content-Length is required'); return
        if len(lengths[0]) > 8:
            self.respond(413, 'Body too large'); return
        size = int(lengths[0])
        if size > MAX_BODY or (self.route == '/stop' and size):
            self.respond(413, 'Body too large'); return
        types = self.headers.get_all('Content-Type', [])
        if len(types) != 1 or types[0].split(';')[0].strip() not in {'application/yaml', 'text/yaml'}:
            self.respond(415, 'YAML only'); return
        try:
            body = self.rfile.read(size)
            if len(body) != size: raise ValueError('Incomplete body')
            if self.route == '/stop':
                self.session.stopped = True
                self.session.log('stop requested')
                answer = {'stopped': True}
            else:
                self.session.rerun(body.decode('utf-8'))
                answer = {'report': '/report?token='+self.session.token}
            self.respond(200, json.dumps(answer), 'application/json')
        except (ValueError, OSError, RuntimeError, RecursionError) as error:
            # Error details may contain a hostile YAML payload: do not echo/log it.
            self.respond(400, 'Configuration rejected; use guide validate locally for details')
        except Exception as error:
            import yaml
            if isinstance(error, yaml.YAMLError):
                self.respond(400, 'Invalid YAML')
            else: raise


def create_server(data, out, config=None, *, host='127.0.0.1', idle_timeout=1800):
    if host != '127.0.0.1': raise ValueError('serve binds only 127.0.0.1')
    install_network_guard()
    session = Session(data, out, config, idle_timeout=idle_timeout)
    server = LocalServer((host, 0), Handler)
    server.session = session
    session.origin = 'http://127.0.0.1:'+str(server.server_port)
    server.timeout = min(.2, idle_timeout)
    return server


def serve_until_stopped(server):
    """The one session loop: Stop, idle expiry or Ctrl+C; used by the CLI and the launcher."""
    s = server.session
    try:
        while not s.stopped and time.monotonic()-s.last_active < s.idle_timeout:
            server.handle_request()
        s.log('session closed')
    except KeyboardInterrupt:
        s.log('terminal stop')
    finally:
        server.server_close()


def run(data, out, config=None, *, host='127.0.0.1', idle_timeout=1800):
    server = create_server(data, out, config, host=host, idle_timeout=idle_timeout)
    s = server.session
    print(s.origin+'/?token='+s.token, flush=True)
    print('guide: local fixed-file session; Ctrl+C or Stop; idle '+str(idle_timeout)+'s; log '+str(s.out/'serve.log'), flush=True)
    serve_until_stopped(server)
    return 0
