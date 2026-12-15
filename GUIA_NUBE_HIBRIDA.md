# Guía de Nube Híbrida — Agentes en una VM gratuita + Worker en tu Mac

Esta guía mueve las partes que corren todo el día (Scout, Tailor, Inbox, Prep, Status y el bot de Telegram) a una VM gratuita, y deja en tu Mac lo que necesita tu sesión de LinkedIn (login, Apply y enriquecimiento con navegador). Asume que ya hiciste la **`GUIA_PUESTA_EN_MARCHA.md`** (credenciales, `credentials.json`, primera corrida real y `token.json`).

| Rol | Dónde | Qué hace |
|---|---|---|
| `standalone` (por defecto) | Mac | Todo, como hasta ahora |
| `cloud` | VM | Scout sin enriquecimiento, Tailor, Inbox, Prep, Status, bot de Telegram, API de sincronización y backups |
| `worker` | Mac | Enriquecimiento, Apply y login de LinkedIn |

> **Seguridad:** todos los valores de esta guía (`100.x.y.z`, `change-me-long-random-string`, `AIza...`, etc.) son placeholders. `SYNC_TOKEN`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `token.json`, `credentials.json` y las contraseñas de `rclone crypt` son secretos: no los commitees, no los pegues en chats ni capturas. Guardalos en un gestor de contraseñas.

> **Los límites gratuitos cambian.** Los números de la Parte 8 son una referencia. Antes de crear la VM, **volvé a verificar los límites vigentes** en la página oficial del proveedor.

---

## Cómo se conectan las piezas

* La base `tracker.db` vive **solo en la VM**. Tu Mac nunca abre el archivo: habla con una API de sincronización que escucha **únicamente en la IP de Tailscale** de la VM (no hay puerto público) y exige un token (`SYNC_TOKEN`).
* El flujo: Scout (nube) guarda ofertas con enriquecimiento `pending` → tu Mac las enriquece cuando está prendida → Tailor (nube) arma el borrador → vos aprobás en Telegram → tu Mac descarga el CV, completa el formulario, sube la captura y deja la postulación en `ready_to_submit`.
* Si tu Mac está apagada o dormida, la nube sigue trabajando. Una oferta que quede `pending` más de 24 h (`enrichment_timeout_hours`) la procesa Tailor igual, con los datos disponibles.

---

## Parte 1: Preparar la Mac (~15 minutos)

Todo esto se hace en tu Mac, antes de tocar la VM.

1. **Autorizá Google** (abre un navegador, por eso no se puede hacer en la VM). Desde la raíz del repo, con el venv activo:
   ```bash
   python -m jobnews --mode once
   ```
   Se crea `token.json` en la raíz del repo (ver Paso 3.2 de `GUIA_PUESTA_EN_MARCHA.md`).
   * **Error de WeasyPrint** (`cannot load library 'libgobject-2.0-0'`): las librerías están en Homebrew pero Python no las encuentra. Solucionalo una vez y abrí una terminal nueva:
     ```bash
     brew install pango
     echo 'export DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:$DYLD_FALLBACK_LIBRARY_PATH"' >> ~/.zshrc
     ```
2. **Instalá Tailscale** en la Mac (`https://tailscale.com/`, plan Personal gratuito) e iniciá sesión. Es la red privada entre tu Mac y la VM.
3. **Generá el token de sincronización** y guardalo en tu gestor de contraseñas. Lo vas a usar en la VM y en la Mac:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
4. **Tené a mano** tu `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`. Si usás Gemini con créditos prepagos, verificá que tengan saldo: con créditos agotados el daemon recibe un error 402 y no procesa nada.

---

## Parte 2: Crear la VM (~20 minutos)

Proveedor principal: **Oracle Cloud Always Free**. Alternativa: **Google Cloud e2-micro**. Sirve cualquier VM Linux con systemd: Ubuntu 22.04/24.04 o Debian 12/13 (el instalador detecta la versión de Python disponible).

1. Creá la cuenta del proveedor (pide una tarjeta para verificar identidad; no debería cobrar si te quedás dentro de lo gratuito).
2. **Configurá la alerta de facturación antes de crear nada.** Es la red de seguridad si algo se sale del plan gratuito. Ponela en tu tope de gasto (o en 1 USD si tu tope es 0; si algún día aceptás pagar, por ejemplo `cost_ceiling_usd: 5` en `config.yaml`, ponela en ese valor).
   * **Oracle:** **Billing & Cost Management → Budgets → Create budget**. Alcance: tu compartimento. Reglas de alerta al **50 % y 100 %**, con tu email.
   * **Google Cloud:** **Billing → Budgets & alerts → Create budget**. Umbrales de 50 %, 90 % y 100 %, con email.

   Las alertas **avisan, no frenan** el gasto. Si recibís una, borrá el recurso que no corresponde.
