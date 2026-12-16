# Guía de Puesta en Marcha — De Cero a Ejecución Real

Para que el sistema pase del modo simulación a operar en vivo con tus cuentas reales, necesitás **4 credenciales** y **1 ejecución de arranque**. Las credenciales las podés resolver desde el navegador y la app de Telegram del celular. El resto se hace en tu PC.

> **Seguridad:** todos los valores de esta guía (`123456789:AAA...`, `AIza...`, etc.) son placeholders. Tu token del bot, tu API key y tu chat id son secretos: no los commitees, no los pegues en chats ni en capturas y no los dejes escritos en archivos del repo.

---

## Parte 1: Credenciales (se pueden resolver desde el celular, ~15 minutos)

Anotá los valores en un gestor de contraseñas. Evitá dejarlos en *Mensajes guardados* de Telegram o en notas sin protección: si más adelante tenés que rotar el token, esos lugares también hay que limpiarlos (ver la sección de rotación).

### Paso 1: Crear tu bot privado de Telegram y obtener tu Chat ID
1. Abrí Telegram y buscá la cuenta verificada **`@BotFather`**.
2. Enviale `/newbot`.
3. Elegí un nombre (ej. `Federico Job Copilot`) y un usuario terminado en `bot` (ej. `federico_job_copilot_bot`).
4. `@BotFather` te devuelve un token largo (`123456789:AAA...`). Ese es tu `TELEGRAM_BOT_TOKEN`.
5. Entrá al link de tu nuevo bot (`t.me/<tu_usuario>_bot`) y tocá **Iniciar** (`/start`). *(Si no le hablás primero, el bot no puede escribirte).*
6. Para saber tu ID numérico, buscá **`@userinfobot`**, tocá **Iniciar** y copiá el número que dice `Id: ...`. Ese es tu `TELEGRAM_CHAT_ID`.

> **Importante:** si `TELEGRAM_CHAT_ID` está vacío, el bot rechaza **todos** los chats (no responde a nadie). Y si falta `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID`, el daemon arranca igual pero sin Telegram, y lo avisa en el log (`Running daemon without Telegram`).

### Paso 2: Obtener la API Key de Gemini (`GEMINI_API_KEY`)
1. Entrá a **`https://aistudio.google.com/apikey`** con tu cuenta de Google.
2. Tocá **Create API key** (en un proyecto nuevo o existente).
3. Copiá la clave (empieza con `AIza...`). Esa es tu `GEMINI_API_KEY`.
   * *Nota:* el nivel gratuito de Google AI Studio alcanza para las corridas diarias de Scout, Tailor, Inbox y Prep.

### Paso 3: Generar `credentials.json` de Google (Gmail + Calendar)
Este paso permite que **Inbox** lea respuestas de recruiters, vea tus huecos libres en Calendar y deje borradores en Gmail (sin permiso de envío):
1. Entrá a **`https://console.cloud.google.com/`**.
2. Arriba a la izquierda, abrí el selector de proyectos y creá uno nuevo (ej. `job-agent-local`).
3. Menú lateral → **APIs y servicios** → **Biblioteca** y habilitá:
   * **Gmail API**
   * **Google Calendar API**
4. Volvé a **APIs y servicios** → **Pantalla de consentimiento de OAuth**:
   * Tipo **Externo** → **Crear**.
   * Completá el nombre de la app (`Job Agent`), tu correo de soporte y el de desarrollador.
   * En la pestaña **Público** (*Audience* / *Test users*), agregá tu propio email como **usuario de prueba** (así no hace falta verificar la app públicamente).
5. **Credenciales** → **+ Crear credenciales** → **ID de cliente de OAuth**:
   * Tipo de aplicación: **App de escritorio** (*Desktop app*).
   * **Crear** y descargá el JSON. Guardalo como **`credentials.json`**.

