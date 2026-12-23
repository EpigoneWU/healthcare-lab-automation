"""Bundle the built dashboard into one file that opens without a web server."""
from pathlib import Path
import re
import sys

dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
html = (dist / "index.html").read_text()
html = re.sub(r'<link rel="icon"[^>]*>', '<link rel="icon" href="data:,">', html)
script = next((dist / "assets").glob("index-*.js")).read_text()
styles = next((dist / "assets").glob("index-*.css")).read_text()
html = re.sub(r'<script type="module"[^>]*></script>', '', html)
html = re.sub(r'<link rel="stylesheet"[^>]*>', lambda _: f"<style>{styles}</style>", html)
script = script.replace("</script", r"<\/script")
html = html.replace("</body>", f'<script type="module">{script}</script></body>')
Path(sys.argv[1]).write_text(html)