3. **Creá la instancia.**
   * **Oracle:** **Compute → Instances → Create instance**. Imagen Ubuntu 22.04 o 24.04. Forma marcada como **Always Free eligible**: la Arm (`VM.Standard.A1.Flex`, 1–2 OCPU y 6–12 GB) si hay stock, o la `VM.Standard.E2.1.Micro` (1 GB de RAM; el instalador crea 1 GB de swap). Subí tu clave SSH pública. Disco por defecto.
   * **Google Cloud:** tipo `e2-micro`, región elegible para el nivel gratuito, disco **estándar** (no SSD) de hasta 30 GB, Ubuntu 22.04/24.04 o Debian.
4. **Red:** dejá abierto solo el puerto 22 (SSH). **No abras ningún otro puerto**: la API de sincronización viaja por Tailscale.
5. **Entrá por SSH.** En Oracle: `ssh ubuntu@IP_PUBLICA_DE_LA_VM`. En Google Cloud podés usar el botón **SSH** de la consola (ventana del navegador).
6. **Anotá tu usuario en la VM:** corré `whoami`. En Ubuntu de Oracle es `ubuntu`; en Google Cloud suele ser el nombre de tu cuenta de Google (por ejemplo `bazanfedericoa`). Lo llamamos `USUARIO_VM` en el resto de la guía.
7. **Permitir el acceso desde tu Mac** (necesario para el script de migración). En la Mac, imprimí tu clave pública:
   ```bash
   cat ~/.ssh/id_ed25519.pub
   ```
   Y **en la VM, en la sesión de `USUARIO_VM`** (la clave solo sirve para el usuario en cuyo `~/.ssh` la guardes), agregala **al final** del archivo:
   ```bash
   mkdir -p ~/.ssh && chmod 700 ~/.ssh
   echo 'PEGÁ_ACÁ_LA_LÍNEA_ssh-ed25519_...' >> ~/.ssh/authorized_keys
   chmod 600 ~/.ssh/authorized_keys
   ```
8. **Sudo sin contraseña** para `USUARIO_VM`, también necesario para el script (si `sudo` te pide contraseña, el script se queda esperando). Probalo con `sudo -n true`; si falla, corré en la VM:
   ```bash
   echo "$USER ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/$USER
   sudo chmod 440 /etc/sudoers.d/$USER
   ```
   Si ningún usuario tiene `sudo` (por ejemplo, Google Cloud con OS Login), dale a tu cuenta el rol **Compute OS Admin Login** en IAM.

---

## Parte 3: Instalar el daemon en la VM (~15 minutos)

Todo en la VM.

1. **Traé el código** (usá la URL de tu repo):
   ```bash
   sudo apt-get update && sudo apt-get install -y git
   git clone URL_DE_TU_REPO ~/jobnews
   cd ~/jobnews
   ```
2. **Corré el instalador** como root:
   ```bash
   sudo deploy/install_cloud.sh
   ```
   Instala paquetes (Python ≥ 3.12, `rclone`, Tailscale y las librerías de PDF), crea el usuario de sistema `jobnews`, crea un swap de 1 GB si la VM tiene poca RAM, copia el código a `/opt/jobnews`, arma el entorno virtual con `pip install -e ".[cloud]"` y registra el servicio `jobnews-daemon`. **No** instala Playwright: la nube nunca abre el navegador de LinkedIn. Si la distribución no trae Python 3.12 o más nuevo, en Ubuntu agrega el PPA deadsnakes; en Debian 13 usa el Python 3.13 del sistema.
3. **Activá Tailscale:**
   ```bash
   sudo tailscale up
   ```
   Abrí el link que imprime, iniciá sesión con la misma cuenta que en la Mac y aprobá la VM. Después anotá su IP (empieza con `100.`):
   ```bash
   tailscale ip -4
   ```
   La llamamos `IP_TAILSCALE_DE_LA_VM`. A partir de acá, usá esa IP (no la pública) para conectarte desde la Mac.