### Paso 4: Definir tus alertas de empleo (materia prima real para Scout)
Configurá **alertas de empleo** en LinkedIn, Get on Board o Indeed hacia tu correo, para tus roles objetivo (*Engineering Manager, IT Manager, Technical Product Manager, Technical Program Manager*). Si querés fuentes RSS adicionales, agregalas en `config.yaml`.

---

## ¿Desde qué carpeta ejecuto los comandos?

**Siempre desde la raíz del repo (`jobnews/`), con el entorno virtual activo. Nunca desde `jobnews/src/jobnews/`.** Esto vale para todos los comandos de esta guía, desde la instalación (Parte 2) hasta el daemon.

```text
jobnews/                      <-- ACÁ tenés que estar (raíz del repo)
├── pyproject.toml
├── config.yaml
├── cv_master.json
├── credentials.json          (lo ponés vos, Paso 3)
├── token.json                (lo crea la primera corrida real)
├── tracker.db                (lo crea el sistema)
├── daemon.log                (lo crea el sistema, en la carpeta desde la que ejecutás)
├── job_agents_phase2.py      (atajo de compatibilidad)
├── .venv/                    (tu entorno virtual)
├── output_applications/
├── playwright_profile/
├── fonts/
├── tests/
└── src/
    └── jobnews/              <-- NO ejecutes nada desde acá (es código fuente)
        ├── cli.py
        ├── __main__.py
        └── ...
```

### Paso a paso

1. **Abrí una terminal** (Terminal en macOS).
2. **Andá a la raíz del repo** con `cd`. Reemplazá la ruta por la tuya:
   ```bash
   cd ~/ruta/a/jobnews
   ```
   Si no sabés cuál es la ruta: escribí `cd ` (con el espacio) y **arrastrá la carpeta `jobnews` desde Finder a la ventana de Terminal**; se completa sola. Después Enter.
3. **Verificá que estás en el lugar correcto:**
   ```bash
   pwd
   ls
   ```
   `pwd` tiene que terminar en `.../jobnews` (no en `.../src` ni `.../src/jobnews`), y `ls` tiene que mostrar `pyproject.toml` y `config.yaml`.
4. **Activá el entorno virtual:**
   ```bash
   source .venv/bin/activate
   ```
   Sabés que está activo porque el prompt empieza con `(.venv)`, y porque `which python` muestra una ruta que termina en `jobnews/.venv/bin/python`. (La primera vez, el `.venv` se crea en la Parte 2.)
5. **Corré el comando:**
   ```bash
   python -m jobnews --mode once --dry-run
   ```

**Arreglo rápido:** si no estás seguro de dónde estás, hacé `cd ~/ruta/a/jobnews` (la raíz), repetí el paso 3 y volvé a correr el comando.

### ¿Qué pasa si lo corro desde otra carpeta?

Verificado con `--help` y el Python del `.venv`:

| Carpeta desde la que ejecutás | `python -m jobnews ...` | `python job_agents_phase2.py ...` (ruta relativa) | `daemon.log` queda en |
|---|---|---|---|
| `jobnews/` (raíz) | ✅ funciona | ✅ funciona | `jobnews/` ✅ |
| `jobnews/src/` | ⚠️ funciona | ❌ `can't open file '.../src/job_agents_phase2.py': [Errno 2] No such file or directory` | `jobnews/src/` ❌ |
| `jobnews/src/jobnews/` | ⚠️ funciona | ❌ mismo error, con `.../src/jobnews/job_agents_phase2.py` | `jobnews/src/jobnews/` ❌ (dentro del código fuente) |
| Otra carpeta (ej. el Escritorio) | ⚠️ funciona | ❌ mismo error | esa carpeta ❌ |

