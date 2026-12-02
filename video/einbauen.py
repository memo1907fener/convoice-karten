# Ergänzt funk-api um die Auslieferung des Videos zu den Vordergrunddiensten.
# Aufruf: python3 einbauen.py /opt/livekit/api/server.js   — ändert nichts, wenn es schon drin ist.
import shutil
import sys

p = sys.argv[1]
s = open(p, encoding='utf-8').read()
if 'function sendVideo(' in s:
    print('schon eingebaut')
    sys.exit(0)

route = "  if (req.method === 'GET' && Object.prototype.hasOwnProperty.call(scripts, url)) return sendScript(res, scripts[url]);\n"
start = "const server = http.createServer(function (req, res) {\n"
assert s.count(route) == 1, 'Stelle für die Route nicht gefunden'
assert s.count(start) == 1, 'Stelle für die Funktion nicht gefunden'

function = r'''// Kurzes Video zu den Vordergrunddiensten der App Convoice, fuer die Pruefung durch Google Play.
function sendVideo(req, res) {
  const file = path.join(__dirname, 'public', 'vordergrunddienste.mp4');
  fs.stat(file, function (err, stat) {
    if (err || !stat.isFile()) return send(res, 404, { error: 'not_found' });
    const range = /^bytes=(\d*)-(\d*)$/.exec(String(req.headers.range || ''));
    const partial = Boolean(range && (range[1] || range[2]));
    let from = 0;
    let to = stat.size - 1;
    if (partial) {
      if (range[1]) {
        from = Number(range[1]);
        if (range[2]) to = Math.min(to, Number(range[2]));
      } else {
        from = Math.max(0, stat.size - Number(range[2]));
      }
      if (from > to) {
        res.writeHead(416, { 'Content-Range': 'bytes */' + stat.size });
        return res.end();
      }
    }
    const head = {
      'Content-Type': 'video/mp4',
      'Content-Length': to - from + 1,
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'public, max-age=3600'
    };
    if (partial) head['Content-Range'] = 'bytes ' + from + '-' + to + '/' + stat.size;
    res.writeHead(partial ? 206 : 200, head);
    fs.createReadStream(file, { start: from, end: to }).on('error', function () { res.destroy(); }).pipe(res);
  });
}

'''
s = s.replace(start, function + start)
s = s.replace(route, route + "  if (req.method === 'GET' && url === '/api/video/vordergrunddienste.mp4') return void sendVideo(req, res);\n")
shutil.copyfile(p, p + '.vor-video')
with open(p, 'w', encoding='utf-8') as handle:
    handle.write(s)
print('eingebaut')