4. **Completá los secretos** en `/etc/jobnews/jobnews.env` (fuera del repo, que además los excluye con `.gitignore`):
   ```bash
   sudo nano /etc/jobnews/jobnews.env
   ```
   ```text
   JOBNEWS_ROLE=cloud
   JOBNEWS_DATA_DIR=/var/lib/jobnews
   JOBNEWS_SECRETS_DIR=/etc/jobnews
   JOBNEWS_ENV_FILE=/etc/jobnews/jobnews.env
   SYNC_BIND=IP_TAILSCALE_DE_LA_VM:8765
   SYNC_TOKEN=<el token que generaste en la Mac>
   JOBNEWS_BACKUP_REMOTE=gdrive-crypt
   GEMINI_API_KEY=AIza...
   TELEGRAM_BOT_TOKEN=123456789:AAA...
   TELEGRAM_CHAT_ID=123456789
   ```
   * Sin `SYNC_BIND` o sin `SYNC_TOKEN`, la API de sincronización queda desactivada y el worker no puede conectarse.
   * Si falta `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID`, el daemon arranca sin Telegram y lo avisa en el log. Antes de la primera prueba, mandale `/start` a tu bot desde Telegram.
   * `JOBNEWS_BACKUP_REMOTE` es el destino cifrado de los backups; hasta que lo configures (sección de backups) el backup diario falla y avisa.
5. **Dónde queda cada cosa en la VM:**

   | Ruta | Contenido |
   |---|---|
   | `/opt/jobnews` | Código, `.venv`, `config.yaml`, `cv_master.json`, `fonts/`, `daemon.log` |
   | `/var/lib/jobnews` | Datos: `tracker.db`, `output_applications/`, `backups/` |
   | `/etc/jobnews` | Secretos: `jobnews.env`, `token.json`, `credentials.json` |

   `/etc/jobnews` queda con `drwx------ jobnews jobnews` y `jobnews.env` con `-rw------- root root` (verificalo con `sudo ls -ld /etc/jobnews /etc/jobnews/jobnews.env`). La carpeta es de `jobnews` para que el daemon pueda renovar `token.json`; systemd lee `jobnews.env` como root. `daemon.log` rota (10 MB, 3 backups). También hay logs con `journalctl -u jobnews-daemon -f`.

> **Importante:** el servicio corre el código de `/opt/jobnews`, no el de `~/jobnews`. Un `git pull` en tu clone no actualiza el servicio;: para eso se usa `deploy/update_cloud.sh` (sección Mantenimiento).

---

## Parte 4: Migrar tus datos y primer arranque (~10 minutos)

### 4.1 Migrar desde la Mac
Desde la raíz del repo en tu Mac, usando la IP de Tailscale de la VM:
```bash
deploy/migrate_to_cloud.sh USUARIO_VM@IP_TAILSCALE_DE_LA_VM
```
El script frena el daemon local y el launch agent del worker, hace un backup local en `backups/` (que está en `.gitignore`: contiene tus datos), y copia a la VM:

| Origen en la Mac | Destino en la VM |
|---|---|
| `tracker.db`, `output_applications/` | `/var/lib/jobnews/` |
| `cv_master.json`, `config.yaml`, `fonts/` | `/opt/jobnews/` |
| `token.json`, `credentials.json` | `/etc/jobnews/` (modo 600, dueño `jobnews`) |

Termina con `Done. On the VM: sudo systemctl start jobnews-daemon`. Los CVs ya generados siguen siendo válidos: las rutas guardadas en la base se resuelven por nombre de archivo dentro de `output_applications/`.

### 4.2 Arrancar el servicio
En la VM:
```bash
sudo systemctl start jobnews-daemon
journalctl -u jobnews-daemon -f     # Ctrl+C para salir
```
No tiene que aparecer `Running daemon without Telegram` ni errores de permisos de archivos secretos.

### 4.3 Verificar
1. **Telegram:** llega un mensaje "Cloud daemon started (role=cloud)". Probá `/status`: incluye la hora de la última sincronización del worker (todavía vacía).
2. **Arranque automático y recuperación:**
   ```bash
   systemctl is-enabled jobnews-daemon        # enabled
   sudo systemctl kill -s KILL jobnews-daemon # vuelve solo en ~10 s
   systemctl status jobnews-daemon
   ```
   El servicio usa `Restart=always` con `RestartSec=10`: se reinicia tras una caída y al reiniciar la VM.