* **Por qué funciona igual:** `pip install -e .` deja el paquete disponible en todo el `.venv`, y los archivos importantes (`tracker.db`, `config.yaml`, `cv_master.json`, `credentials.json`, `token.json`, `playwright_profile/`, `output_applications/`, `fonts/`) se buscan siempre en la raíz del repo, sin importar dónde estés parado.
* **Por qué igual no conviene:** hay dos cosas que siguen a la carpeta actual. Una es `daemon.log`: se crea y se rota en la carpeta donde ejecutás, así que terminás con un log nuevo escondido en `src/` o en cualquier otro lado, y el de la raíz queda desactualizado. La otra es un `--config` con ruta relativa (`--config config.yaml`): si en esa carpeta no existe el archivo, el sistema crea un `config.yaml` por defecto ahí y usa ese en lugar del tuyo.
* **`src/jobnews/` es código fuente, no un lugar para ejecutar.** Correr los archivos sueltos desde ahí (`python cli.py` o `python __main__.py`) también anda con `--help`, pero es un uso no previsto: Python pone esa carpeta primero en la ruta de búsqueda, y sus archivos (`config.py`, `models.py`, `db.py`, `security.py`, `browser.py`, etc.) pasan a tapar módulos con el mismo nombre. En la prueba no dio error, pero no hay motivo para arriesgarlo. Usá `python -m jobnews`.
* **El atajo `job_agents_phase2.py`:** con ruta relativa solo existe en la raíz. Con ruta absoluta (`python /ruta/a/jobnews/job_agents_phase2.py ...`) funciona desde cualquier carpeta.
* **Sin el entorno virtual activo** (usando el `python3` del sistema) falla, porque ahí no están las dependencias: `python3 -m jobnews` da `No module named jobnews` y `python3 /ruta/a/jobnews/job_agents_phase2.py` da `ModuleNotFoundError: No module named 'pydantic'`. Si ves eso, te falta el paso 4 (`source .venv/bin/activate`).

---

## Parte 2: Instalación en tu computadora (~5 minutos)

Requiere **Python 3.12 o superior**. Desde la carpeta raíz del repo (ver la sección anterior):

1. **Ubicar archivos:** en la raíz del repo tienen que estar `config.yaml`, `cv_master.json` y el `credentials.json` del Paso 3.
2. **Crear y activar el entorno virtual:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. **Instalar el paquete (una sola vez):**
   ```bash
   pip install -e .
   playwright install chromium
   ```
   Para correr los tests también instalá las dependencias de desarrollo:
   ```bash
   pip install -e ".[dev]"
   python -m pytest tests -q
   ```
4. **Cargar las variables de entorno** (en la misma terminal donde vas a correr el sistema):
   ```bash
   export GEMINI_API_KEY="AIza..."
   export TELEGRAM_BOT_TOKEN="123456789:AAA..."
   export TELEGRAM_CHAT_ID="123456789"
   ```
   `GEMINI_API_KEY` es obligatoria para `--mode once` y `--mode daemon`, salvo que uses `--simulate`. Las dos de Telegram solo se usan en `--mode daemon`.

---

## Parte 3: Primera ejecución

> **Recordá:** todos los comandos de esta parte se corren desde la raíz del repo (`jobnews/`), con el entorno virtual activo (`(.venv)` en el prompt). Detalle en "¿Desde qué carpeta ejecuto los comandos?".

### 3.1 Probá primero sin escribir nada
```bash
python -m jobnews --mode once --dry-run
```
Con `--dry-run` los agentes corren sobre una copia temporal de `tracker.db`, sin escribir en la base real, en Gmail ni en el disco, sin Telegram y sin `daemon.log`. Tampoco crea `token.json`: si todavía no autorizaste Google, las partes que leen Gmail/Calendar van a fallar con el aviso de que no hay token válido. Es normal en esta primera prueba.

Si querés probar sin gastar cuota de Gemini, sumá `--simulate` (usa un "cerebro" de prueba en lugar de llamar a Gemini).

### 3.2 Primera corrida real (autoriza Google y crea `token.json`)
```bash
python -m jobnews --mode once
```
Se abre el navegador una vez para que autorices Gmail y Calendar. Al terminar se crea `token.json` en la raíz del repo y se imprime el reporte de estado.

