# Guía de Configuración: cuentas, claves, tokens y archivos

Esta es la referencia única de cada cuenta, clave, token, variable de entorno y archivo de credenciales de jobnews. Las otras guías enlazan a la fila o al encabezado de cada valor en lugar de repetir el procedimiento.

> **Atención:** todos los valores de esta guía (`123456789:AAA...`, `AIza...`, `<SYNC_TOKEN>`, `100.x.y.z`) son placeholders. Los Secretos no se commitean, no se pegan en chats ni capturas y no se escriben en archivos del repo. Guardalos en un gestor de contraseñas. Evitá los *Mensajes guardados* de Telegram y las notas sin protección.

**Escenarios.** *Local*: todo corre en tu Mac (rol `standalone`). *Híbrido*: los agentes, el bot de Telegram, la API de sincronización y los backups corren en una VM (rol `cloud`), y el enriquecimiento, Apply y el login de LinkedIn corren en tu Mac (rol `worker`).

## Contenido

1. [Cuentas necesarias](#1-cuentas-necesarias)
2. [Claves, tokens y archivos](#2-claves-tokens-y-archivos)
3. [Cómo obtener cada valor](#3-cómo-obtener-cada-valor)
4. [`config.yaml`](#4-configyaml)
5. [Archivos que nunca se commitean](#5-archivos-que-nunca-se-commitean)
6. [Rotación de secretos](#6-rotación-de-secretos)

---

## 1. Cuentas necesarias

| Cuenta | Para qué sirve | Local | Híbrido | Dónde crearla |
|---|---|---|---|---|
| Cuenta de Google | Gmail (leer alertas y respuestas, dejar borradores), Calendar (huecos libres) y Google AI Studio | Sí | Sí | <https://accounts.google.com/> |
| Proyecto de Google Cloud | Habilita Gmail API y Calendar API y emite `credentials.json` (ver [Proyecto de Google Cloud](#proyecto-de-google-cloud)) | Sí | Sí | <https://console.cloud.google.com/> |
| Telegram | Bot privado que te avisa y recibe tus comandos (ver [TELEGRAM_BOT_TOKEN](#telegram_bot_token)) | Sí | Sí | App de Telegram, cuenta `@BotFather` |
| Gemini (Google AI Studio) | Clave de API del modelo que puntúa ofertas y redacta CV (ver [GEMINI_API_KEY](#gemini_api_key)) | Sí | Sí | <https://aistudio.google.com/apikey> |
| Groq (Google AI Studio) | Clave de API del modelo que puntúa ofertas y redacta CV (ver [GROQ_API_KEY](#groq_api_key)) | Sí | Sí | <https://console.groq.com/keys> |
| OpenRouter (Google AI Studio) | Clave de API del modelo que puntúa ofertas y redacta CV (ver [OPENROUTER_API_KEY](#openrouter_api_key)) | Sí | Sí | <https://openrouter.ai/keys> |

| LinkedIn | Sesión del navegador que usan el enriquecimiento y Apply (`--mode login`). Get on Board e Indeed son opcionales | Sí | Sí (solo en la Mac) | <https://www.linkedin.com/> |
| Proveedor de VM | Máquina Linux gratuita para el daemon (Oracle Cloud Always Free, o Google Cloud e2-micro como alternativa). Pide tarjeta para verificar identidad | No | Sí | <https://www.oracle.com/cloud/free/> |
| Tailscale | Red privada entre la Mac y la VM. La API de sincronización solo escucha en la IP de Tailscale | No | Sí | <https://tailscale.com/> (plan Personal) |
| Google Drive | Destino de los backups cifrados con `rclone crypt` (ver [JOBNEWS_BACKUP_REMOTE](#jobnews_backup_remote)) | No | Sí | Misma cuenta de Google |

> **Atención:** los límites gratuitos de cada proveedor cambian. Verificá la página oficial antes de crear la VM.

---

## 2. Claves, tokens y archivos

Las columnas de almacenamiento indican dónde se guarda cada valor en cada escenario. "Mac" en Híbrido es la Mac donde corre el Worker. Cada nombre enlaza a su procedimiento en la sección 3.

| Nombre | Para qué sirve | Cómo obtenerlo | Local | Híbrido en la VM | Híbrido en la Mac | Secreto |
|---|---|---|---|---|---|---|
| [`GEMINI_API_KEY`](#gemini_api_key) | Clave de API de Gemini. Obligatoria en `once`, `daemon` y `worker`, salvo con `--simulate` | AI Studio, **Create API key** | Variable de entorno (`~/.zshrc`) | `/etc/jobnews/jobnews.env` | Variable de entorno del Worker (plist del launch agent) | Sí |
| [`GROQ_API_KEY`](#groq_api_key) | Clave de API de Groq. Opcional: proveedor de respaldo cuando Gemini falla (ver `models.providers`) | <https://console.groq.com/keys> | Variable de entorno (`~/.zshrc`) | `/etc/jobnews/jobnews.env` | Variable de entorno del Worker (plist del launch agent) | Sí |
| [`OPENROUTER_API_KEY`](#openrouter_api_key) | Clave de API de OpenRouter. Opcional: proveedor de respaldo con modelos `:free` (ver `models.providers`) | <https://openrouter.ai/keys> | Variable de entorno (`~/.zshrc`) | `/etc/jobnews/jobnews.env` | Variable de entorno del Worker (plist del launch agent) | Sí |
| [`TELEGRAM_BOT_TOKEN`](#telegram_bot_token) | Token del bot de Telegram. Sin él, el daemon arranca sin Telegram | `@BotFather`, `/newbot` | Variable de entorno (`~/.zshrc`) | `/etc/jobnews/jobnews.env` | No se usa: el bot nunca corre en la Mac | Sí |
| [`TELEGRAM_CHAT_ID`](#telegram_chat_id) | Único chat que el bot atiende. Vacío: el bot rechaza todos los chats | `@userinfobot` | Variable de entorno (`~/.zshrc`) | `/etc/jobnews/jobnews.env` | No se usa | No (es privado, no lo publiques) |
| [`SYNC_TOKEN`](#sync_token) | Token bearer compartido entre la API de sincronización (VM) y el Worker (Mac). Sin él, la API queda desactivada | Lo generás vos con Python | No aplica | `/etc/jobnews/jobnews.env` | Variable de entorno del Worker (plist). Nunca en `config.yaml` | Sí |
| [`SYNC_BIND`](#sync_bind) | Dirección donde escucha la API de sincronización (`host` o `host:puerto`). Sin ella, la API queda desactivada | IP de Tailscale de la VM (`tailscale ip -4`) más `:8765` | No aplica | `/etc/jobnews/jobnews.env` | No aplica | No |
| [`sync_url`](#sync_url) | URL que usa el Worker para llegar a la API de sincronización | `http://<IP de Tailscale de la VM>:8765` | No aplica | No aplica | `config.yaml`, clave de nivel superior | No |
| [`JOBNEWS_ROLE`](#jobnews_role) | Rol: `standalone`, `cloud` o `worker`. Prioridad: `--role`, esta variable, `role` de `config.yaml`, `standalone` | Lo elegís vos | Sin definir (equivale a `standalone`) | `/etc/jobnews/jobnews.env` con `cloud` | Sin definir; el launch agent pasa `--role worker` | No |
| [`JOBNEWS_DATA_DIR`](#jobnews_data_dir) | Carpeta de `tracker.db`, `output_applications/` y `backups/` | Lo elegís vos | Sin definir (usa la raíz del repo) | `/etc/jobnews/jobnews.env` con `/var/lib/jobnews` | Sin definir | No |
| [`JOBNEWS_SECRETS_DIR`](#jobnews_secrets_dir) | Carpeta de `token.json` y `credentials.json` | Lo elegís vos | Sin definir (usa la raíz del repo) | `/etc/jobnews/jobnews.env` con `/etc/jobnews` | Sin definir (raíz del repo) | No (la carpeta contiene Secretos) |
| [`JOBNEWS_ENV_FILE`](#jobnews_env_file) | Ruta del archivo de entorno cuyos permisos se revisan al arrancar | Lo definís vos | No aplica | `/etc/jobnews/jobnews.env` | No aplica | No |
| [`JOBNEWS_BACKUP_REMOTE`](#jobnews_backup_remote) | Nombre del remoto `rclone` cifrado que recibe los backups diarios | `rclone config` (remoto `crypt`) | Opcional, solo si usás `--mode backup` | `/etc/jobnews/jobnews.env` con `gdrive-crypt` | No aplica | No (la contraseña y el salt de `rclone crypt` sí son Secretos) |
| [`credentials.json`](#credentialsjson) | Cliente OAuth de Google (Gmail y Calendar) | Consola de Google Cloud, **ID de cliente de OAuth** de tipo App de escritorio | Raíz del repo | `/etc/jobnews/credentials.json` (600, dueño `jobnews`) | Raíz del repo | Sí |
| [`token.json`](#tokenjson) | Token de acceso a tu Gmail y Calendar | Se crea solo en la primera corrida real (`--mode once`) | Raíz del repo | `/etc/jobnews/token.json` (600, dueño `jobnews`) | Raíz del repo (se usa para autorizar y migrar) | Sí |

Las variables de la VM salen de `deploy/jobnews.env.example`, que copia el instalador a `/etc/jobnews/jobnews.env` con permisos `600` y dueño `root:root`.

> **Atención:** el encabezado de `deploy/jobnews.env.example` sugiere `640` con dueño `root:jobnews`, pero `deploy/install_cloud.sh` aplica `600 root:root`, y el daemon exige `600` o más estricto. Usá `600 root:root`. Verificalo con `sudo ls -ld /etc/jobnews /etc/jobnews/jobnews.env`.

---

## 3. Cómo obtener cada valor

Cada procedimiento termina con una verificación. Los valores de ejemplo son placeholders.

### TELEGRAM_BOT_TOKEN

Cuenta necesaria: [Telegram](#1-cuentas-necesarias). Se hace desde el celular o la app de escritorio.

1. Abrí Telegram y buscá la cuenta verificada `@BotFather`.
2. Enviale `/newbot`.
3. Elegí un nombre visible (por ejemplo `Mi Job Copilot`).
4. Elegí un usuario que termine en `bot` (por ejemplo `mi_job_copilot_bot`).
5. `@BotFather` responde con un token largo con la forma `123456789:AAA...`. Ese es tu `TELEGRAM_BOT_TOKEN`. Guardalo en tu gestor de contraseñas.
6. Abrí el link de tu bot (`t.me/<tu_usuario>_bot`) y tocá **Iniciar** (`/start`). Si no le hablás primero, el bot no puede escribirte.
7. Guardalo donde corresponda según la [tabla](#2-claves-tokens-y-archivos).

Verificación: con el daemon en marcha, el log no muestra `Running daemon without Telegram` y el bot responde a `/status`.

Si el token se expone, revocalo con `/mybots`, tu bot, **API Token**, **Revoke current token**, o con `/revoke`.

### TELEGRAM_CHAT_ID

1. Abrí Telegram y buscá `@userinfobot`.
2. Tocá **Iniciar**.
3. Copiá el número que aparece como `Id: ...`. Ese es tu `TELEGRAM_CHAT_ID`.
4. Guardalo sin comillas ni espacios, solo el número (por ejemplo `123456789`).

> **Atención:** si `TELEGRAM_CHAT_ID` está vacío, el bot rechaza todos los chats y no responde a nadie. Si falta este valor o `TELEGRAM_BOT_TOKEN`, el daemon arranca sin Telegram y lo avisa en el log con `Running daemon without Telegram`. Si ves `Telegram bot failed to start (BadRequest)`, revisá que el valor sea numérico y que hayas enviado `/start` a tu bot.

Verificación: el bot contesta `/status` en tu chat y no contesta en otros.

### GEMINI_API_KEY

Cuenta necesaria: [Gemini (Google AI Studio)](#1-cuentas-necesarias).

1. Entrá a <https://aistudio.google.com/apikey> con tu cuenta de Google.
2. Tocá **Create API key**, en un proyecto nuevo o existente.
3. Copiá la clave. Empieza con `AIza...`. Esa es tu `GEMINI_API_KEY`.
4. Guardala en tu gestor de contraseñas y después donde indica la [tabla](#2-claves-tokens-y-archivos).

El nivel gratuito de AI Studio alcanza para las corridas diarias de Scout, Tailor, Inbox y Prep. Si usás créditos prepagos, verificá que tengan saldo: con créditos agotados la API devuelve HTTP 402 (`prepayment credits are depleted`) y no se procesa nada. Se recargan en <https://aistudio.google.com/projects>. El daemon omite la tarea y reintenta en la próxima corrida, sin perder datos.

Verificación: `python -m jobnews --mode demo` termina sin errores de autenticación (con `GEMINI_API_KEY` exportada en esa terminal).

### GROQ_API_KEY
Opcional. Si Gemini falla por créditos agotados (402), cuota (429) o indisponibilidad (503/404), el cliente prueba los proveedores de `models.providers` en orden. Sin la clave, Groq se desactiva y el log lo avisa.
1. Entrá a <https://console.groq.com/keys> y creá una clave.
2. Guardala donde indica la [tabla](#2-claves-tokens-y-archivos).
Verificación: al arrancar, el log muestra `Proveedores de respaldo: groq`.
### OPENROUTER_API_KEY
Opcional. Igual que [GROQ_API_KEY](#groq_api_key), con modelos gratuitos (`:free`) de OpenRouter.
1. Entrá a <https://openrouter.ai/keys> y creá una clave.
2. Guardala donde indica la [tabla](#2-claves-tokens-y-archivos).
Verificación: al arrancar, el log muestra `openrouter` en `Proveedores de respaldo`.

### SYNC_TOKEN
Solo Híbrido. Es un valor que generás vos, no un proveedor.

1. [Mac] Desde cualquier terminal con Python 3, corré:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
2. Copiá la salida (por ejemplo `<SYNC_TOKEN>`) y guardala en tu gestor de contraseñas.
3. [VM] Escribila como `SYNC_TOKEN=<SYNC_TOKEN>` en `/etc/jobnews/jobnews.env`.
4. [Mac] Definila como variable de entorno `SYNC_TOKEN` del Worker (plist del launch agent). El valor debe ser el mismo en la VM y en la Mac.

> **Atención:** sin `SYNC_TOKEN` o sin `SYNC_BIND` la API de sincronización queda desactivada y el Worker no puede conectarse. El Worker falla con `worker mode requires the SYNC_TOKEN environment variable`.

Verificación: desde la Mac, `curl -H "Authorization: Bearer <SYNC_TOKEN>" "http://100.x.y.z:8765/applications?status=approved"` devuelve una lista JSON. Sin el encabezado devuelve 401.

### SYNC_BIND

Solo Híbrido, en la VM.

1. [VM] Activá Tailscale con `sudo tailscale up`, abrí el link que imprime e iniciá sesión con la misma cuenta que en la Mac.
2. [VM] Obtené la IP de Tailscale de la VM:
   ```bash
   tailscale ip -4
   ```
3. Anotá la IP (empieza con `100.`). En esta guía es `100.x.y.z`.
4. [VM] Escribí `SYNC_BIND=100.x.y.z:8765` en `/etc/jobnews/jobnews.env`. Admite `host` o `host:puerto`.

No uses la IP pública: la API solo debe escuchar en Tailscale y el puerto 8765 no se abre en el firewall del proveedor.

### sync_url

Solo Híbrido, en la Mac. Es una clave de `config.yaml`, no una variable de entorno.

1. [Mac] Abrí `config.yaml` en la raíz del repo.
2. Agregá a nivel superior (no dentro de `agents`):
   ```yaml
   sync_url: "http://100.x.y.z:8765"
   ```
3. Reemplazá `100.x.y.z` por la IP de Tailscale de la VM (ver [SYNC_BIND](#sync_bind)).

> **Atención:** no pongas `SYNC_TOKEN` en `config.yaml`. Sin `sync_url`, el Worker falla con `worker mode requires sync_url in config.yaml`. En Local déjala sin definir.

### JOBNEWS_ROLE

1. Local: no la definas. Sin rol, el sistema usa `standalone`.
2. [VM] Escribí `JOBNEWS_ROLE=cloud` en `/etc/jobnews/jobnews.env`.
3. [Mac] No la definas. El launch agent del Worker pasa `--role worker`.

El orden de prioridad es `--role`, luego `JOBNEWS_ROLE`, luego la clave `role` de `config.yaml` y por último `standalone`.

### JOBNEWS_DATA_DIR

1. Local: no la definas. La base y las salidas quedan en la raíz del repo.
2. [VM] Escribí `JOBNEWS_DATA_DIR=/var/lib/jobnews` en `/etc/jobnews/jobnews.env`. Ahí viven `tracker.db`, `output_applications/` y `backups/`.
3. Para desarrollo, apuntala a una carpeta de prueba para no tocar tus datos reales (ver [GUIA_DESARROLLADOR.md](GUIA_DESARROLLADOR.md)).

`config.yaml`, `cv_master.json`, `fonts/` y `playwright_profile/` se resuelven siempre desde la raíz del repo (en la VM, `/opt/jobnews`), no desde esta carpeta.

### JOBNEWS_SECRETS_DIR

1. Local: no la definas. `token.json` y `credentials.json` quedan en la raíz del repo.
2. [VM] Escribí `JOBNEWS_SECRETS_DIR=/etc/jobnews` en `/etc/jobnews/jobnews.env`.
3. [VM] Verificá los permisos: `/etc/jobnews` es `drwx------ jobnews jobnews` y los archivos de credenciales son `600`.

### JOBNEWS_ENV_FILE

1. [VM] Escribí `JOBNEWS_ENV_FILE=/etc/jobnews/jobnews.env` en ese mismo archivo.
2. Al arrancar, el daemon revisa los permisos de ese archivo, de `token.json` y de `credentials.json`. Deben ser `600` o más estrictos. Si no se define, usa `/etc/jobnews/jobnews.env`.

Local y Mac: no aplica.

### JOBNEWS_BACKUP_REMOTE

Solo Híbrido, en la VM. Cuenta necesaria: Google Drive.

1. [VM] Corré `sudo -u jobnews -H rclone config`.
2. Creá el remoto `gdrive`: tipo `drive`, `client_id` y `client_secret` vacíos, scope `drive.file`. Para la autorización respondé `n` a la configuración automática y corré `rclone authorize "drive"` en tu Mac. Pegá el resultado en la VM.
3. Creá el remoto `gdrive-crypt`: tipo `crypt`, `remote` igual a `gdrive:jobnews-crypt`, cifrado de nombres `standard`, y contraseña y salt generados.
4. Guardá la contraseña y el salt (`password` y `password2`) en tu gestor de contraseñas. Sin ellos no se pueden restaurar los backups.
5. [VM] Escribí `JOBNEWS_BACKUP_REMOTE=gdrive-crypt` en `/etc/jobnews/jobnews.env`.
6. [VM] Verificá: `sudo -u jobnews -H rclone lsd gdrive-crypt:` termina sin error.

> **Atención:** la salida de `rclone config show gdrive-crypt` contiene Secretos. No la pegues en chats ni capturas. Mientras el remoto no exista, el backup diario falla y avisa por Telegram con `BACKUP FALLIDO`.

### Proyecto de Google Cloud

Cuenta necesaria: [Cuenta de Google](#1-cuentas-necesarias). Este procedimiento prepara el proyecto que emite `credentials.json`.

1. Entrá a <https://console.cloud.google.com/>.
2. Arriba a la izquierda abrí el selector de proyectos y creá uno nuevo (por ejemplo `job-agent-local`).
3. Menú lateral, **APIs y servicios**, **Biblioteca**. Habilitá **Gmail API**.
4. En la misma **Biblioteca**, habilitá **Google Calendar API**.
5. Volvé a **APIs y servicios**, **Pantalla de consentimiento de OAuth**.
6. Elegí el tipo **Externo** y tocá **Crear**.
7. Completá el nombre de la app (por ejemplo `Job Agent`), tu correo de soporte y el de desarrollador.
8. En la pestaña **Público** (*Audience* o *Test users*), agregá tu propio email como **usuario de prueba**. Así no hace falta verificar la app públicamente.
9. Seguí con [credentials.json](#credentialsjson).

Con esos permisos, Inbox lee respuestas de recruiters, ve tus huecos libres en Calendar y deja borradores en Gmail. El sistema no tiene permiso de envío.

### credentials.json

Requiere el [Proyecto de Google Cloud](#proyecto-de-google-cloud) del paso anterior.

1. En la consola de Google Cloud, **APIs y servicios**, **Credenciales**.
2. Tocá **+ Crear credenciales**, **ID de cliente de OAuth**.
3. En **Tipo de aplicación** elegí **App de escritorio** (*Desktop app*).
4. Tocá **Crear** y descargá el JSON.
5. Guardalo con el nombre exacto `credentials.json`:
   * Local y Mac: en la raíz del repo.
   * VM: lo copia `deploy/migrate_to_cloud.sh` a `/etc/jobnews/credentials.json` con permisos `600` y dueño `jobnews`.
6. Hacé una copia en tu gestor de contraseñas.

Verificación: `ls credentials.json` desde la raíz del repo lista el archivo. La primera corrida real (`python -m jobnews --mode once`) abre el navegador para autorizar y crea [token.json](#tokenjson).

> **Atención:** `credentials.json` está en `.gitignore`. Nunca lo commitees ni lo subas a un chat.

### token.json

1. Verificá que tenés [credentials.json](#credentialsjson) en la raíz del repo y la variable `GEMINI_API_KEY` exportada.
2. [Mac] Desde la raíz del repo, con el venv activo, corré:
   ```bash
   python -m jobnews --mode once
   ```
3. Se abre el navegador. Iniciá sesión con tu cuenta de Google y aceptá los permisos de Gmail y Calendar.
4. Al terminar, se crea `token.json` en la raíz del repo.

En Híbrido, autorizá siempre en la Mac (la VM no tiene navegador) y copiá el archivo con `deploy/migrate_to_cloud.sh`. Si el daemon avisa por Telegram que Google revocó el acceso, borrá el `token.json` viejo, repetí los pasos 2 a 4 y copialo a la VM. Mientras el token es válido, el daemon lo renueva solo.

> **Atención:** `token.json` está en `.gitignore`. Da acceso a tu Gmail y Calendar. Nunca lo compartas.

---

## 4. `config.yaml`

`config.yaml` está en la raíz del repo y no guarda Secretos (nunca pongas ahí `SYNC_TOKEN`, `GEMINI_API_KEY` ni `TELEGRAM_BOT_TOKEN`). `deploy/update_cloud.sh` no lo modifica. Si falta, `python -m jobnews` crea uno por defecto (`timezone: UTC`). Si lo cambiás en la Mac y corrés el daemon en la VM, copialo a `/opt/jobnews/` (a mano o con `deploy/migrate_to_cloud.sh`) y reiniciá el servicio.

Los valores por defecto salen de `src/jobnews/config.py` y de los agentes. "Obligatoria" significa que no hay valor por defecto y el sistema falla al cargar sin ella.

### Claves de nivel superior

| Clave | Para qué sirve | Por defecto |
|---|---|---|
| `timezone` | Zona horaria IANA (por ejemplo `America/Argentina/Buenos_Aires`). Todos los horarios de los agentes la usan, no la zona de la VM | Obligatoria |
| `models.fast` | Modelo Gemini rápido. No puede estar vacío | Obligatoria |
| `models.reasoning` | Modelo Gemini de razonamiento. No puede estar vacío | Obligatoria |
| `models.fallback` | Modelo de respaldo. Se agrega al final de la cascada si no está en ella (ver [Cascada de modelos](#cascada-de-modelos)) | `gemini-3.8-flash` |
| `models.cascade` | Lista ordenada de modelos del Free Tier. Si un modelo agota su cuota (429), el cliente pasa al siguiente (ver [Cascada de modelos](#cascada-de-modelos)) | Los 8 modelos de la tabla de abajo, en ese orden |
| `models.providers` | Proveedores de respaldo compatibles con OpenAI (`name`, `base_url`, `api_key_env`, `models`), probados en orden cuando falla toda la cascada de Gemini. Se omiten si falta su clave | Sin definir (sin respaldo) |
| `models.min_seconds_between_calls` | Segundos mínimos entre llamadas al modelo (limita la tasa) | `4.5` |
| `min_score` | Puntaje mínimo (0 a 100) global para aceptar una oferta. `agents.scout.min_score` lo reemplaza | `70` |
| `agent_timeout_seconds` | Tiempo máximo por agente, en segundos | `120` |
| `sync_url` | Solo Híbrido, en la Mac: URL de la API de sincronización (ver [sync_url](#sync_url)) | Sin definir |
| `role` | Rol (`standalone`, `cloud`, `worker`). Se usa si no hay `--role` ni `JOBNEWS_ROLE` (ver [JOBNEWS_ROLE](#jobnews_role)) | Sin definir (equivale a `standalone`) |
| `backup_keep` | Cantidad de backups diarios que se conservan (entero, 1 o más) | `14` |
| `enrichment_interval_minutes` | Cada cuántos minutos el Worker busca ofertas `pending` para enriquecer (entero, 1 o más) | `15` |
| `enrichment_timeout_hours` | Horas que una oferta `pending` espera al Worker antes de que Tailor la procese igual (0 o más) | `24` |
| `enrichment_max_per_run` | Máximo de ofertas que se enriquecen por pasada (entero, 1 o más) | `10` |
| `apply_interval_minutes` | Cada cuántos minutos corre Apply en el daemon (entero, 1 o más). `agents.apply.apply_interval_minutes` tiene prioridad | Sin definir (se usan 15 minutos) |
| `cost_ceiling_usd` | Tope de gasto en USD (0 o más). El código solo valida el valor; no lo usa para cortar nada | `0` |
| `generation_cooldown_seconds` | Segundos que el bot de Telegram espera, después de una generación fallida de CV y carta a pedido, antes de aceptar otro pedido para la misma postulación (entero, 0 o más; con `0` no hay espera). Una generación exitosa no activa la espera. Se lee al iniciar el daemon: reinicialo para aplicar un cambio ([5.4.1 de la guía del usuario](GUIA_USUARIO.md#541-generar-el-cv-y-la-carta-a-pedido)) | `600` (10 minutos) |

### Cascada de modelos

Cada modelo del Free Tier tiene su propia cuota. Cuando uno la agota (error 429), el cliente Gemini prueba el siguiente de la cascada sin esperar. Si `models.cascade` no está en `config.yaml`, se usa esta lista por defecto:

| Orden | Modelo | Nota |
|---|---|---|
| 1 | `gemini-4-hydrogen` | Mejor inteligencia y capacidad de agente |
| 2 | `gemini-3.8-flash` | Admite context caching gratis |
| 3 | `gemini-3.6-flash` | Cuota separada |
| 4 | `gemini-3-flash-preview` | RPM más estricto (preview) |
| 5 | `gemma-4-31b-it` | Alto límite diario (RPD) |
| 6 | `gemma-4-26b-a4b-it` | Inferencia MoE rápida |
| 7 | `gemini-3.5-flash-lite` | Latencia más baja |
| 8 | `gemini-3.1-flash-lite` | Cuota Flash-Lite separada |

Para cada llamada, la cadena de modelos se arma así:

1. Primero va el modelo pedido (`models.fast` o `models.reasoning`).
2. Después, las entradas de `models.cascade` en su orden, sin repetir el modelo pedido.
3. Al final, `models.fallback`, solo si todavía no está en la cadena.
4. Ningún modelo aparece dos veces ni se prueba más de una vez por pasada de errores 429.

Cómo reacciona el cliente según el error:

| Error | Qué hace |
|---|---|
| 429 (cuota agotada) | Pasa al siguiente modelo sin esperar. Si fallan todos, cuenta un error de cuota y devuelve el último error |
| 404 (modelo inexistente) | Avisa en el log qué modelo falta y pasa al siguiente |
| 503 (no disponible) | Reintenta el mismo modelo una vez, esperando 8 segundos, y luego pasa al siguiente. Si fallan todos, devuelve el error sin contarlo como error de cuota |
| 402 (facturación) u otro error | Corta de inmediato, sin probar otro modelo |

`models.min_seconds_between_calls` se respeta también al cambiar de modelo.

#### Modelos excluidos

Estos modelos no tienen cuota en el Free Tier de la API de Gemini (límite 0) o no están en la lista gratuita de AI Studio:

| Modelo | Motivo |
|---|---|
| `gemini-4-carbon` | Solo de pago |
| `gemini-4-neon` | Solo de pago |
| `gemini-3.1-pro-preview` | Solo de pago |
| `gemini-3.7-flash` | Es de Vertex/Cloud, no está en la lista gratuita de AI Studio |

- Si `models.cascade` incluye alguno, se quita al cargar la configuración y el log avisa con una advertencia que nombra el modelo.
- Si `models.fallback` es uno de ellos, no entra en la cadena.
- Si `models.fast` o `models.reasoning` es uno de ellos, el log avisa y la cadena empieza en la primera entrada válida de la cascada.
- Una entrada vacía o solo con espacios en `models.cascade` es un error de configuración: el sistema falla al cargar.

#### Interacción con `models.fallback`

`models.fallback` se mantiene por compatibilidad. Ya no es el único respaldo: funciona como último recurso al final de la cadena. Como el valor por defecto (`gemini-3.8-flash`) ya está en la cascada por defecto, normalmente no agrega nada. Solo suma un modelo si elegiste uno que tu `models.cascade` no incluye.

Ejemplo de `config.yaml`:

```yaml
models:
  fast: "gemini-4-hydrogen"
  reasoning: "gemini-4-hydrogen"
  fallback: "gemini-3.8-flash"
  cascade:
    - gemini-4-hydrogen
    - gemini-3.8-flash
    - gemma-4-31b-it
```

> **Atención:** `fast` y `reasoning` siguen siendo el primer modelo de cada llamada, aunque no sean el primero de `models.cascade`. El valor por defecto de `fast` en este repo puede ser `gemini-3.5-flash-lite` (orden 7); si querés empezar por el mejor modelo, cambiá `fast` a `gemini-4-hydrogen`.

### Claves de cada agente

Cada entrada de `agents` (`scout`, `tailor`, `inbox`, `status`, `apply`, `prep`) acepta estas claves:

| Clave | Para qué sirve | Por defecto |
|---|---|---|
| `agents.<agente>.enabled` | `false` quita al agente del calendario | `true` |
| `agents.<agente>.days` | Días de ejecución: `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun` | Obligatoria |
| `agents.<agente>.times` | Lista de horas `HH:MM` (dos dígitos) | Obligatoria |

> **Atención:** Tailor corre justo después de Scout, y Prep justo después de Inbox. Los `times` que pongas en `tailor` o `prep` se ignoran (el log lo advierte). Desactivar `tailor` o `prep` corta esa cadena.

### Claves propias de cada agente

Pydantic no las valida: un error de tipo aparece al correr el agente.

| Clave | Para qué sirve | Por defecto |
|---|---|---|
| `agents.scout.min_score` | Puntaje mínimo de Scout. Tiene prioridad sobre `min_score` de nivel superior | El `min_score` de nivel superior (`70`). El `config.yaml` del repo usa `75` |
| `agents.scout.gmail_alerts_query` | Búsqueda de Gmail que encuentra tus alertas de empleo (LinkedIn, Get on Board, Indeed) | Vacía: Scout no lee alertas de Gmail |
| `agents.scout.backtest_gmail_query` | Búsqueda de Gmail para `--mode backtest` | Vacía: el backtest falla |
| `agents.scout.rss_feeds` | Lista de URL de feeds RSS que Scout consulta | Lista vacía |
| `agents.tailor.max_daily_drafts` | Máximo de borradores de CV por corrida de Tailor. Las ofertas cargadas con `add` no cuentan | `5` |
| `agents.tailor.max_pages` | Máximo de páginas del CV | `2` |
| `agents.inbox.work_hours_start` | Hora de inicio (0 a 23) de la ventana laboral para buscar huecos libres en Calendar | `9` |
| `agents.inbox.work_hours_end` | Hora de fin de esa ventana | `18` |
| `agents.status.stale_days` | Días sin respuesta tras postular (`applied`) para avisar en el reporte de estado | `14` |
| `agents.apply.max_per_run` | Máximo de ofertas que Apply procesa por corrida | `5` |
| `agents.prep.max_per_run` | Máximo de dossiers que Prep prepara por corrida | `10` |

Ejemplo mínimo:

```yaml
timezone: "America/Argentina/Buenos_Aires"
agents:
  scout:
    enabled: true
    days: ["mon", "tue", "wed", "thu", "fri"]
    times: ["08:00"]
    min_score: 75
    gmail_alerts_query: 'from:jobalerts-noreply@linkedin.com newer_than:2d'
    rss_feeds: []
  tailor:
    enabled: true
    days: ["mon", "tue", "wed", "thu", "fri"]
    times: ["08:30"]
    max_daily_drafts: 5
models:
  fast: "<modelo-rapido>"
  reasoning: "<modelo-de-razonamiento>"
```

Para probar un cambio sin escribir datos, corré `python -m jobnews --mode once --dry-run` desde la raíz del repo. Si una clave tiene un valor inválido (por ejemplo `min_score: 150` o una hora `8:00`), el arranque falla con un mensaje que nombra la clave.

---

## 5. Archivos que nunca se commitean

`.gitignore` excluye estos archivos y carpetas. Contienen Secretos o datos personales. Confirmá con `git status` que ninguno aparece como pendiente antes de cada commit.

| Archivo o carpeta | Qué contiene |
|---|---|
| `credentials.json` | Cliente OAuth de Google (Secreto) |
| `token.json` | Acceso a tu Gmail y Calendar (Secreto) |
| `cv_master.json` | Tu CV maestro (dato personal) |
| `tracker.db`, `tracker.db.*`, `tracker.db-*` | Base de datos de ofertas y sus copias (`.bak-v0-*`, `-wal`, `-shm`) |
| `output_applications/` | CV, cartas y capturas generados |
| `playwright_profile/` | Sesión del navegador (LinkedIn y otros) |
| `daemon.log*` y `*.log` | Registros del daemon |
| `backups/` | Backups locales de la base |
| `deploy/*.env` y `deploy/*.env.*` | Archivos de entorno con Secretos. Se versiona solo `deploy/*.env.example` |
| `deploy/secrets/` | Secretos de despliegue |
| `*.pem`, `*.key` | Claves privadas (por ejemplo la clave SSH de la VM) |
| `.env`, `.envrc` | Variables de entorno locales |
| `job_agents_phase2.py.bak` | Copia del script original |
| `.venv`, `venv/`, `env/`, `ENV/` | Entornos virtuales |

Dos archivos que no están en `.gitignore` y tampoco deben subirse:

* El plist del Worker con `SYNC_TOKEN` y `GEMINI_API_KEY` rellenados. Vive en `~/Library/LaunchAgents/`, fuera del repo; no copies la versión rellenada a `deploy/`.
* La configuración de `rclone` (`rclone config show` imprime la contraseña y el salt de `rclone crypt`).

`config.yaml` sí se versiona: por eso no debe contener Secretos.

---

## 6. Rotación de secretos

Rotar es reemplazar un Secreto por uno nuevo y dejar inservible el anterior. Esta sección cubre [`TELEGRAM_BOT_TOKEN`](#telegram_bot_token), [`GEMINI_API_KEY`](#gemini_api_key) y [`SYNC_TOKEN`](#sync_token). Cada uno tiene una variante Local y una Híbrida. Los valores son placeholders.

### Cuándo rotar

* El valor apareció en un chat, una captura, un log o un commit.
* Perdiste un dispositivo o el acceso a la VM.
* El proveedor invalidó el valor.
* Vas a cerrar la nube (ver [GUIA_USUARIO.md](GUIA_USUARIO.md)).

`deploy/update_cloud.sh` nunca rota Secretos ni toca `/etc/jobnews/jobnews.env`.

> **Atención:** primero generá el valor nuevo y actualizá todos los lugares donde se usa. Revocá el anterior al final, salvo que esté expuesto: en ese caso revocalo primero y aceptá que el sistema quede sin ese servicio unos minutos.

### Rotar `TELEGRAM_BOT_TOKEN`

`TELEGRAM_CHAT_ID` no cambia. El bot nunca corre en la Mac, por eso el Worker no usa este valor.

**Variante Local**

1. Revocá el token en Telegram: abrí `@BotFather`, enviá `/mybots`, elegí tu bot, **API Token**, **Revoke current token**. Con `/revoke` hacés lo mismo. `@BotFather` muestra el token nuevo.
2. Copiá el token nuevo (`123456789:AAA...`) a tu gestor de contraseñas.
3. Detené el daemon (`Ctrl+C` en su terminal).
4. Buscá todos los lugares donde está el valor viejo:
   ```bash
   grep -n TELEGRAM_BOT_TOKEN ~/.zshrc ~/.zprofile ~/.bash_profile .env 2>/dev/null
   ```
5. Reemplazá el valor en cada línea que aparezca (por ejemplo `export TELEGRAM_BOT_TOKEN="123456789:AAA..."`).
6. Abrí una terminal nueva, o corré `source ~/.zshrc`, para que tome el valor.
7. Iniciá el daemon de nuevo.

Verificación: el log no muestra `Running daemon without Telegram` ni `Telegram bot failed to start`, y el bot responde a `/status`.

**Variante Híbrida**

1. Revocá el token en `@BotFather` como en el paso 1 de Local y guardá el nuevo.
2. [VM] Editá el archivo de entorno:
   ```bash
   sudo nano /etc/jobnews/jobnews.env
   ```
3. [VM] Reemplazá la línea `TELEGRAM_BOT_TOKEN=...` por el valor nuevo. Guardá y salí.
4. [VM] Verificá que los permisos siguen en `600`: `sudo ls -ld /etc/jobnews/jobnews.env`.
5. [VM] Reiniciá el servicio:
   ```bash
   sudo systemctl restart jobnews-daemon
   ```
6. [Mac] No hay nada que cambiar: el Worker no usa este valor.

Verificación: [VM] `sudo systemctl status jobnews-daemon` muestra `active (running)` y el bot responde a `/status`.

### Rotar `GEMINI_API_KEY`

**Variante Local**

1. Entrá a <https://aistudio.google.com/apikey> y creá una clave nueva con **Create API key**.
2. Copiala (`AIza...`) a tu gestor de contraseñas.
3. Detené el daemon.
4. Buscá los lugares donde está la clave vieja:
   ```bash
   grep -n GEMINI_API_KEY ~/.zshrc ~/.zprofile ~/.bash_profile .env 2>/dev/null
   ```
5. Reemplazá el valor en cada línea y abrí una terminal nueva (o `source ~/.zshrc`).
6. Iniciá el daemon de nuevo.
7. En AI Studio, borrá la clave vieja.

Verificación: `python -m jobnews --mode demo` termina sin errores de autenticación.

**Variante Híbrida**

La clave está en dos lugares: la VM y el plist del Worker en la Mac.

1. Creá la clave nueva en AI Studio y guardala como en Local.
2. [VM] `sudo nano /etc/jobnews/jobnews.env` y reemplazá la línea `GEMINI_API_KEY=...`.
3. [VM] Reiniciá: `sudo systemctl restart jobnews-daemon`.
4. [Mac] Editá `~/Library/LaunchAgents/com.jobnews.worker.plist` y reemplazá el valor de `GEMINI_API_KEY` dentro de `EnvironmentVariables`.
5. [Mac] Recargá el launch agent:
   ```bash
   launchctl unload ~/Library/LaunchAgents/com.jobnews.worker.plist
   launchctl load ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
6. En AI Studio, borrá la clave vieja.

Verificación: [VM] `sudo systemctl status jobnews-daemon` muestra `active (running)`. [Mac] `/tmp/jobnews-worker.log` no muestra errores de autenticación.

### Rotar `SYNC_TOKEN`

**Variante Local**

No aplica. En Local no hay API de sincronización ni Worker, así que `SYNC_TOKEN` no existe. Si lo tenés definido por error, quitalo de `~/.zshrc` y de `.env`.

**Variante Híbrida**

El valor debe ser idéntico en la VM y en el plist de la Mac. Mientras difieran, el Worker recibe 401 de la API.

1. [Mac] Generá un valor nuevo y guardalo en tu gestor de contraseñas:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
2. [VM] `sudo nano /etc/jobnews/jobnews.env` y reemplazá la línea `SYNC_TOKEN=...` por `SYNC_TOKEN=<SYNC_TOKEN>` con el valor nuevo.
3. [VM] Reiniciá el servicio para que la API use el valor nuevo:
   ```bash
   sudo systemctl restart jobnews-daemon
   ```
4. [Mac] Editá `~/Library/LaunchAgents/com.jobnews.worker.plist` y reemplazá el valor de `SYNC_TOKEN` en `EnvironmentVariables`.
5. [Mac] Recargá el launch agent:
   ```bash
   launchctl unload ~/Library/LaunchAgents/com.jobnews.worker.plist
   launchctl load ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
6. Si hacés pruebas con `SYNC_TOKEN` exportado en una terminal de la Mac, actualizalo también ahí.

Verificación: [Mac] `curl -H "Authorization: Bearer <SYNC_TOKEN>" "http://100.x.y.z:8765/applications?status=approved"` con el valor nuevo devuelve una lista JSON. Con el valor viejo devuelve 401.

> **Atención:** no pongas `SYNC_TOKEN` en `config.yaml`.

### Limpieza después de rotar

El valor viejo puede quedar en lugares que la rotación no toca. Revisalos aunque ya esté revocado:

* `daemon.log*` en la carpeta donde corriste el daemon: `grep -l "<valor viejo>" daemon.log*`.
* El historial del shell: `history | grep TELEGRAM` y el archivo `~/.zsh_history`.
* Capturas de pantalla y los *Mensajes guardados* de Telegram.
* Notas sin protección y chats donde lo pegaste.

Para que el token no llegue a los logs, los loggers `httpx`, `httpcore` y `telegram` deben estar en nivel `WARNING`.