3. **API desde tu Mac** (con el token real):
   ```bash
   curl -H "Authorization: Bearer <SYNC_TOKEN>" "http://IP_TAILSCALE_DE_LA_VM:8765/applications?status=approved"
   ```
   Debe devolver una lista JSON (posiblemente vacía). Sin el encabezado responde 401.

Los horarios de los agentes salen de `config.yaml`, en la zona horaria configurada (no la de la VM).

> **No dejes el daemon de la Mac prendido** (`--mode daemon`) mientras la nube esté activa: los dos procesarían las mismas ofertas y competirían por el bot de Telegram.

---

## Parte 5: El worker en tu Mac (launchd)

El worker es un proceso que hace un ciclo de 60 segundos. En cada vuelta compara la hora actual con la última ejecución de cada tarea:

| Tarea | Frecuencia | Detalle |
|---|---|---|
| Latido (`heartbeat`) | 60 s | La nube registra cuándo fue la última sincronización |
| Apply | 5 min | Postula las aprobadas |
| Enriquecimiento | 15 min (`enrichment_interval_minutes`) | Corre también apenas arranca el proceso. Sin ofertas `pending`, no abre el navegador |

Como se basa en la hora real, **al despertar la Mac de la suspensión, la próxima vuelta ya encuentra las tareas vencidas y las corre enseguida**. Un archivo de bloqueo (`worker.lock`) impide que corran dos workers o dos enriquecimientos a la vez.

### Paso 1: Instalar el entorno en la Mac
Si ya hiciste la Parte 2 de `GUIA_PUESTA_EN_MARCHA.md` (venv, `pip install -e .`, `playwright install chromium`), ya está. Iniciá sesión en LinkedIn una vez:
```bash
python -m jobnews --mode login
```
Cerrá la ventana al terminar para guardar la sesión.

### Paso 2: Apuntar el worker a la VM
En el `config.yaml` **de tu Mac** agregá (a nivel superior):
```yaml
sync_url: "http://100.x.y.z:8765"
```
`SYNC_TOKEN` (el mismo de la VM) y `GEMINI_API_KEY` van como variables de entorno. No pongas el token en `config.yaml`.

### Paso 3: Probar a mano
Desde la raíz del repo, con el venv activo (`--dry-run` hace una sola pasada sin escribir nada):
```bash
export SYNC_TOKEN="<el token>"
export GEMINI_API_KEY="AIza..."
python -m jobnews --mode worker --role worker --dry-run
```
Si el worker no encuentra `sync_url` o `SYNC_TOKEN`, termina con un error que lo explica.

### Paso 4: Instalar el launch agent
El archivo `deploy/com.jobnews.worker.plist` arranca el worker **al iniciar sesión** (`RunAtLoad`) y lo relanza si se cae (`KeepAlive`).

1. Copialo y editalo:
   ```bash
   cp deploy/com.jobnews.worker.plist ~/Library/LaunchAgents/
   nano ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
   Reemplazá `/Users/YOURUSER` por tu usuario (en `ProgramArguments` y `WorkingDirectory`, apuntando a tu `.venv` y a la raíz del repo), y completá `SYNC_TOKEN` y `GEMINI_API_KEY`.
2. El plist ahora contiene secretos. Dejalo solo para vos:
   ```bash
   chmod 600 ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
3. Cargalo:
   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
   (En macOS más viejos: `launchctl load ~/Library/LaunchAgents/com.jobnews.worker.plist`.)
4. Verificá:
   ```bash
   launchctl list | grep jobnews
   tail -f /tmp/jobnews-worker.log
   ```
   En la VM, `/status` en Telegram tiene que mostrar la hora de la última sincronización del worker.

### Cómo se comporta
* **Inicio de sesión:** el worker arranca solo y enriquece de inmediato todas las ofertas `pending`.
* **Despertar de la suspensión:** retoma en la próxima vuelta (menos de ~60 s) y se pone al día.
* **Mac apagada:** la nube sigue. Si pasan más de 48 h sin sincronizar y hay postulaciones `approved`, `/status` te lo advierte.
* **Sesión de LinkedIn vencida:** el worker deja la oferta `pending` y te manda un aviso por Telegram para que corras `--mode login`. Frená el worker antes de iniciar sesión, para que no compita por el perfil del navegador:
  ```bash
  launchctl bootout gui/$(id -u)/com.jobnews.worker
  python -m jobnews --mode login
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
  ```