**Migración de `tracker.db`:** si ya tenés una `tracker.db` de la versión anterior, en la primera corrida real se reescriben los hashes de deduplicación al algoritmo actual (una sola vez). Antes de tocar nada, se guarda un backup consistente junto a la base, con el nombre `tracker.db.bak-v0-<timestamp>`. Si el backup falla, la migración se aborta y no se modifica nada. Con `--dry-run` ni el backup ni la migración tocan tu base real.

### 3.3 Sesión de LinkedIn
```bash
python -m jobnews --mode login
```
Abre Chromium con un perfil persistente (`playwright_profile/`) en la página de login de LinkedIn. Iniciá sesión (y en Get on Board / Indeed si los usás) y **cerrá la ventana** del navegador para guardar la sesión. Este modo no necesita API key.

### 3.4 Encender el modo autónomo
```bash
python -m jobnews --mode daemon
```
Mirá el log de arranque: **no** tiene que aparecer `Running daemon without Telegram`. Después ya podés manejar todo desde Telegram.

---

## Referencia de modos y flags

Punto de entrada principal: `python -m jobnews ...` (desde la raíz del repo, con el entorno virtual activo).

| Modo (`--mode`) | Qué hace |
|---|---|
| `once` | Corre todos los agentes una vez, en orden: Scout, Tailor, Apply, Inbox, Prep y Status. Imprime el reporte de estado al final. |
| `daemon` | Queda corriendo con el scheduler y el bot de Telegram. |
| `demo` | Corre el pipeline completo una vez con 2 ofertas de ejemplo. **Es el modo por defecto** si no pasás `--mode`. |
| `backtest` | Lee alertas históricas de Gmail, las puntúa y muestra una tabla (empresa, puesto, score, decisión). Es de solo lectura sobre `tracker.db`. Requiere `backtest_gmail_query` bajo `agents.scout` en `config.yaml`. Guarda un reporte Markdown en `output_applications/`, salvo con `--dry-run`. |
| `login` | Abre el navegador para iniciar sesión en LinkedIn (ver 3.3). |
| `add` | Carga a mano una oferta en estado `found`, sin pasar por Scout (ver "Cargar una oferta a mano"). |

| Flag | Qué hace |
|---|---|
| `--dry-run` | Corre la lógica sin escribir en la DB, Gmail ni el filesystem. |
| `--simulate` | Usa el cerebro de prueba en lugar de llamar a Gemini (no hace falta `GEMINI_API_KEY`). |
| `--reset-db` | Borra y recrea el esquema de `tracker.db`. Pide confirmación (`y`/`yes`); con cualquier otra respuesta aborta sin tocar nada. **Borra todos los datos.** Si confirmás, después sigue con el modo elegido. |
| `--config RUTA` | Usa otro `config.yaml`. |
| `--max-emails N` | Solo `backtest`: máximo de mails de alertas a leer (por defecto 25). |
| `--enrich-top N` | Solo `backtest`: lee con Playwright la descripción web completa de las N mejores ofertas y las vuelve a puntuar (por defecto 0 = desactivado). |
| `--company`, `--title` | Solo `add`: empresa y puesto (obligatorios). |
| `--description TEXTO` / `--description-file RUTA` | Solo `add`: descripción de la oferta, en línea o desde un archivo (`-` lee la entrada estándar). Es obligatorio uno de los dos y no se pueden usar juntos. |
| `--url URL` | Solo `add`: URL de la oferta (opcional, `http` o `https`). |
| `--brand-color HEX` | Solo `add`: color de marca en hexadecimal, por ejemplo `#112233` (opcional). |
| `--tailor-now` | Solo `add`: corre Tailor apenas se crea la oferta. |

Ejemplos:
```bash
python -m jobnews --mode backtest --max-emails 40 --enrich-top 5
python -m jobnews --mode demo --simulate
python -m jobnews --mode once --simulate --dry-run
```

**Compatibilidad:** `python job_agents_phase2.py --mode once` (y el resto de los modos) sigue funcionando: es un shim que reenvía los argumentos a `jobnews.cli`. El script original de un solo archivo se conserva en `job_agents_phase2.py.bak`.

