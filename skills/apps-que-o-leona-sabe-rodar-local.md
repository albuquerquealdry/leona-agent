---
titulo: Apps que o leona sabe rodar local
descricao: para o 'rodar local' do card funcionar sem ajuste
---

O botão/pedido "rodar local" do leona detecta o app sozinho, nesta ordem:
- `package.json` com `next` (roda `next dev`), com `vite`, ou com script `dev`/`start`.
- Python: `main.py`, `app/main.py`, `app.py`, `src/main.py`, `backend/main.py`, `backend/app/main.py`, `api/main.py` ou `server/main.py`, contendo `FastAPI(` (uvicorn `<modulo>:app`) ou `Flask(`. Dependências em `requirements.txt` na raiz ou na pasta do app.
- Site estático: `index.html` na raiz, em `static/`, `public/` ou `web/`.
Se você criar o app em outro lugar, o dono não consegue ver rodando. Imports Python devem funcionar rodando da raiz do repo (ex: `from backend.database import ...`).