* **VM inalcanzable:** el worker corta la tarea sin cambiar ningún estado, lo registra y reintenta en la próxima vuelta.
* **El bot de Telegram no corre en la Mac.** Solo la VM atiende el bot. No levantes un `--mode daemon` local mientras la nube esté activa (dos consumidores generan conflictos de polling).

---

---

## Parte 6: Mantenimiento

### Actualizar el código
Subí los cambios desde la Mac (`git push`) y, en la VM:
```bash
cd ~/jobnews && git pull && sudo deploy/update_cloud.sh
```
El script hace `git pull` en tu clone, copia `src/`, `pyproject.toml` y `deploy/` a `/opt/jobnews`, actualiza dependencias y reinicia el servicio. No toca `config.yaml`, `cv_master.json`, `tracker.db`, `jobnews.env` ni los secretos. El primer `git pull` de arriba trae la versión más nueva del propio script; en las siguientes actualizaciones alcanza con `sudo deploy/update_cloud.sh`.

Si cambiás `config.yaml` o `cv_master.json` (no están en git), copialos a `/opt/jobnews/` a mano o con `deploy/migrate_to_cloud.sh`, y reiniciá el servicio.

### Re-autorizar Google (`token.json`)
Si Google revoca el acceso (el daemon avisa por Telegram: *re-autorizá*):

1. En la Mac, borrá el `token.json` viejo y corré `python -m jobnews --mode once` para autorizar de nuevo.
2. Copialo a la VM:
   ```bash
   scp token.json USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/token.json
   ssh -t USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo install -o jobnews -g jobnews -m 600 /tmp/token.json /etc/jobnews/token.json && rm /tmp/token.json"
   ```
3. No hace falta reiniciar: el daemon retoma Gmail y Calendar cuando cambia la fecha de modificación de `token.json`.

Mientras el token es válido, el daemon lo renueva solo y guarda la versión nueva en `/etc/jobnews/token.json`.

### Rotar secretos (solo cuando hace falta)
**No es parte de una actualización:** `update_cloud.sh` no toca `/etc/jobnews/jobnews.env`. Rotá un secreto solo si se expuso (lo pegaste en un chat, una captura, un log o un commit), si perdiste un dispositivo o el acceso a la VM, si el proveedor invalida la clave, o al cerrar la nube (Parte 9).

Para rotar: generá el valor nuevo en el proveedor (por ejemplo `GEMINI_API_KEY` en AI Studio, `TELEGRAM_BOT_TOKEN` con `@BotFather`; para `SYNC_TOKEN`, un token nuevo igual que en la Parte 1, el mismo en la VM y en la Mac). Editá `/etc/jobnews/jobnews.env` en la VM (y el plist del worker en la Mac si cambia `SYNC_TOKEN` o `GEMINI_API_KEY`), revocá el valor viejo y corré `sudo systemctl restart jobnews-daemon`. El procedimiento detallado está en `GUIA_PUESTA_EN_MARCHA.md`.

---

## Parte 7: Backups y restauración

El daemon en la nube hace un backup consistente de `tracker.db` **todos los días a las 03:30**, lo comprime, lo sube **cifrado** a un destino fuera de la VM y conserva los últimos `backup_keep` (14 por defecto, configurable en `config.yaml`). Si falla, lo registra y te avisa por Telegram (`BACKUP FALLIDO`).

### 7.1 Configurar `rclone` con cifrado (`crypt`)
Los backups contienen datos personales, así que se cifran antes de subir. Hacelo **como el usuario `jobnews`** (su configuración de `rclone` es la que usa el daemon).

1. **Instalá `rclone` en tu Mac** (para autorizar Google Drive con navegador):
   ```bash
   brew install rclone
   ```
2. **En la VM**, abrí el asistente:
   ```bash
   sudo -u jobnews -H rclone config
   ```
3. **Remoto 1, Google Drive:** `n` (nuevo), nombre `gdrive`, tipo `drive`, dejá vacíos el Client ID y el secret, alcance `drive.file` (acceso solo a los archivos que crea rclone). Cuando pregunte por auto config, respondé **`n`** (VM sin navegador). Te da un comando `rclone authorize "drive" ...`: corrélo **en tu Mac**, autorizá en el navegador y pegá el resultado en la VM.
4. **Remoto 2, cifrado:** `n`, nombre **`gdrive-crypt`**, tipo `crypt`, `remote` = `gdrive:jobnews-crypt`. Elegí cifrar los nombres de archivo (`standard`) y dejá que genere contraseñas fuertes (una **contraseña** y una **sal**, `password2`).
5. **Guardá la contraseña y la sal en tu gestor de contraseñas.** Sin ellas **no se pueden leer los backups**. También podés exportar la configuración con `rclone config show gdrive-crypt`, pero tratá esa salida como un secreto.
6. **Verificá:**
   ```bash
   sudo -u jobnews -H rclone lsd gdrive-crypt:
   ```