---

## Agenda del daemon

Los días y horarios de cada agente salen de `config.yaml` (zona horaria incluida). Lo que corre el daemon:

* **Scout** en sus horarios, y justo después **Tailor** (si Scout no falló).
* **Inbox** en sus horarios, y justo después **Prep** (si Inbox no falló).
* **Status** en sus horarios.
* **Apply** cada **15 minutos**.

Los horarios propios que pongas para `tailor` o `prep` en `config.yaml` se **ignoran** (corren encadenados; el log lo avisa). Un agente con `enabled: false` no se agenda. Si desactivás `tailor` o `prep`, se corta el encadenado correspondiente. Para cambiar el intervalo de Apply usá `apply_interval_minutes` (entero ≥ 1) en la entrada `apply` o a nivel superior de `config.yaml`.

---

## Telegram: comandos y botones

Solo se atiende el chat configurado en `TELEGRAM_CHAT_ID`; cualquier otro chat se ignora.

| Comando | Qué hace |
|---|---|
| `/status` | Responde con el reporte de estado del pipeline. |
| `/revisar` | Muestra hasta 5 borradores en estado `drafted`, cada uno con puntaje, por qué encaja y gaps detectados. |
| `/postular` | Muestra hasta 5 formularios en estado `ready_to_submit` esperando tu confirmación (con captura de pantalla si existe). |
| `/entrevistas` | Muestra hasta 5 dossiers de entrevista en estado `prep_ready`. |
| `/agregar` | Carga a mano una oferta (ver "Cargar una oferta a mano"). Sin texto, responde con la plantilla. |

Botones de aprobación:

* En cada borrador (`/revisar`): **Aprobar CV (-> approved)** y **Descartar** (pasa a `discarded`).
* En cada pre-envío (`/postular`): **OK Final — Marcar Enviada (applied)** y **Revisar Manual (needs_human)**.

Si la transición no está permitida desde el estado actual, el bot responde que no se pudo aplicar la acción y no cambia nada.

---

## Cargar una oferta a mano

Si encontraste una oferta por fuera de las alertas, podés cargarla directo. Queda en estado `found` con origen `manual`, sin puntaje de Scout y sin enriquecimiento. Tailor la toma antes que las ofertas de Scout y no cuenta contra `max_daily_drafts`. Desde ahí sigue el flujo normal (borrador, aprobación, Apply, etc.). Si ya existe una oferta con la misma empresa, puesto y URL, no se crea nada y se informa su id y estado.

### Desde Telegram: `/agregar`

Mandá un solo mensaje con este formato:

```
/agregar
Empresa: Acme
Rol: Engineering Manager
URL: https://acme.com/jobs/1
Color: #112233
Descripcion: Buscamos un EM para liderar un equipo de 8 personas.
Requisitos: 5+ años de experiencia...
```

* `Empresa`, `Rol` y `Descripcion` son obligatorios. `URL` y `Color` son opcionales.
* Las claves no distinguen mayúsculas ni acentos (`Descripción` y `descripcion` valen igual).
* `Descripcion` va **al final**: toma el texto de su línea y todas las líneas siguientes, sin terminador.
* Si mandás `/agregar` sin nada más, el bot responde con la plantilla para copiar. Si falta un campo obligatorio, responde con el error y la plantilla.
* Al crearse la oferta, el bot lanza Tailor en segundo plano y te llega el borrador con el aviso habitual.

### Desde la terminal: `--mode add`

Desde la raíz del repo, con el entorno virtual activo:
```bash
python -m jobnews --mode add --company "Acme" --title "Engineering Manager" \
  --url https://acme.com/jobs/1 --description-file descripcion.txt
cat descripcion.txt | python -m jobnews --mode add --company "Acme" --title "EM" --description-file -
python -m jobnews --mode add --company "Acme" --title "EM" --description "Texto" --tailor-now
```
Sin `--tailor-now` no hace falta `GEMINI_API_KEY`. Con `--dry-run` se valida y se chequea el duplicado sin escribir en la base real. Código de salida: 0 si se creó la oferta; 1 si hubo un error de validación, un duplicado o la base no está disponible.

