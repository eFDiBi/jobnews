# jobnews
Simplify job applications process

## Adding a job manually

Besides Scout's Gmail alerts, you can add a job yourself. It is created with status `found` and source `manual`, with no Scout score or enrichment, and Tailor picks it up before Scout jobs. Duplicates (same company, title and URL) are reported and not created.

### Telegram: `/agregar`

```
/agregar
Empresa: Acme
Rol: Engineering Manager
URL: https://acme.com/jobs/1
Color: #112233
Descripcion: Job description, any number of lines.
```

`Empresa`, `Rol` and `Descripcion` are required; `URL` and `Color` are optional. Keys ignore case and accents. `Descripcion` must be last and takes the rest of the message. Sending `/agregar` alone replies with this template.

### CLI: `--mode add`

```bash
python -m jobnews --mode add --company "Acme" --title "Engineering Manager" \
  --url https://acme.com/jobs/1 --description-file description.txt
```

| Option | Meaning |
|---|---|
| `--company`, `--title` | Required |
| `--description` / `--description-file` | One is required; they are mutually exclusive. `-` reads stdin |
| `--url` | Optional, `http` or `https` |
| `--brand-color` | Optional hex color, e.g. `#112233` |
| `--tailor-now` | Run Tailor right after creating the job |

Exit code is 0 on creation and 1 on validation error, duplicate or unreachable database. `--dry-run` validates and checks for duplicates without writing.

With the `worker` role the job is sent through the Sync API and is tailored by the cloud process on its next Tailor run. `--tailor-now` only prints that Tailor runs in the cloud.

See the [guide index](docs/README.md) for the full setup, developer and configuration guides (in Spanish).