7. `JOBNEWS_BACKUP_REMOTE=gdrive-crypt` ya está en `/etc/jobnews/jobnews.env`. Los backups quedan en `jobnews-backups/` dentro del remoto. Sin esa variable, el backup local se crea, pero la tarea falla y avisa, porque un backup solo en el disco de la VM no cuenta.

### 7.2 Probar un backup a mano
```bash
sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt \
  /opt/jobnews/.venv/bin/python -m jobnews --mode backup
```
Imprime `Backup written: ...`. Se pasan las variables a mano porque el usuario `jobnews` no puede leer `/etc/jobnews/jobnews.env` (es `root:root 600`; solo systemd lo lee). Verificá que subió:
```bash
sudo -u jobnews -H rclone lsf gdrive-crypt:jobnews-backups/
```
Los nombres tienen la forma `tracker-AAAAMMDDTHHMMSSZ.db.gz`.

### 7.3 Restaurar un backup
1. **Elegí el backup** y bajalo a la VM:
   ```bash
   sudo -u jobnews -H rclone lsf gdrive-crypt:jobnews-backups/
   sudo -u jobnews -H rclone copyto gdrive-crypt:jobnews-backups/tracker-AAAAMMDDTHHMMSSZ.db.gz /var/lib/jobnews/backups/restore.db.gz
   ```
   (Si el backup local más reciente te sirve, está en `/var/lib/jobnews/backups/`.)
2. **Frená el daemon** (el restore se niega a correr mientras esté activo):
   ```bash
   sudo systemctl stop jobnews-daemon
   ```
3. **Restaurá:**
   ```bash
   sudo -u jobnews env JOBNEWS_DATA_DIR=/var/lib/jobnews /opt/jobnews/.venv/bin/python -m jobnews --mode restore --file /var/lib/jobnews/backups/restore.db.gz
   ```
   Descomprime a un archivo temporal, corre una verificación de integridad y recién entonces reemplaza `tracker.db` de un solo paso. Si el backup está dañado, no toca la base actual. Descarta los archivos `-wal` y `-shm` viejos.
4. **Arrancá de nuevo** y verificá con `/status`:
   ```bash
   sudo systemctl start jobnews-daemon
   ```
5. Los CVs y capturas (`output_applications/`) **no** forman parte del backup de la base. Si perdés la VM, regenerá los CVs o recuperalos de tu Mac (el worker conserva una copia local de lo que descargó). Para tener más protección, copiá `/var/lib/jobnews/output_applications/` a tu Mac de vez en cuando con `scp -r` o `rclone`.

---

---

## Parte 8: Límites gratuitos y costos

> **Verificá los límites vigentes antes de desplegar.** Los proveedores cambian cupos y condiciones. Lo siguiente es una referencia; la fuente de verdad son estas páginas:
> * Oracle: `https://www.oracle.com/cloud/free/` y su FAQ de Always Free.
> * Google Cloud: `https://cloud.google.com/free/docs/free-cloud-features`.
> * Tailscale: `https://tailscale.com/pricing`.
> * Google Drive: `https://one.google.com/about/plans` (15 GB compartidos con Gmail y Fotos).
> * Gemini: `https://ai.google.dev/pricing`.

### 8.1 Límites de referencia y cómo no excederlos

