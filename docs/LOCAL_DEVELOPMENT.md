# Local development

Needs Python 3.12 and Node 22.13 or newer. Docker is only for building the inference image.

```bash
make install
make dev      # http://127.0.0.1:3100, sign in with any email and password
```

`make dev` runs the real API code, model and scan pipeline on in-memory storage. Data is lost on restart. Sign-in is a development stand-in that
exists only outside production builds. To see a decision overturned, sign out and sign in with a second email.

| Command | Does |
|---|---|
| `make check` | Lint, types, Python tests with coverage, frontend tests and build, template validation |
| `make frontend-e2e` | Browser tests; the release flow uses no mocks |
| `make train` | Retrain and re-evaluate (about four minutes, needs `model_pipeline/requirements-train.txt`) |
| `python3.12 -m scripts.model_card` | Rewrite the model card from the bundle |
| `python3.12 -m scripts.make_sample` | Rewrite the demo batch |

Set `PYTHON=path/to/python` for `make` and the browser tests to use a virtual environment.
