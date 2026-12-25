# The website

A static site: `next build` turns it into plain files in `out/`, and everything it shows comes
from the JSON files in `public/data`.

```bash
uv run python scripts/export.py data/arena.db web/public/data  # in the main folder: update the data
cd web
npm install
npm run dev    # http://localhost:3000
npm test       # the replay logic
npm run build  # the finished site, in out/
```