| Recurso | Límite gratuito de referencia | Cómo no excederlo |
|---|---|---|
| **Oracle Always Free: cómputo** | Instancias AMD micro (1 GB de RAM) y un cupo de núcleos/RAM Arm que se redujo en 2026 a 2 OCPU y 12 GB, según fuentes públicas (verificar) | Creá **una sola** instancia con una forma marcada *Always Free eligible*. No cambies a formas que no lo sean |
| **Oracle: almacenamiento** | Volúmenes de bloque y de arranque con un cupo total (del orden de 200 GB) | Dejá el disco de arranque por defecto. No crees volúmenes extra |
| **Oracle: cuenta inactiva** | Oracle puede considerar abandonadas las cuentas sin uso por 30 días o más (y puede reclamar instancias muy ociosas) | Un daemon que corre a diario cuenta como uso. Revisá la política vigente; si te preocupa, pasar la cuenta a pago por uso (*Pay As You Go*) mantiene gratis los recursos Always Free y sigue protegida por la alerta de gasto |
| **GCP e2-micro** | 1 instancia e2-micro por mes en regiones elegibles de EE. UU.; 30 GB de disco estándar; unos pocos GB de tráfico saliente gratuito | Una sola instancia, región elegible, disco **estándar** (no SSD ni balanceado), sin IP estática sobrante, sin copias de disco (*snapshots*) que excedan el cupo. Tráfico saliente bajo (este sistema usa muy poco) |
| **Tailscale Personal** | Gratis para uso personal, con tope de dispositivos y usuarios | Solo tu Mac, la VM y tu celular (opcional) |
| **Google Drive (backups)** | 15 GB compartidos entre Drive, Gmail y Fotos | Cada backup pesa pocos MB comprimido; `backup_keep: 14` lo mantiene chico. Revisá el espacio cada tanto |
| **Gemini (nivel gratuito)** | Cuota diaria y por minuto que varía según el modelo | El sistema salta el trabajo afectado ante un error de cuota, lo registra y reintenta en la próxima corrida. Tras 3 corridas seguidas con error de cuota, te avisa por Telegram. Si pasa seguido, espaciá horarios o reducí `max_drafts` en `config.yaml` |
| **Swap / disco de la VM** | Parte del disco gratuito | El swap de 1 GB del instalador sale del mismo disco; `daemon.log` rota (10 MB × 4 archivos como máximo) |

Hábitos para mantenerte en 0 USD:
* Revisá la consola de facturación del proveedor la primera semana y después una vez al mes.
* No crees recursos "de prueba" que olvides (instancias extra, IPs reservadas, volúmenes, snapshots).
* Si el proveedor ofrece promociones o créditos de prueba que caducan, tené presente cuándo terminan.
* Mantené `cost_ceiling_usd: 0` en `config.yaml` mientras uses solo lo gratuito.

### 8.2 Costo mensual esperado

| Recurso | Costo mensual |
|---|---|
| VM Oracle Always Free (o GCP e2-micro) | 0 USD, sujeto a los términos vigentes del proveedor |
| Tailscale Personal | 0 USD |
| `rclone` hacia Google Drive (cupo gratuito) | 0 USD |
| Gemini, nivel gratuito | 0 USD dentro de la cuota |
| **Total** | **0 USD** |

---

## Parte 9: Volver a modo local (standalone)

Podés dejar la nube cuando quieras: el modo `standalone` es el comportamiento de siempre y el código no cambia.

1. **Frená el worker de la Mac:**
   ```bash
   launchctl bootout gui/$(id -u)/com.jobnews.worker
   rm ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```
2. **Hacé un backup fresco en la VM y frená el daemon:**
   ```bash
   sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt \
     /opt/jobnews/.venv/bin/python -m jobnews --mode backup
   sudo systemctl stop jobnews-daemon
   sudo systemctl disable jobnews-daemon
   ```
3. **Traé los datos a la Mac.** Dejá la base más reciente y los archivos generados:
   ```bash
   ssh -t USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo cp /var/lib/jobnews/tracker.db /tmp/tracker.db && sudo cp /etc/jobnews/token.json /tmp/token.json && sudo chmod 644 /tmp/tracker.db /tmp/token.json"
   scp USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/tracker.db ./tracker.db
   scp USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/token.json ./token.json
   scp -r USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/var/lib/jobnews/output_applications/. ./output_applications/
   ssh USUARIO_VM@IP_TAILSCALE_DE_LA_VM "rm /tmp/tracker.db /tmp/token.json"
   chmod 600 token.json
   ```
   Antes, hacé una copia de la `tracker.db` vieja de tu Mac por si querés comparar. (Alternativa: bajá el `.db.gz` del backup cifrado y usá `python -m jobnews --mode restore --file <archivo>`.)