> **Rol `worker`:** la oferta se envía a la API de sincronización y **Tailor la procesa el proceso cloud** en su próxima corrida. Con `--tailor-now` el comando solo avisa que Tailor corre en la nube y termina con código 0.

---

## Rotar (revocar y reemplazar) el token del bot de Telegram

Hacelo si el token se filtró (log, captura, historial, mensaje) o por higiene periódica.

1. **Revocá el token en `@BotFather`:** mandale `/mybots`, elegí tu bot, tocá **API Token** y luego **Revoke current token** (o usá `/revoke` y elegí el bot). BotFather te muestra un token nuevo y el anterior deja de funcionar de inmediato.
2. **Frená el daemon** que esté corriendo (`Ctrl+C` en su terminal, o cerrá el proceso `python -m jobnews --mode daemon`). Mientras use el token viejo, no puede hablar con Telegram.
3. **Actualizá `TELEGRAM_BOT_TOKEN`** en todos los lugares donde lo tengas guardado (export de la terminal, `~/.zshrc`, `~/.zprofile`, un archivo `.env`, un launch agent/plist). Para encontrar dónde está definido:
   ```bash
   grep -n TELEGRAM_BOT_TOKEN ~/.zshrc ~/.zprofile ~/.bash_profile 2>/dev/null
   ```
   Editá la línea que aparezca, con el valor nuevo (placeholder de ejemplo):
   ```bash
   export TELEGRAM_BOT_TOKEN="123456789:AAA...nuevo"
   ```
   Después abrí una terminal nueva o corré `source ~/.zshrc` (o el archivo que hayas editado). Revisá también `.env` y plists de launchd si los usás.
4. **`TELEGRAM_CHAT_ID` no cambia** al rotar el token. Solo cambialo si creás un bot nuevo o querés usar otro chat.
5. **Reiniciá y verificá** (desde la raíz del repo, con el venv activo):
   ```bash
   python -m jobnews --mode daemon
   ```
   En el log de arranque no tiene que decir que corre sin Telegram, y `/status` tiene que responder en el chat.
6. **Limpiá todo lo que haya guardado el token viejo:**
   * Archivos `daemon.log*` viejos (`daemon.log`, `daemon.log.1`, ...).
   * El historial del shell: `history | grep TELEGRAM`, y borrá las líneas de `~/.zsh_history` que lo contengan (después abrí una terminal nueva).
   * Capturas de pantalla y notas, por ejemplo *Mensajes guardados* de Telegram si ahí lo anotaste.
7. **Prevención:** la app deja los loggers `httpx`, `httpcore` y `telegram` en nivel `WARNING` para que el token (que viaja en las URLs de la API) no llegue a los logs. Igual, nunca commitees, compartas ni pegues el token.

> **Mismo procedimiento para `GEMINI_API_KEY`:** revocá/reemplazá la clave en **Google AI Studio** (`https://aistudio.google.com/apikey`), actualizá el `export` donde la tengas definida, reiniciá el daemon y limpiá historial, logs y notas.

---

## Archivos que genera el sistema

* `tracker.db`: base de seguimiento (y `tracker.db.bak-v0-<timestamp>` tras la migración).
* `token.json`: autorización de Google (creada en la primera corrida real).
* `playwright_profile/`: sesión del navegador (`--mode login`).
* `output_applications/`: CVs, cartas, dossiers y reportes de backtest.
* `daemon.log` (rotativo, hasta 3 backups): log de todos los modos, salvo con `--dry-run`. Se crea en la carpeta desde donde ejecutás el comando: por eso hay que ejecutar siempre desde la raíz del repo.

`credentials.json`, `token.json` y `playwright_profile/` dan acceso a tus cuentas: no los compartas ni los subas a ningún repositorio.