4. **Sacá la configuración de la nube** de tu Mac: borrá `sync_url` de `config.yaml` y asegurate de que no haya `JOBNEWS_ROLE`, `JOBNEWS_DATA_DIR` ni `JOBNEWS_SECRETS_DIR` definidos en tu terminal ni en `~/.zshrc`. Sin rol configurado, el sistema corre como `standalone`.
5. **Arrancá como siempre**, desde la raíz del repo con el venv activo:
   ```bash
   python -m jobnews --mode daemon
   ```
   Con esto, Scout enriquece y puntúa en la misma corrida (como antes) y Apply corre local.
6. **Ofertas que quedaron `pending`:** Tailor las retiene hasta que pasen las `enrichment_timeout_hours` (24 h por defecto) y después las procesa. Si querés que no esperen, bajá ese valor en `config.yaml`.
7. **Telegram:** desde que la VM se apaga, el bot lo atiende solo tu Mac. Asegurate de que la VM esté frenada para no tener dos consumidores del bot.
8. **Cerrá la nube para no dejar nada corriendo:** borrá la instancia y sus volúmenes desde la consola del proveedor, quitá la VM de Tailscale (panel de administración → *Remove*), y revocá o borrá la carpeta `jobnews-backups/` de Drive cuando ya no la necesites. Si querés conservar los backups, guardá antes la contraseña y la sal de `rclone crypt`.
9. **Rotá los secretos** que estuvieron en la VM (`TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY`) con el procedimiento de rotación de `GUIA_PUESTA_EN_MARCHA.md`, y revocá el acceso de la app en tu cuenta de Google (`https://myaccount.google.com/permissions`) si vas a generar un `token.json` nuevo.

---

---

## Parte 10: Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `E: Unable to locate package software-properties-common` al instalar | Debian no trae ese paquete. Usá la versión actual de `deploy/install_cloud.sh`, que no lo necesita. |
| `cannot load library 'libgobject-2.0-0'` en la Mac | Python no encuentra las librerías de Homebrew. Ver Parte 1, paso 1. |
| `Permission denied (publickey)` al migrar | Usuario equivocado (no es `ubuntu` en Google Cloud) o tu clave no está en `~/.ssh/authorized_keys` de ese usuario. Ver Parte 2, pasos 6 y 7. |
| El script de migración se queda en `[sudo] password for ...` | El usuario no tiene sudo sin contraseña. Cancelá con Ctrl+C y seguí el paso 8 de la Parte 2. Los archivos ya copiados quedan en `/tmp/jobnews-migrate` y el script se puede repetir. |
| `HTTP 402 ... prepayment credits are depleted` en el log | Se acabaron los créditos prepagos de Gemini. Recargá en `https://aistudio.google.com/projects`. El daemon salta el trabajo y reintenta en la próxima corrida; no se pierde nada. |
| `Telegram bot failed to start (BadRequest)` | Con la versión actual, el mensaje de inicio ya no usa caracteres que rompen el Markdown. Si persiste, revisá `TELEGRAM_CHAT_ID` (numérico, sin comillas ni espacios) y mandale `/start` al bot. |
| Actualicé el código con `git pull` y el servicio sigue igual | El servicio corre `/opt/jobnews`. Usá `sudo deploy/update_cloud.sh` (Parte 6). |
| `git pull` falla en `/opt/jobnews` con `Permission denied (publickey)` | `/opt/jobnews` es una copia sin credenciales de Git. Hacé el `pull` en `~/jobnews`. |

---

## Referencia rápida

| Tarea | Comando |
|---|---|
| Estado del daemon (VM) | `systemctl status jobnews-daemon` |
| Logs en vivo (VM) | `journalctl -u jobnews-daemon -f` |
| Reiniciar (VM) | `sudo systemctl restart jobnews-daemon` |
| Actualizar código (VM) | `cd ~/jobnews && git pull && sudo deploy/update_cloud.sh` |
| Worker en vivo (Mac) | `tail -f /tmp/jobnews-worker.log` |
| Frenar / iniciar worker (Mac) | `launchctl bootout gui/$(id -u)/com.jobnews.worker` / `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist` |
| Login de LinkedIn (Mac) | `python -m jobnews --mode login` |
| Backup a mano (VM) | ver 7.2 |
| Restaurar (VM) | `--mode restore --file <archivo.db.gz>` con el daemon frenado (ver 7.3) |

Los archivos `credentials.json`, `token.json`, `jobnews.env`, el plist con `SYNC_TOKEN`, `playwright_profile/` y la configuración de `rclone` dan acceso a tus cuentas y datos: no los compartas ni los subas a ningún repositorio.
