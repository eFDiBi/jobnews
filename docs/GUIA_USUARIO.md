# Guía del usuario

Esta guía es para quien usa jobnews para buscar y postularse a empleos. Si querés modificar el código, abrí la guía del desarrollador. Si buscás de dónde sale una clave o un token, abrí [la guía de configuración](GUIA_CONFIGURACION.md).

> **Atención:** todos los valores de claves y tokens en esta guía son ejemplos (`AIza...`, `123456789:AAA...`, `<SYNC_TOKEN>`). Nunca pegues un valor real en un archivo que se commitea ni en un chat.

## Contenido

1. [Elegí tu escenario](#0-elegí-tu-escenario)
2. [Antes de empezar: requisitos y cuentas](#1-antes-de-empezar-requisitos-y-cuentas)
3. [Instalación](#2-instalación)
4. [Primera ejecución](#3-primera-ejecución)
5. [Actualización](#4-actualización)
6. [Cómo usarlo: de la alerta a la entrevista](#5-cómo-usarlo-de-la-alerta-a-la-entrevista)
7. [Mantenimiento](#6-mantenimiento)
8. [Preguntas frecuentes](#7-problemas-frecuentes)

---

## 0. Elegí tu escenario

Elegí uno. Cada sección de esta guía indica a qué escenario pertenece.

| Escenario | Qué significa | Cuándo elegirlo | Dónde seguir |
|---|---|---|---|
| Local | Todo corre en tu Mac: agentes, bot de Telegram y navegador (rol `standalone`). | Querés empezar rápido y no te importa que el sistema se detenga cuando la Mac está apagada. | [2.1 Instalación Local](#21-local), [3.1 Primera ejecución Local](#31-local), [4.1 Actualización Local](#41-local) |
| Híbrido | Una VM gratuita corre los agentes, el bot y la base de datos (rol `cloud`). La Mac corre solo el Worker (rol `worker`): enriquecimiento, Apply y login de LinkedIn. | Querés que el sistema siga funcionando con la Mac apagada. Necesitás una cuenta en un proveedor de VM y Tailscale. | [2.2 Instalación Híbrido](#22-híbrido), [3.2 Primera ejecución Híbrido](#32-híbrido), [4.2 Actualización Híbrido](#42-híbrido-vm-y-mac) |

Las secciones 5, 6 y 7 aplican a los dos escenarios, salvo donde se indique lo contrario.

## 1. Antes de empezar: requisitos y cuentas

### 1.1 Requisitos de la Mac

Abrí la app Terminal y corré cada comando de verificación. Si alguno falla, instalá lo que falta y repetí la verificación.

Dónde: [Mac] cualquier carpeta

| Requisito | Comando de verificación | Resultado esperado | Si falta |
|---|---|---|---|
| macOS | `sw_vers -productVersion` | Un número de versión, por ejemplo `14.5` | Actualizá macOS desde Ajustes del Sistema |
| Python 3.12 o superior | `python3 --version` | `Python 3.12.x` o mayor | `brew install python@3.12` |
| Git | `git --version` | `git version 2.x` | `brew install git` (o `xcode-select --install`) |
| Homebrew | `brew --version` | `Homebrew 4.x` | Seguí las instrucciones de <https://brew.sh> |

Homebrew se usa para instalar Python, Git y las librerías de PDF (`pango`). Los comandos de instalación en detalle están en [2.1 Instalación Local](#21-local).

### 1.2 Cuentas y claves

Cada clave, token y cuenta se explica una sola vez en la guía de configuración. Esta guía te manda ahí con un enlace cada vez que los necesitás.

| Qué necesitás | Local | Híbrido | Dónde se explica |
|---|---|---|---|
| Cuenta de Google y proyecto de Google Cloud (`credentials.json`, `token.json`) | Sí | Sí | [credentials.json](GUIA_CONFIGURACION.md#credentialsjson), [token.json](GUIA_CONFIGURACION.md#tokenjson) |
| Bot de Telegram (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) | Sí | Sí | [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token), [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id) |
| Clave de Gemini (`GEMINI_API_KEY`) | Sí | Sí | [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key) |
| Clave de Groq (`GROQ_API_KEY`) | Sí | Sí | [GROQ_API_KEY](GUIA_CONFIGURACION.md#groq_api_key) |
| Clave de OpenRouter (`OPENROUTER_API_KEY`) | Sí | Sí | [OPENROUTER_API_KEY](GUIA_CONFIGURACION.md#openrouter_api_key) |
| Token de sincronización (`SYNC_TOKEN`) | No | Sí | [SYNC_TOKEN](GUIA_CONFIGURACION.md#sync_token) |
| Cuenta en el proveedor de VM y Tailscale | No | Sí | [Cuentas necesarias](GUIA_CONFIGURACION.md#1-cuentas-necesarias) |

## Convenciones de esta guía

1. Cada procedimiento es una lista numerada. Cada paso es una sola acción.
2. Antes de cada bloque de comandos hay una línea `Dónde:` que dice en qué máquina, en qué carpeta y en qué entorno correrlo. Ejemplo:

   ```text
   Dónde: [Mac] raíz del repo, venv activo
   ```

   "Raíz del repo" es la carpeta que contiene `pyproject.toml`. "venv activo" significa que el prompt de la terminal empieza con `(.venv)`.
3. En el escenario Híbrido, cada paso empieza con una etiqueta:
   * `[Mac]`: el paso se hace en tu Mac.
   * `[VM]`: el paso se hace en la VM, dentro de una sesión SSH.
4. Debajo de cada comando, un bloque `text` muestra la salida esperada. Si lo que ves es distinto, andá a [7. Problemas frecuentes](#7-problemas-frecuentes).
5. Los avisos importantes empiezan con `**Atención:**` en un bloque de cita.
6. Cada vez que aparece una clave o un token, lleva un enlace a su fila en la guía de configuración. Ejemplo: [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key).
7. Los comandos que modifican o borran datos van precedidos de un paso de backup.

## 2. Instalación

### 2.1 Local

Escenario Local: todo corre en tu Mac. Antes de empezar, confirmá que cumplís los [requisitos de la Mac](#11-requisitos-de-la-mac).

#### 2.1.1 Instalar el programa

1. Instalá las librerías de PDF con Homebrew. WeasyPrint las necesita para generar los CV.

   Dónde: [Mac] cualquier carpeta

   ```bash
   brew install pango
   ```

2. Cloná el repo en la carpeta donde quieras guardarlo (por ejemplo `~/Documents`). Reemplazá `URL_DE_TU_REPO` por la URL de tu repositorio.

   Dónde: [Mac] la carpeta que contiene el lugar donde querés el repo

   ```bash
   git clone URL_DE_TU_REPO jobnews
   cd jobnews
   ```

3. Verificá que estás en la raíz del repo (la carpeta que contiene `pyproject.toml`).

   ```bash
   ls pyproject.toml
   ```

   ```text
   pyproject.toml
   ```

4. Creá el entorno virtual.

   Dónde: [Mac] raíz del repo

   ```bash
   python3 -m venv .venv
   ```

5. Activá el entorno virtual. Tenés que repetir este paso en cada terminal nueva.

   ```bash
   source .venv/bin/activate
   ```

   El prompt ahora empieza con `(.venv)`.

6. Instalá el paquete.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   pip install -e .
   ```

   ```text
   Successfully installed ... jobnews-...
   ```

7. Instalá el navegador Chromium que usa Playwright.

   ```bash
   playwright install chromium
   ```

8. Copiá tus archivos de configuración a la raíz del repo si todavía no están: `config.yaml` y `cv_master.json`. Los vas a editar en [3.1 Primera ejecución Local](#31-local).

9. Verificá que WeasyPrint encuentra las librerías.

   ```bash
   python -c "import weasyprint; print('WeasyPrint OK')"
   ```

   ```text
   WeasyPrint OK
   ```

   Si ves `cannot load library 'libgobject-2.0-0'`, las librerías están en Homebrew pero Python no las encuentra. Solucionalo una vez:

   ```bash
   echo 'export DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:$DYLD_FALLBACK_LIBRARY_PATH"' >> ~/.zshrc
   ```

   Cerrá la terminal, abrí una nueva, volvé a la raíz del repo, activá el venv y repetí la verificación. En una Mac con Intel, Homebrew está en `/usr/local/lib`: usá esa ruta en lugar de `/opt/homebrew/lib`.

#### 2.1.2 Conseguir las credenciales

Seguí este orden. Cada procedimiento está en la guía de configuración: abrí el enlace, hacelo completo y volvé acá para la verificación. Guardá cada valor en tu gestor de contraseñas, no en Telegram ni en notas sin protección.

1. **Bot de Telegram.** Seguí [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token). Incluye enviar `/start` a tu bot.

   Verificación: tenés un valor con la forma `123456789:AAA...` guardado y tu bot aparece en tu lista de chats de Telegram.

2. **Chat id.** Seguí [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id).

   Verificación: tenés un número sin comillas ni espacios (por ejemplo `123456789`). Si queda vacío, el bot rechaza todos los chats.

3. **Clave de Gemini.** Seguí [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key).

   Verificación: la clave empieza con `AIza...`. La prueba completa se hace en el paso 3 de [2.1.3](#213-variables-de-entorno) con `--mode demo`. De manera similar, se pueden sumar API KEY para utilizar otros plataformas con LLMs.

4. **`credentials.json`.** Seguí primero [Proyecto de Google Cloud](GUIA_CONFIGURACION.md#proyecto-de-google-cloud) y después [credentials.json](GUIA_CONFIGURACION.md#credentialsjson). Dejá el archivo en la raíz del repo.

   Dónde: [Mac] raíz del repo

   ```bash
   ls credentials.json
   ```

   ```text
   credentials.json
   ```

   Verificación: el comando muestra el nombre del archivo. Si dice `No such file or directory`, el archivo está en otra carpeta (por ejemplo `Descargas`). Movelo a la raíz del repo.

> **Atención:** `credentials.json` está en `.gitignore`. Nunca lo commitees ni lo subas a un chat. `token.json` se crea después, en [3.1 Primera ejecución Local](#31-local) ([token.json](GUIA_CONFIGURACION.md#tokenjson)).

#### 2.1.3 Variables de entorno

El programa lee las claves desde variables de entorno. `GEMINI_API_KEY` es obligatoria para `once` y `daemon` (salvo con `--simulate`). `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` solo se usan con `daemon`. Las variables `GROQ_API_KEY / OPENROUTER_API_KEY` **son opcionales**, como fallback en caso que se agoten los créditos con Gemini.

**Para la sesión actual de la terminal.** Se pierden al cerrarla.

1. Exportá las tres variables. Reemplazá los valores de ejemplo por los tuyos.

   Dónde: [Mac] cualquier carpeta, en la terminal donde vas a correr el programa

   ```bash
   export GEMINI_API_KEY="AIza..."
   export GROQ_API_KEY="..."
   export OPENROUTER_API_KEY="..."
   export TELEGRAM_BOT_TOKEN="123456789:AAA..."
   export TELEGRAM_CHAT_ID="123456789"
   ```

   Variables: [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key), [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token), [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id).

2. Verificá que están definidas sin mostrar su valor.

   ```bash
   for v in GEMINI_API_KEY GROQ_API_KEY OPENROUTER_API_KEY TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID; do [ -n "${(P)v}" ] && echo "$v definida" || echo "$v FALTA"; done
   ```

   ```text
   GEMINI_API_KEY definida
   TELEGRAM_BOT_TOKEN definida
   TELEGRAM_CHAT_ID definida
   ```

3. Probá la clave de Gemini.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode demo
   ```

   Verificación: el comando termina sin errores de autenticación.

**Para que persistan.** Las variables quedan guardadas para toda terminal nueva.

1. Hacé un backup de tu archivo de configuración de la shell, si existe.

   ```bash
   cp ~/.zshrc ~/.zshrc.bak
   ```

   Si dice `No such file or directory`, no tenés `~/.zshrc` todavía y no hay nada que respaldar.

2. Abrí `~/.zshrc` con un editor (`open -e ~/.zshrc`) y agregá al final:

   ```bash
   export GEMINI_API_KEY="AIza..."
   export GROQ_API_KEY="..."
   export OPENROUTER_API_KEY="..."
   export TELEGRAM_BOT_TOKEN="123456789:AAA..."
   export TELEGRAM_CHAT_ID="123456789"
   ```

   Recordá que GROQ_API_KEY y OPENROUTER_API_KEY son opcionales, como fallback si se agotan los créditos de Gemini.

3. Restringí los permisos del archivo, porque ahora contiene claves.

   ```bash
   chmod 600 ~/.zshrc
   ```

4. Cerrá la terminal y abrí una nueva. Repetí la verificación del paso 2 de la sesión actual.

   Si las tres variables dicen `definida`, quedaron persistentes.

> **Atención:** no pegues estas claves en `config.yaml` ni en ningún archivo del repo que se commitee. Si una clave se expone, rotala con el procedimiento de la [guía de configuración](GUIA_CONFIGURACION.md).

#### 2.1.4 Verificación final de la instalación Local

1. Abrí una terminal nueva, andá a la raíz del repo y activá el venv.

   ```bash
   cd ~/ruta/a/jobnews
   source .venv/bin/activate
   ```

2. Corré la simulación sin escribir nada.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

   Salida esperada: el comando termina sin `Traceback` ni `ModuleNotFoundError` y muestra el reporte de estado. Es normal que las partes de Google avisen que no hay un token válido: `token.json` se crea en [3.1](#31-local).

3. Confirmá que el entorno está completo.

   ```bash
   which python
   python -c "import jobnews, weasyprint; print('Instalación OK')"
   ```

   ```text
   /ruta/a/jobnews/.venv/bin/python
   Instalación OK
   ```

Si algo falla, andá a [7. Problemas frecuentes](#7-problemas-frecuentes). Si todo salió bien, seguí con [3.1 Primera ejecución Local](#31-local).

### 2.2 Híbrido

Escenario Híbrido: una VM gratuita corre los agentes, el bot de Telegram y la base `tracker.db` (rol `cloud`). Tu Mac corre solo el Worker (rol `worker`). La Mac nunca abre `tracker.db`: habla con una API de sincronización que escucha solo en la IP de Tailscale de la VM (no hay puerto público) y exige el token `SYNC_TOKEN`. Si la Mac está apagada, la nube sigue trabajando.

Antes de empezar, confirmá que cumplís los [requisitos de la Mac](#11-requisitos-de-la-mac) y que tenés el bot de Telegram, `GEMINI_API_KEY` y `credentials.json` ([2.1.2](#212-conseguir-las-credenciales)). Tiempo total estimado: 60 a 90 minutos.

> **Atención:** los límites gratuitos de los proveedores cambian. Antes de crear la VM, verificá los límites vigentes en [Oracle Cloud Free](https://www.oracle.com/cloud/free/) o en [Google Cloud Free](https://cloud.google.com/free/docs/free-cloud-features).

#### 2.2.0 Qué se hace en la Mac y qué en la VM

| Paso | Dónde | Qué haces |
|---|---|---|
| 2.2.1 Preparar la Mac | `[Mac]` | Autorizar Google, instalar Tailscale, generar `SYNC_TOKEN` |
| 2.2.2 Crear la VM | `[Mac]` y `[VM]` | La alerta de facturación y la instancia se crean en el navegador (`[Mac]`). Después, entrar por SSH y dar acceso a tu Mac (`[VM]`) |
| 2.2.3 Instalar el daemon | `[VM]` | Clonar el repo, correr el instalador, activar Tailscale, completar `jobnews.env` |
| 2.2.4 Migrar los datos | `[Mac]` y `[VM]` | El script corre en la Mac (`[Mac]`). Después se arranca el servicio (`[VM]`) |
| 2.2.5 Instalar el Worker | `[Mac]` | Apuntar a la VM, probar a mano, cargar el launch agent |
| 2.2.6 Verificación final | `[Mac]` y `[VM]` | Mensaje de Telegram, `curl` a la API y prueba de reinicio |

Cada paso de las secciones siguientes empieza con `[Mac]` o `[VM]`. Si la etiqueta es `[VM]`, abrí una sesión SSH a la VM antes de correr el comando.

#### 2.2.1 Preparar la Mac

1. `[Mac]` Autorizá Google. Abre un navegador, por eso no se puede hacer en la VM. Se crea `token.json` en la raíz del repo ([token.json](GUIA_CONFIGURACION.md#tokenjson)).

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode once
   ```

   Verificación: el comando termina y existe `token.json`.

   ```bash
   ls token.json
   ```

   ```text
   token.json
   ```

   Si falla con `cannot load library 'libgobject-2.0-0'`, seguí el último paso de [2.1.1](#211-instalar-el-programa).

2. `[Mac]` Instalá Tailscale desde <https://tailscale.com/> (plan Personal, gratuito) e iniciá sesión. Es la red privada entre tu Mac y la VM. Cuenta: [Cuentas necesarias](GUIA_CONFIGURACION.md#1-cuentas-necesarias).

   Verificación: el ícono de Tailscale aparece en la barra de menú y dice que estás conectado.

3. `[Mac]` Generá el token de sincronización y guardalo en tu gestor de contraseñas. Lo vas a usar en la VM y en la Mac ([SYNC_TOKEN](GUIA_CONFIGURACION.md#sync_token)).

   Dónde: [Mac] cualquier carpeta

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   ```text
   <SYNC_TOKEN: una cadena de unos 43 caracteres>
   ```

4. `[Mac]` Tené a mano [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key), [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token) y [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id). Si usás Gemini con créditos prepagos, verificá que tengan saldo: con créditos agotados la API devuelve un error 402 y no se procesa nada.

#### 2.2.2 Crear la VM

Proveedor principal: Oracle Cloud Always Free. Alternativa: Google Cloud `e2-micro`. Sirve cualquier VM Linux con systemd (Ubuntu 22.04 o 24.04, Debian 12 o 13).

1. `[Mac]` Creá la cuenta del proveedor en el navegador. Pide una tarjeta para verificar identidad. No debería cobrar si te quedás dentro de lo gratuito.

2. `[Mac]` Configurá la alerta de facturación antes de crear nada. Ponela en tu tope de gasto, o en 1 USD si tu tope es 0. Si aceptás pagar (por ejemplo `cost_ceiling_usd: 5` en `config.yaml`), ponela en ese valor.

   * Oracle: **Billing & Cost Management → Budgets → Create budget**. Alcance: tu compartimento. Alertas al 50 % y al 100 %, con tu email.
   * Google Cloud: **Billing → Budgets & alerts → Create budget**. Umbrales de 50 %, 90 % y 100 %, con email.

   > **Atención:** las alertas avisan, no frenan el gasto. Si recibís una, borrá el recurso que no corresponde.

3. `[Mac]` Creá la instancia en la consola del proveedor.

   * Oracle: **Compute → Instances → Create instance**. Imagen Ubuntu 22.04 o 24.04. Forma marcada como **Always Free eligible**: `VM.Standard.A1.Flex` (1 a 2 OCPU, 6 a 12 GB) si hay stock, o `VM.Standard.E2.1.Micro` (1 GB de RAM; el instalador crea 1 GB de swap). Subí tu clave SSH pública. Disco por defecto.
   * Google Cloud: tipo `e2-micro`, región elegible para el nivel gratuito, disco estándar (no SSD) de hasta 30 GB, Ubuntu 22.04 o 24.04, o Debian.

4. `[Mac]` En la red de la instancia, dejá abierto solo el puerto 22 (SSH). No abras ningún otro puerto: la API de sincronización viaja por Tailscale.

5. `[Mac]` Entrá por SSH. En Oracle, reemplazá `IP_PUBLICA_DE_LA_VM` por la IP pública de la instancia. En Google Cloud podés usar el botón **SSH** de la consola.

   Dónde: [Mac] cualquier carpeta

   ```bash
   ssh ubuntu@IP_PUBLICA_DE_LA_VM
   ```

6. `[VM]` Anotá tu usuario en la VM. En Ubuntu de Oracle es `ubuntu`. En Google Cloud suele ser el nombre de tu cuenta de Google. Lo llamamos `USUARIO_VM` en el resto de la guía.

   Dónde: [VM] cualquier carpeta

   ```bash
   whoami
   ```

   ```text
   ubuntu
   ```

7. `[Mac]` Imprimí tu clave pública SSH para darle acceso a tu Mac. Si el archivo no existe, creala con `ssh-keygen -t ed25519`.

   Dónde: [Mac] cualquier carpeta

   ```bash
   cat ~/.ssh/id_ed25519.pub
   ```

   ```text
   ssh-ed25519 AAAA... usuario@mac
   ```

8. `[VM]` Pegá esa línea al final de `authorized_keys`, en la sesión de `USUARIO_VM`. La clave solo sirve para el usuario en cuyo `~/.ssh` la guardes. Reemplazá `PEGA_ACA_LA_LINEA_ssh-ed25519_...` por la línea del paso anterior.

   Dónde: [VM] cualquier carpeta

   ```bash
   mkdir -p ~/.ssh && chmod 700 ~/.ssh
   echo 'PEGA_ACA_LA_LINEA_ssh-ed25519_...' >> ~/.ssh/authorized_keys
   chmod 600 ~/.ssh/authorized_keys
   ```

9. `[VM]` Verificá que `sudo` no pide contraseña. El script de migración lo necesita: si `sudo` pide contraseña, el script se queda esperando.

   ```bash
   sudo -n true && echo "sudo OK"
   ```

   ```text
   sudo OK
   ```

   Si falla, habilitalo para tu usuario y repetí la verificación:

   ```bash
   echo "$USER ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/$USER
   sudo chmod 440 /etc/sudoers.d/$USER
   ```

   Si ningún usuario tiene `sudo` (por ejemplo, Google Cloud con OS Login), dale a tu cuenta el rol **Compute OS Admin Login** en IAM.

#### 2.2.3 Instalar el daemon en la VM

1. `[VM]` Instalá Git y cloná el repo. Reemplazá `URL_DE_TU_REPO` por la URL de tu repositorio.

   Dónde: [VM] home de `USUARIO_VM`

   ```bash
   sudo apt-get update && sudo apt-get install -y git
   git clone URL_DE_TU_REPO ~/jobnews
   cd ~/jobnews
   ```

2. `[VM]` Corré el instalador como root.

   Dónde: [VM] `~/jobnews`

   ```bash
   sudo deploy/install_cloud.sh
   ```

   ```text
   Done. Next steps:
     1. sudo tailscale up
     2. Edit /etc/jobnews/jobnews.env (SYNC_BIND, SYNC_TOKEN, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, TELEGRAM_*, ...)
     ...
   ```

   El instalador:

   * instala Python 3.12 o superior, `rclone`, Tailscale y las librerías de PDF;
   * crea el usuario de sistema `jobnews` y un swap de 1 GB si la VM tiene poca RAM;
   * copia el código a `/opt/jobnews`, arma el entorno virtual con `pip install -e ".[cloud]"` y registra el servicio `jobnews-daemon`;
   * comprueba que WeasyPrint puede cargar las librerías de PDF (aparece `==> Checking WeasyPrint imports`). Si falla, el script se detiene con `WeasyPrint could not load its system libraries (pango)`: revisá los mensajes de `apt` anteriores y volvé a correrlo;
   * no instala Playwright: la nube nunca abre el navegador de LinkedIn.

   Si la distribución no trae Python 3.12, en Ubuntu agrega el PPA deadsnakes y en Debian 13 usa el Python 3.13 del sistema.

3. `[VM]` Activá Tailscale.

   ```bash
   sudo tailscale up
   ```

   Abrí el enlace que imprime desde tu Mac, iniciá sesión con la misma cuenta que en la Mac y aprobá la VM.

4. `[VM]` Anotá la IP de Tailscale de la VM. Empieza con `100.`. La llamamos `IP_TAILSCALE_DE_LA_VM`. Desde acá, usá esa IP (no la pública) para conectarte desde la Mac.

   ```bash
   tailscale ip -4
   ```

   ```text
   100.x.y.z
   ```

5. `[VM]` Antes de seguir, mandale `/start` a tu bot desde Telegram. Si no, el bot no puede escribirte.

6. `[VM]` Completá los secretos en `/etc/jobnews/jobnews.env`. Este archivo está fuera del repo.

   ```bash
   sudo nano /etc/jobnews/jobnews.env
   ```

   Contenido (reemplazá los valores de ejemplo por los tuyos):

   ```text
   JOBNEWS_ROLE=cloud
   JOBNEWS_DATA_DIR=/var/lib/jobnews
   JOBNEWS_SECRETS_DIR=/etc/jobnews
   JOBNEWS_ENV_FILE=/etc/jobnews/jobnews.env
   SYNC_BIND=IP_TAILSCALE_DE_LA_VM:8765
   SYNC_TOKEN=<SYNC_TOKEN>
   JOBNEWS_BACKUP_REMOTE=gdrive-crypt
   GEMINI_API_KEY=AIza...
   GROQ_API_KEY=gsk_...
   OPENROUTER_API_KEY=sk-or-v1-...
   TELEGRAM_BOT_TOKEN=123456789:AAA...
   TELEGRAM_CHAT_ID=123456789
   ```

   Variables: [JOBNEWS_ROLE](GUIA_CONFIGURACION.md#jobnews_role), [JOBNEWS_DATA_DIR](GUIA_CONFIGURACION.md#jobnews_data_dir), [JOBNEWS_SECRETS_DIR](GUIA_CONFIGURACION.md#jobnews_secrets_dir), [JOBNEWS_ENV_FILE](GUIA_CONFIGURACION.md#jobnews_env_file), [SYNC_BIND](GUIA_CONFIGURACION.md#sync_bind), [SYNC_TOKEN](GUIA_CONFIGURACION.md#sync_token), [JOBNEWS_BACKUP_REMOTE](GUIA_CONFIGURACION.md#jobnews_backup_remote), [GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key), [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token), [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id).

   * Sin `SYNC_BIND` o sin `SYNC_TOKEN`, la API de sincronización queda desactivada y el Worker no puede conectarse.
   * Si falta `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID`, el daemon arranca sin Telegram y lo avisa en el log.
   * Hasta que configures el destino cifrado de backups (ver [6. Mantenimiento](#6-mantenimiento)), el backup diario falla y avisa por Telegram.

7. `[VM]` Verificá los permisos de los archivos secretos.

   ```bash
   sudo ls -ld /etc/jobnews /etc/jobnews/jobnews.env
   ```

   ```text
   drwx------ 2 jobnews jobnews 4096 ... /etc/jobnews
   -rw------- 1 root    root     ... /etc/jobnews/jobnews.env
   ```

   `jobnews.env` es `600` con dueño `root:root`: systemd lo lee como root. La carpeta es del usuario `jobnews` para que el daemon pueda renovar `token.json`. Si los permisos son otros, corregilos:

   ```bash
   sudo chown root:root /etc/jobnews/jobnews.env
   sudo chmod 600 /etc/jobnews/jobnews.env
   ```

   Dónde queda cada cosa en la VM:

   | Ruta | Contenido |
   |---|---|
   | `/opt/jobnews` | Código, `.venv`, `config.yaml`, `cv_master.json`, `fonts/`, `daemon.log` |
   | `/var/lib/jobnews` | Datos: `tracker.db`, `output_applications/`, `backups/` |
   | `/etc/jobnews` | Secretos: `jobnews.env`, `token.json`, `credentials.json` |

   > **Atención:** el servicio corre el código de `/opt/jobnews`, no el de `~/jobnews`. Un `git pull` en tu clone no actualiza el servicio. Para actualizar, seguí [4.2 Actualización Híbrido](#42-híbrido-vm-y-mac).

#### 2.2.4 Migrar los datos y arrancar el servicio

1. `[Mac]` Verificá que el acceso SSH y `sudo` funcionan con la IP de Tailscale. Reemplazá `USUARIO_VM` e `IP_TAILSCALE_DE_LA_VM`.

   Dónde: [Mac] cualquier carpeta

   ```bash
   ssh USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo -n true && echo OK"
   ```

   ```text
   OK
   ```

   Si dice `Permission denied (publickey)`, la clave no está en el `~/.ssh/authorized_keys` de ese usuario: repetí el paso 8 de [2.2.2](#222-crear-la-vm).

2. `[Mac]` Corré el script de migración. Antes de copiar, el script frena el daemon local y el launch agent del Worker, y hace un backup local en `backups/` (carpeta incluida en `.gitignore`, contiene tus datos).

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   deploy/migrate_to_cloud.sh USUARIO_VM@IP_TAILSCALE_DE_LA_VM
   ```

   ```text
   ==> Stopping local daemon
   ==> Local backup
   ==> Copying to USUARIO_VM@IP_TAILSCALE_DE_LA_VM
   ==> Installing on the VM (needs sudo there)
   Done. On the VM: sudo systemctl start jobnews-daemon
   ```

   El script copia:

   | Origen en la Mac | Destino en la VM |
   |---|---|
   | `tracker.db`, `output_applications/` | `/var/lib/jobnews/` |
   | `cv_master.json`, `config.yaml`, `fonts/` | `/opt/jobnews/` |
   | `token.json`, `credentials.json` | `/etc/jobnews/` (modo 600, dueño `jobnews`) |

   Los CV ya generados siguen siendo válidos: las rutas guardadas en la base se resuelven por nombre de archivo dentro de `output_applications/`. Si el script se queda esperando en `[sudo] password for ...`, la VM no tiene `sudo` sin contraseña: Ctrl+C, repetí el paso 9 de [2.2.2](#222-crear-la-vm) y corré el script otra vez (los archivos temporales quedan en `/tmp/jobnews-migrate` y se pueden repetir).

3. `[VM]` Arrancá el servicio y mirá el log.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo systemctl start jobnews-daemon
   journalctl -u jobnews-daemon -f
   ```

   Verificación: en el log no aparece `Running daemon without Telegram` ni errores de permisos de archivos secretos. Salí del log con Ctrl+C.

> **Atención:** no dejes corriendo `--mode daemon` en la Mac mientras la nube esté activa. Los dos procesarían las mismas ofertas y competirían por el bot de Telegram. Comprobalo y paralo así:

4. `[Mac]` Comprobá que no hay un daemon local.

   Dónde: [Mac] cualquier carpeta

   ```bash
   pgrep -fl 'jobnews.*--mode[ =]daemon' || echo "sin daemon local"
   ```

   Verificación: si no hay ninguno, ves `sin daemon local`. Si hay uno, ves una línea que empieza con un número (el PID) y el comando.

5. `[Mac]` Si hay un daemon local, pararlo.

   Dónde: [Mac] cualquier carpeta

   ```bash
   pkill -f 'jobnews.*--mode[ =]daemon' || echo "no estaba corriendo"
   ```

   Si lo habías arrancado en una terminal abierta, también podés pararlo con Ctrl+C en esa terminal.

6. `[Mac]` Volvé a comprobar.

   Dónde: [Mac] cualquier carpeta

   ```bash
   pgrep -fl 'jobnews.*--mode[ =]daemon' || echo "sin daemon local"
   ```

   Verificación: ves `sin daemon local`.

#### 2.2.5 Instalar el Worker en la Mac

El Worker corre un ciclo de 60 segundos: latido a la VM cada 60 s, Apply cada 5 min y enriquecimiento cada 15 min (también apenas arranca). Si no hay ofertas `pending`, no abre el navegador. Al despertar la Mac de la suspensión, retoma en la próxima vuelta.

1. `[Mac]` Iniciá sesión en LinkedIn una vez. Se abre Chromium con un perfil persistente. Cerrá la ventana al terminar para guardar la sesión.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode login
   ```

2. `[Mac]` Apuntá el Worker a la VM. Agregá esta línea a nivel superior de `config.yaml` de la Mac, con la IP de Tailscale real ([sync_url](GUIA_CONFIGURACION.md#sync_url)).

   ```yaml
   sync_url: "http://100.x.y.z:8765"
   ```

   > **Atención:** `SYNC_TOKEN` y `GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY` van como variables de entorno o en el plist. No los pongas en `config.yaml`.

3. `[Mac]` Probá a mano. `--dry-run` hace una sola pasada y no escribe nada. Reemplazá los valores de ejemplo.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   export SYNC_TOKEN="<SYNC_TOKEN>"
   export GEMINI_API_KEY="AIza..."
   export GROQ_API_KEY="gsk_..."
   export OPENROUTER_API_KEY="sk-or-v1-..."
   python -m jobnews --mode worker --role worker --dry-run
   ```

   Verificación: el comando termina sin `Traceback`. Si falta `sync_url` o `SYNC_TOKEN`, termina con un error que lo explica.

4. `[Mac]` Copiá el plist del launch agent.

   Dónde: [Mac] raíz del repo

   ```bash
   cp deploy/com.jobnews.worker.plist ~/Library/LaunchAgents/
   ```

5. `[Mac]` Editá el plist (`open -e ~/Library/LaunchAgents/com.jobnews.worker.plist`). Reemplazá `/Users/YOURUSER` por tu usuario en `ProgramArguments` y en `WorkingDirectory`, de modo que apunten a tu `.venv` y a la raíz del repo. Completá `SYNC_TOKEN` y `GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY`. Dejá también `DYLD_FALLBACK_LIBRARY_PATH` en `/opt/homebrew/lib` (en una Mac Intel, cambialo por `/usr/local/lib`). El launch agent no lee `~/.zshrc`, así que sin esta línea el Worker falla al importar WeasyPrint con `cannot load library 'libgobject-2.0-0'`.

6. `[Mac]` El plist ahora contiene secretos. Dejalo legible solo para vos.

   ```bash
   chmod 600 ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```

7. `[Mac]` Cargá el launch agent. Arranca al iniciar sesión (`RunAtLoad`) y se relanza si se cae (`KeepAlive`).

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```

   En macOS más viejos: `launchctl load ~/Library/LaunchAgents/com.jobnews.worker.plist`.

8. `[Mac]` Verificá que está cargado y mirá el log.

   ```bash
   launchctl list | grep jobnews
   tail -f /tmp/jobnews-worker.log
   ```

   ```text
   -	0	com.jobnews.worker
   ```

   Verificación: aparece `com.jobnews.worker` y el log no muestra errores de conexión. Salí con Ctrl+C.

#### 2.2.6 Verificación final de la instalación Híbrida

1. `[VM]` Telegram: tiene que haber llegado un mensaje "Cloud daemon started (role=cloud)". Enviá `/status` al bot.

   Salida esperada: el reporte de estado incluye la hora de la última sincronización del Worker. Aparece con la hora del primer latido del paso 8 de [2.2.5](#225-instalar-el-worker-en-la-mac). Si todavía está vacía, esperá un minuto y repetí `/status`.

2. `[Mac]` API de sincronización: pedí la lista de postulaciones aprobadas con el token real.

   Dónde: [Mac] cualquier carpeta

   ```bash
   curl -H "Authorization: Bearer <SYNC_TOKEN>" "http://IP_TAILSCALE_DE_LA_VM:8765/applications?status=approved"
   ```

   ```text
   []
   ```

   Salida esperada: una lista JSON, posiblemente vacía. Sin el encabezado `Authorization`, la API responde 401:

   ```bash
   curl -i "http://IP_TAILSCALE_DE_LA_VM:8765/applications?status=approved"
   ```

   ```text
   HTTP/1.1 401 Unauthorized
   ```

3. `[VM]` Prueba de reinicio: confirmá que el servicio arranca solo y que se recupera de una caída. El servicio usa `Restart=always` con `RestartSec=10`.

   Dónde: [VM] cualquier carpeta

   ```bash
   systemctl is-enabled jobnews-daemon
   sudo systemctl kill -s KILL jobnews-daemon
   sleep 15
   systemctl status jobnews-daemon
   ```

   ```text
   enabled
   ...
   Active: active (running) since ...
   ```

   Salida esperada: `enabled`, y después de unos 10 segundos el estado vuelve a `active (running)`. Como el servicio está habilitado, también arranca solo cuando se reinicia la VM.

4. `[Mac]` Confirmá que no hay un daemon local corriendo.

   ```bash
   pgrep -fl 'jobnews.*--mode[ =]daemon' || echo "sin daemon local"
   ```

   ```text
   sin daemon local
   ```

Si algo falla, andá a [7. Problemas frecuentes](#7-problemas-frecuentes). Si todo salió bien, seguí con [3.2 Primera ejecución Híbrido](#32-híbrido).

## 3. Primera ejecución

Hacé la primera ejecución en orden. Cada paso agrega permisos o escribe más cosas que el anterior, así que si algo falla sabés exactamente dónde. Si un paso falla, andá a [7. Problemas frecuentes](#7-problemas-frecuentes): la tabla relaciona cada mensaje de error con su causa y su solución.

### 3.0 Antes de la primera corrida real

#### Alertas de empleo en Gmail

Scout lee las ofertas desde los correos de alerta de tu Gmail. Sin alertas, no encuentra nada.

1. Abrí LinkedIn, Get on Board o Indeed y creá una alerta de empleo para cada rol objetivo: Engineering Manager, IT Manager, Technical Product Manager y Technical Program Manager. Elegí que lleguen por correo a la cuenta de Gmail que autorizaste.

2. Verificá que los correos llegan desde remitentes que Scout reconoce. La consulta que usa está en `config.yaml`, en `agents.scout.gmail_alerts_query`. Por defecto filtra `jobalerts-noreply@linkedin.com`, `jobs-noreply@linkedin.com`, `getonbrd.com`, `indeed.com` y asuntos con "alerta de empleo" o "job alert", de los últimos 2 días.

3. Si querés más fuentes, agregá feeds RSS en `agents.scout.rss_feeds` de `config.yaml`.

#### Editar `cv_master.json` y `config.yaml`

Los dos archivos están en la raíz del repo y no se commitean con tus datos reales. Hacé un backup de cada uno antes de editarlos.

Dónde: [Mac] raíz del repo

```bash
cp cv_master.json cv_master.json.bak
cp config.yaml config.yaml.bak
```

1. Abrí `cv_master.json` (`open -e cv_master.json`). Es la fuente de todos los CV que genera Tailor. Revisá estas secciones y reemplazá los datos de ejemplo por los tuyos:

   * `basics`: nombre, titular, email, teléfono, ubicación, URL de LinkedIn, idiomas y disponibilidad.
   * `experience`, `core_metrics`, `summary_blocks`, `skills_inventory`, `education`, `publications`: tu trayectoria. Tailor solo usa lo que está acá, no inventa datos.
   * `veto_phrases`: frases que no deben aparecer en un CV generado.
   * `preferences`: `target_roles`, `search_languages` y `excluded_industries`.

2. Abrí `config.yaml` (`open -e config.yaml`). Los valores que más importan antes de empezar:

   | Clave | Qué hace | Qué revisar |
   |---|---|---|
   | `timezone` | Zona horaria de todos los horarios | Un nombre IANA, por ejemplo `America/Argentina/Buenos_Aires` |
   | `agents.<agente>.days` y `times` | Cuándo corre cada agente (`HH:MM`) | Que los horarios te sirvan. `tailor` y `prep` se encadenan solos: sus horarios se ignoran |
   | `agents.<agente>.enabled` | `false` apaga el agente | Dejá en `true` los que querés usar |
   | `agents.scout.min_score` | Puntaje mínimo (0 a 100) para seguir con una oferta | Subilo si llegan demasiadas ofertas flojas |
   | `agents.scout.gmail_alerts_query` | Qué correos se leen como alertas | Que incluya los remitentes de tus alertas |
   | `agents.scout.rss_feeds` | Feeds RSS adicionales | Dejá solo los que te interesan |
   | `agents.tailor.max_daily_drafts` | Máximo de borradores por día | Un valor chico al principio |
   | `models.fast` y `models.reasoning` | Modelos de Gemini | Dejá los valores por defecto si no sabés |

   El detalle de cada clave está en [la guía de configuración](GUIA_CONFIGURACION.md).

3. Verificá que los dos archivos son válidos. Si `config.yaml` tiene un error, el programa lo dice al arrancar. Corré la prueba sin escritura:

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

   Salida esperada: el reporte de estado, sin `Traceback` ni errores de validación de configuración.

> **Atención:** en el escenario Híbrido, la VM usa su propia copia de `config.yaml` y `cv_master.json` (en `/opt/jobnews`). Si los editás después de migrar, copialos a la VM como indica [4.2](#42-híbrido-vm-y-mac).

### 3.1 Local

Escenario Local. Dónde: [Mac] raíz del repo, venv activo, con las variables de [2.1.3](#213-variables-de-entorno) definidas.

Resumen de lo que escribe cada comando:

| Paso | Comando | Escribe | No escribe |
|---|---|---|---|
| 1. Prueba | `--mode once --dry-run` | Nada en disco | `tracker.db` real, Gmail, `token.json`, `daemon.log`, mensajes de Telegram |
| 2. Real | `--mode once` | `token.json`, `tracker.db` y su backup, `output_applications/`, `daemon.log` | Nada en LinkedIn |
| 3. LinkedIn | `--mode login` | `playwright_profile/` | `tracker.db`, `token.json` |
| 4. Daemon | `--mode daemon` | `tracker.db`, `output_applications/`, `daemon.log`, mensajes de Telegram | No abre el navegador de LinkedIn salvo cuando Apply lo necesita |

#### Paso 1. Prueba sin escribir nada

1. Corré el modo `once` con `--dry-run`. Trabaja sobre una copia temporal de `tracker.db`.

   ```bash
   python -m jobnews --mode once --dry-run
   ```

   Qué escribe: nada. No modifica la base real, no toca Gmail ni el disco, no manda mensajes de Telegram, no crea `daemon.log` ni `token.json`.

   Salida esperada: el reporte de estado. Las partes que dependen de Google avisan que no hay un token válido: es normal, todavía no autorizaste.

   Para no gastar cuota de Gemini, agregá `--simulate`:

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

#### Paso 2. Primera corrida real: autoriza Google

1. Corré `once` sin `--dry-run`. Abre el navegador una vez para que autorices Gmail y Calendar.

   ```bash
   python -m jobnews --mode once
   ```

   Qué escribe: crea `token.json` en la raíz del repo ([token.json](GUIA_CONFIGURACION.md#tokenjson)), actualiza `tracker.db`, genera archivos en `output_applications/` y escribe `daemon.log`. No envía postulaciones.

   En la primera corrida real, el programa reescribe una vez los hashes de deduplicación de `tracker.db`. Antes crea `tracker.db.bak-v0-<fecha>` al lado de la base. Si el backup falla, aborta y no toca nada.

2. Verificá que se creó el token.

   ```bash
   ls token.json
   ```

   ```text
   token.json
   ```

   Verificación: el comando termina con el reporte de estado y existe `token.json`.

#### Paso 3. Sesión de LinkedIn

1. Abrí Chromium con el perfil persistente.

   ```bash
   python -m jobnews --mode login
   ```

2. Iniciá sesión en LinkedIn (y en Get on Board o Indeed si los usás) y cerrá la ventana para guardar la sesión. No necesita ninguna API key.

   Qué escribe: el perfil del navegador en `playwright_profile/`. No toca `tracker.db` ni `token.json`.

> **Atención:** `playwright_profile/` y `token.json` dan acceso a tus cuentas. No los compartas ni los subas a ningún lado.

#### Paso 4. Encender el modo autónomo

1. Arrancá el daemon. Queda corriendo en la terminal. Para pararlo, Ctrl+C.

   ```bash
   python -m jobnews --mode daemon
   ```

   Qué escribe: según el horario de `config.yaml`, ejecuta Scout, Tailor, Inbox, Prep y Status, y Apply cada 15 minutos. Escribe `tracker.db`, `output_applications/` y `daemon.log`, y manda los mensajes al bot de Telegram.

2. Mirá el log de arranque. No tiene que aparecer `Running daemon without Telegram`. Si aparece, falta `TELEGRAM_BOT_TOKEN` o `TELEGRAM_CHAT_ID`: revisá [2.1.3](#213-variables-de-entorno).

3. Enviá `/status` al bot desde Telegram.

   Verificación: el bot responde con el reporte de estado.

Si seguiste todos los pasos, seguí con [5. Cómo usarlo](#5-cómo-usarlo-de-la-alerta-a-la-entrevista).

### 3.2 Híbrido

Escenario Híbrido. La instalación de [2.2](#22-híbrido) ya dejó el login de LinkedIn y el `token.json` resueltos en la Mac. Antes de la primera ejecución, completá [3.0](#30-antes-de-la-primera-corrida-real) en la Mac y copiá `config.yaml` y `cv_master.json` a la VM (el script `deploy/migrate_to_cloud.sh` lo hace; si editaste después, seguí [4.2](#42-híbrido-vm-y-mac)).

Resumen de lo que escribe cada paso:

| Paso | Dónde | Escribe | No escribe |
|---|---|---|---|
| 1. Servicio | `[VM]` | `tracker.db`, `output_applications/` y `daemon.log` en la VM | Nada en la Mac |
| 2. Telegram | `[VM]` | Un mensaje en tu chat | Nada |
| 3. Worker `--dry-run` | `[Mac]` | Nada | `tracker.db`, archivos, Telegram. Hace una sola pasada |
| 4. Launch agent | `[Mac]` | `/tmp/jobnews-worker.log` y el estado de las ofertas en la VM | Nunca abre `tracker.db` en la Mac |

1. `[VM]` Arrancá el servicio si todavía no está corriendo y mirá el log.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo systemctl start jobnews-daemon
   journalctl -u jobnews-daemon -f
   ```

   Verificación: no aparece `Running daemon without Telegram`. Salí con Ctrl+C.

2. `[Mac]` Revisá Telegram. Tiene que haber llegado el mensaje "Cloud daemon started (role=cloud)". Si no llegó, revisá `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `/etc/jobnews/jobnews.env` y que le mandaste `/start` al bot.

3. `[Mac]` Probá el Worker con `--dry-run`. Hace una sola pasada y no escribe nada.

   Dónde: [Mac] raíz del repo, venv activo, con `SYNC_TOKEN` y `GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY` exportadas y `sync_url` en `config.yaml`

   ```bash
   python -m jobnews --mode worker --role worker --dry-run
   ```

   Verificación: el comando termina sin `Traceback`. Si falta `sync_url` o `SYNC_TOKEN`, termina con un error que lo explica.

4. `[Mac]` Cargá el launch agent (la preparación del plist está en el paso 5 de [2.2.5](#225-instalar-el-worker-en-la-mac)).

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
   launchctl list | grep jobnews
   ```

   ```text
   -	0	com.jobnews.worker
   ```

5. `[Mac]` Enviá `/status` al bot. Verificación: el reporte incluye la hora de la última sincronización del Worker. Si está vacía, esperá un minuto y repetí.

> **Atención:** en el escenario Híbrido no corras `--mode daemon` en la Mac. Solo la VM atiende al bot.

Si seguiste todos los pasos, seguí con [5. Cómo usarlo](#5-cómo-usarlo-de-la-alerta-a-la-entrevista).

## 4. Actualización

Una actualización cambia el código. No modifica estos archivos, que son tuyos:

| Archivo | Local | Híbrido |
|---|---|---|
| `config.yaml` | Intacto | Intacto en la VM (`/opt/jobnews`) y en la Mac |
| `cv_master.json` | Intacto | Intacto en la VM y en la Mac |
| `tracker.db` | Intacto | Intacto (`/var/lib/jobnews`) |
| Secretos (`token.json`, `credentials.json`, `jobnews.env`, plist del Worker) | Intactos | Intactos |

Si una versión nueva trae claves nuevas de `config.yaml`, el cambio aparece en el repo pero tu archivo no se actualiza solo. Compará con `git diff` o con el ejemplo del repo y agregá las claves a mano.

> **Atención:** el cambio de código no alcanza hasta que reiniciás el servicio. En la VM, el servicio corre el código copiado en `/opt/jobnews`, no el de tu clone: un `git pull` solo no lo cambia.

### 4.1 Local

Dónde: [Mac] raíz del repo, venv activo.

1. Parar el daemon. En la terminal donde corre, Ctrl+C. Si no sabés dónde está:

   ```bash
   pkill -f 'jobnews.*--mode[ =]daemon' || echo "no estaba corriendo"
   ```

2. Hacé un backup de `tracker.db`.

   ```bash
   cp tracker.db "tracker.db.pre-update-$(date +%Y%m%d%H%M%S)"
   git rev-parse HEAD
   ```

   El segundo comando imprime la versión actual del código. Anotala: la necesitás para volver atrás.

3. Traé el código nuevo.

   ```bash
   git pull --ff-only
   ```

   Si Git dice que tenés cambios locales que pisaría, no sigas: guardá tus cambios o consultá con quien mantiene el repo.

4. Reinstalá el paquete para traer dependencias nuevas.

   ```bash
   pip install -e .
   ```

5. Arrancá el daemon.

   ```bash
   python -m jobnews --mode daemon
   ```

6. Verificá. Enviá `/status` al bot.

   Verificación: el bot responde con el reporte de estado y en el log de arranque no aparece `Running daemon without Telegram`.

### 4.2 Híbrido (VM y Mac)

Actualizá primero la VM y después la Mac.

#### En la VM

1. `[VM]` Anotá la versión actual para poder volver atrás, y hacé un backup de la base.

   Dónde: [VM] `~/jobnews`

   ```bash
   cd ~/jobnews
   git rev-parse HEAD
   sudo systemctl stop jobnews-daemon
   sudo cp /var/lib/jobnews/tracker.db "/var/lib/jobnews/backups/pre-update-$(date +%Y%m%d%H%M%S).db"
   ```

   El servicio se detiene para que la copia de la base sea consistente. El script del paso siguiente lo vuelve a arrancar.

2. `[VM]` Corré el script de actualización desde tu clone, no desde `/opt/jobnews`. El script hace `git pull --ff-only`, copia `src/`, `pyproject.toml` y `deploy/` a `/opt/jobnews`, actualiza las dependencias y reinicia el servicio.

   ```bash
   sudo deploy/update_cloud.sh
   ```

   ```text
   ==> Pulling latest code
   ==> Copying code to /opt/jobnews
   ==> Updating dependencies
   ==> Restarting service
   Done. Follow logs with: journalctl -u jobnews-daemon -f
   ```

   Si la versión nueva cambió el propio script, hacé primero `git pull` en `~/jobnews` y corré el script después, así usás la versión más nueva.

3. `[VM]` Verificá.

   ```bash
   systemctl status jobnews-daemon
   ```

   ```text
   Active: active (running) since ...
   ```

   Enviá `/status` al bot. Verificación: responde con el reporte.
4. `[VM]` Verificá los proveedores de respaldo (Groq y OpenRouter). Se usan cuando la cuota gratuita de Gemini se agota. Sin ellos, el bot responde "la cuota gratuita de Gemini está agotada" y no genera el CV ni la carta.
   Dónde: [VM] cualquier carpeta
   ```bash
   sudo grep -c "^GROQ_API_KEY=.\|^OPENROUTER_API_KEY=." /etc/jobnews/jobnews.env
   grep -n "providers" -A12 /opt/jobnews/config.yaml
   ```
   Verificación: el primer comando muestra `2` (las dos claves tienen valor) y el segundo muestra el bloque `providers:` con `groq` y `openrouter`.
   Si falta el bloque, el script de actualización no lo agrega, porque no toca `config.yaml`. Agregalo en el `config.yaml` de tu Mac (clave `providers` dentro de `models`, igual que en el del repo) y copialo a la VM con el procedimiento de más abajo. Ese procedimiento también reinicia el servicio, así que no hace falta el comando siguiente.
   Si necesitás una solución rápida, podés editar `/opt/jobnews/config.yaml` en la VM y reiniciar con el comando siguiente. En ese caso, hacé el mismo cambio en el `config.yaml` de la Mac. Si no, la próxima copia desde la Mac borra el bloque.
   ```bash
   sudo systemctl restart jobnews-daemon
   ```
5. `[VM]` Confirmá que los proveedores se cargan. El servicio crea el cliente de Gemini en cada ejecución, no al arrancar, así que el aviso aparece recién cuando pedís documentos. Pedí el CV y la carta de una postulación por Telegram ([5.4.1](#541-generar-el-cv-y-la-carta-a-pedido)) y después corré:
   ```bash
   journalctl -u jobnews-daemon --since "10 min ago" | grep -iE "respaldo|Provider"
   ```
   ```text
   ... Proveedores de respaldo: groq, openrouter.
   ```
   Cuando Gemini no tiene cuota y un proveedor responde, el log muestra además `[Provider-Fallback] Gemini unavailable (quota); answered by groq/...`.
   Si no aparece ninguna línea, revisá que en `/etc/jobnews/jobnews.env` las claves no tengan `export`, comillas ni espacios. El log también se guarda en `/opt/jobnews/daemon.log`.

Si cambiaste `config.yaml` o `cv_master.json` en la Mac, el script no los copia. Copialos a la VM, reemplazando `USUARIO_VM` e `IP_TAILSCALE_DE_LA_VM`:

Dónde: [Mac] raíz del repo

```bash
scp config.yaml cv_master.json USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/
ssh -t USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo install -o jobnews -g jobnews -m 644 /tmp/config.yaml /tmp/cv_master.json /opt/jobnews/ && rm /tmp/config.yaml /tmp/cv_master.json && sudo systemctl restart jobnews-daemon"
```

> **Atención:** la clave `sync_url` de tu `config.yaml` es solo del Worker. En la VM no hace nada, así que no hace falta quitarla.

#### En la Mac (Worker)

1. `[Mac]` Parar el launch agent.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   launchctl bootout gui/$(id -u)/com.jobnews.worker
   ```

2. `[Mac]` Traé el código y reinstalá.

   ```bash
   git rev-parse HEAD
   git pull --ff-only
   pip install -e .
   ```

3. `[Mac]` Cargá el launch agent de nuevo y verificá.

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
   launchctl list | grep jobnews
   tail -f /tmp/jobnews-worker.log
   ```

   Verificación: aparece `com.jobnews.worker` y el log no muestra errores de conexión. Salí con Ctrl+C.

El plist no se modifica con la actualización. Si el repo cambió `deploy/com.jobnews.worker.plist`, compará con tu copia y pasá a mano los cambios, sin pisar `SYNC_TOKEN` ni `GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY`.

### 4.3 Si la actualización falla

Primero leé los logs.

| Dónde | Comando |
|---|---|
| `[VM]` servicio | `journalctl -u jobnews-daemon -n 100 --no-pager` |
| `[VM]` archivo | `sudo tail -n 100 /opt/jobnews/daemon.log` |
| `[Mac]` Worker | `tail -n 100 /tmp/jobnews-worker.log` |
| Local | `tail -n 100 daemon.log` en la raíz del repo |

Las causas más comunes están en [7. Problemas frecuentes](#7-problemas-frecuentes).

Para volver a la versión anterior, usá el hash que anotaste con `git rev-parse HEAD`. Reemplazá `HASH_ANTERIOR`.

1. Local. Parar el daemon y volver al código anterior:

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   git checkout HASH_ANTERIOR
   pip install -e .
   python -m jobnews --mode daemon
   ```

2. Híbrido, VM. El script hace `git pull`, así que no sirve para volver atrás. Volvé el clone al hash anterior y copiá el código a mano:

   Dónde: [VM] `~/jobnews`

   ```bash
   git checkout HASH_ANTERIOR
   sudo rsync -a --delete --exclude '__pycache__' src/ /opt/jobnews/src/
   sudo rsync -a pyproject.toml /opt/jobnews/pyproject.toml
   sudo chown -R jobnews:jobnews /opt/jobnews/src /opt/jobnews/pyproject.toml
   (cd /opt/jobnews && sudo -u jobnews .venv/bin/pip install -q -e ".[cloud]")
   sudo systemctl restart jobnews-daemon
   ```

   Después, para volver a actualizar en el futuro, ejecutá `git checkout main` (o tu rama) en `~/jobnews`.

3. Híbrido, Mac. Repetí el paso 2 de la actualización de la Mac con `git checkout HASH_ANTERIOR` en lugar de `git pull`.

4. Si la base quedó dañada o con datos incorrectos, parar el servicio y restaurá el backup que hiciste antes de actualizar:

   * Local: parar el daemon y `cp tracker.db.pre-update-FECHA tracker.db`.
   * VM: `sudo systemctl stop jobnews-daemon`, después `sudo install -o jobnews -g jobnews -m 600 /var/lib/jobnews/backups/pre-update-FECHA.db /var/lib/jobnews/tracker.db`, y `sudo systemctl start jobnews-daemon`.

   Reemplazá `FECHA` por la del archivo de backup. Los backups cifrados diarios y su restauración están en [6. Mantenimiento](#6-mantenimiento).

## 5. Cómo usarlo: de la alerta a la entrevista

### 5.1 Mapa de estados

Cada postulación avanza por estados. El sistema solo permite las transiciones del grafo de estados: si tocás un botón que no corresponde al estado actual, el bot responde que la transición no está permitida y no cambia nada.

| Estado | Quién lo mueve | Qué hacés vos | Qué ves en Telegram |
|---|---|---|---|
| `found` | Scout (o vos, con alta manual) | Nada | Nada |
| `drafted` | Tailor | `/revisar`, y después Aprobar o Descartar | Tarjeta de borrador |
| `approved` | Vos | Nada, Apply toma la oferta | Nada |
| `ready_to_submit` | Apply | Revisar la captura, `/postular`, y después "OK Final" o "Revisar Manual" | Tarjeta de revisión pre-envío |
| `needs_human` | Apply o vos | Postular a mano y confirmar con `/manual` | Tarjeta de postulación manual |
| `applied` | Vos | Nada | Nada |
| `replied` | Inbox | Nada | Alerta |
| `interview` | Inbox | Nada | Alerta |
| `prep_ready` | Prep | `/entrevistas` | Dossier |

Estados finales: `discarded` (la descartaste), `ignored` (el sistema la ignoró) y `closed_rejected` (rechazo). `offer` es el estado de oferta recibida. Desde `needs_human` solo se puede ir a `discarded` o `applied`.

> **Atención:** el sistema nunca envía una postulación por vos. Apply completa el formulario y se detiene. Vos hacés el envío final.

### 5.2 Paso a paso

1. Recibís una alerta de empleo en Gmail. El correo de alerta tiene que estar en la bandeja que lee Scout ([alertas de empleo en Gmail](#alertas-de-empleo-en-gmail)).
2. Scout lee la alerta y crea la oferta en estado `found`. Tailor la completa y genera el CV y la carta, y la oferta pasa a `drafted`. No hacés nada en este paso.
3. En Telegram, enviá `/revisar`. El bot manda hasta 5 tarjetas de borrador.
4. En cada tarjeta, tocá **Ver CV y Carta** para recibir los archivos y leelos. Después tocá **Aprobar CV** (pasa a `approved`) o **Descartar** (pasa a `discarded` y termina).
5. Apply toma las ofertas `approved`, abre LinkedIn con tu sesión y completa el formulario. Se detiene antes de enviar, guarda una captura y la oferta pasa a `ready_to_submit`. En Híbrido este paso corre en la Mac ([5.5](#55-qué-pasa-si-la-mac-está-apagada-híbrido)).
6. Enviá `/postular`. El bot manda hasta 5 tarjetas de revisión pre-envío con la captura del formulario.
7. En cada tarjeta, tocá **Ver CV y Carta**, abrí la URL y enviá la postulación vos mismo. Después tocá **OK Final — Ya la envié (applied)**. Si no pudiste o querés revisarla en el navegador, tocá **Revisar Manual (needs_human)**.
8. Si una oferta quedó en `needs_human` (Apply no pudo completarla o la pausaste), enviá `/manual`. El bot manda hasta 10 tarjetas. Postulá a mano y tocá **Ya la envié (applied)**, o tocá **Descartar**.
9. Inbox lee las respuestas en tu Gmail. Cuando detecta una respuesta, la oferta pasa a `replied` y te llega una alerta. Si es una invitación a entrevista, pasa a `interview` y también te llega una alerta.
10. Prep prepara un dossier de la entrevista y la oferta pasa a `prep_ready`. Enviá `/entrevistas` para ver hasta 5 dossiers. Inbox también agenda el evento en Google Calendar.

Verificación: después de cada paso, enviá `/status` y comprobá que el contador del estado correspondiente cambió.

### 5.3 Agregar una oferta a mano

Usá esto cuando encontraste una oferta fuera de las alertas. La oferta entra en estado `found` y sigue el mismo flujo desde [5.2](#52-paso-a-paso), paso 2. Si ya existe una oferta igual, el sistema responde con el número y el estado de la existente y no crea nada.

**Desde Telegram, con `/agregar`**

1. Enviá un mensaje con este formato. `Empresa`, `Rol` y `Descripcion` son obligatorios. `URL` y `Color` son opcionales. `Descripcion` va al final: todo lo que sigue hasta el fin del mensaje es la descripción.

   ```text
   /agregar
   Empresa: Acme
   Rol: Engineering Manager
   URL: https://acme.com/jobs/1
   Color: #112233
   Descripcion: texto de la oferta, puede tener varias líneas
   ```

2. Si enviás `/agregar` sin datos, el bot responde con la ayuda del formato. Si falta un campo, responde cuál.

   Verificación: el bot responde `Postulación #N creada (estado found).` Si el daemon tiene a Tailor disponible, el borrador se genera enseguida y después podés usar `/revisar`.

**Desde la terminal, con `--mode add`**

Dónde: raíz del repo, venv activo. En Híbrido, corré el comando en la VM, donde está `tracker.db`. En la Mac con rol `worker` el comando escribe en la VM por la API de sincronización, y Tailor corre en la nube.

1. Corré el comando. `--company`, `--title` y una de `--description` o `--description-file` son obligatorios. `--url` y `--brand-color` son opcionales. `--description-file -` lee la descripción de la entrada estándar. Reemplazá los valores de ejemplo.

   ```bash
   python -m jobnews --mode add --company "Acme" --title "Engineering Manager" \
     --url "https://acme.com/jobs/1" --description-file descripcion.txt
   ```

   Agregá `--tailor-now` si querés generar el borrador en el momento en vez de esperar al próximo ciclo.

   Verificación: el programa informa la postulación creada. Enviá `/revisar` cuando Tailor haya generado el borrador.

**Ver dónde postulaste, con `--mode applied`**

```bash
python -m jobnews --mode applied
```

Imprime fecha, empresa y rol de cada postulación enviada, de la más reciente a la más antigua. La fecha es la de la primera vez que la postulación pasó a `applied`. Solo lee la base de datos local.

**Regenerar el CV y la carta de un borrador, con `--mode regenerate`**

Dónde: raíz del repo, venv activo, en la máquina donde está `tracker.db` (en Híbrido, la VM). Corré el comando con el `--id` de una postulación en `drafted`, `found` o `needs_human`. `--feedback` es opcional (hasta 1000 caracteres) y guía la nueva versión sin poder agregar hechos que no estén en tu CV maestro. Reemplazá los valores de ejemplo.

```bash
python -m jobnews --mode regenerate --id 42 --feedback "Destacá más liderazgo"
```

Verificación: el programa imprime `Application 42 regenerated.` y termina con código 0. Si falla, informa el motivo, termina con código 1 y conserva los documentos anteriores. Enviá `/reintentar 42` para recibir los nuevos archivos por Telegram.

### 5.4 Comandos y botones de Telegram

Solo responde el chat configurado en `TELEGRAM_CHAT_ID`. Los demás chats se ignoran.

| Comando | Qué hace |
|---|---|
| `/status` | Reporte de estado: ofertas por estado y estado del Worker (última sincronización y aviso de 48 h) |
| `/revisar` | Muestra hasta 5 borradores en `drafted` |
| `/postular` | Muestra hasta 5 formularios en `ready_to_submit` esperando tu confirmación |
| `/manual` | Muestra hasta 10 postulaciones en `needs_human` para hacer a mano |
| `/entrevistas` | Muestra hasta 5 dossiers de entrevista en `prep_ready` |
| `/postulaciones` | Lista dónde postulaste: fecha, empresa y rol (las 30 más recientes; la lista completa está en `--mode applied`) |
| `/agregar` | Crea una oferta a mano ([5.3](#53-agregar-una-oferta-a-mano)) |
| `/reintentar <id>` | Pide el CV y la carta de la postulación `<id>`. Si todavía no existen, el bot los genera ([5.4.1](#541-generar-el-cv-y-la-carta-a-pedido)) |
| `/regenerar <id> [comentarios]` | Vuelve a generar el CV y la carta de una postulación en `drafted` y envía los nuevos. Los comentarios opcionales (hasta 1000 caracteres, por ejemplo `/regenerar 42 Destacá más liderazgo`) guían la nueva versión, sin poder agregar hechos que no estén en tu CV maestro. Reemplaza los documentos anteriores; si la generación falla, se conservan |

| Tarjeta | Botón | Qué hace |
|---|---|---|
| Borrador (`/revisar`) | Ver CV y Carta | Envía el CV (PDF) y la carta |
| Borrador (`/revisar`) | Aprobar CV (-> approved) | Pasa a `approved` |
| Borrador (`/revisar`) | Descartar | Pasa a `discarded` |
| Pre-envío (`/postular`) | Ver CV y Carta | Envía el CV y la carta |
| Pre-envío (`/postular`) | OK Final — Ya la envié (applied) | Pasa a `applied` |
| Pre-envío (`/postular`) | Revisar Manual (needs_human) | Pasa a `needs_human` |
| Manual (`/manual`) | Ver CV y Carta | Envía el CV y la carta |
| Manual (`/manual`) | Ya la envié (applied) | Pasa a `applied` |
| Manual (`/manual`) | Descartar | Pasa a `discarded` |

#### 5.4.1 Generar el CV y la carta a pedido

Si Tailor nunca generó los documentos de una postulación (por ejemplo, falló y quedó en `needs_human`), el bot los genera cuando los pedís. Hay dos formas de pedirlos, y las dos hacen lo mismo:

- Tocar **Ver CV y Carta** en una tarjeta.
- Enviar `/reintentar <id>`, donde `<id>` es el número de la postulación (el `#N` de las tarjetas). Ejemplo: `/reintentar 42`. Si enviás el comando sin número o con un valor que no es un número, el bot responde con el uso correcto.

Procedimiento:

1. Enviá `/reintentar 42` o tocá **Ver CV y Carta**.
2. El bot responde a tu mensaje con un aviso de progreso: "Generando el CV y la carta de la postulación #42. Puede tardar varios minutos; te aviso acá cuando estén listos." Si Tailor está ocupado con otra generación, el aviso dice que tu pedido quedó en cola.
3. Esperá. No hace falta que mandes nada más. La generación corre en segundo plano y el bot sigue atendiendo otros comandos.
4. Cuando termina, el bot envía el CV (PDF) y la carta como respuestas a tu mensaje, y la postulación pasa a `drafted`.

Verificación: enviá `/status` y comprobá que el contador de `drafted` subió en uno.

Si los documentos ya existen, el bot los envía sin generar nada. Todas las respuestas del bot quedan enlazadas al mensaje que usaste para pedirlos.

La generación a pedido solo se hace para postulaciones en `found` o `needs_human`. En cualquier otro estado el bot no genera nada y no toca los documentos guardados.

**Tiempo de espera tras un fallo (cooldown).** Si una generación falla, el bot no deja repetirla para la misma postulación hasta que pasen 600 segundos (10 minutos). El valor se cambia con `generation_cooldown_seconds` en `config.yaml` ([guía de configuración](GUIA_CONFIGURACION.md)). Dentro de ese plazo, el bot responde: "La última generación de la postulación #42 falló. Volvé a intentarlo en N min." La espera corre por postulación: no afecta a las demás. Cuando una generación termina bien, la espera se borra. El plazo se reinicia si reiniciás el daemon.

Mensajes del bot cuando algo no sale:

| Mensaje | Qué significa | Qué hacer |
|---|---|---|
| No encontré la postulación #N. | No existe una postulación con ese número | Revisá el número en la tarjeta |
| El estado actual de la postulación #N (estado) no permite generar el CV y la carta. | La postulación ya pasó la etapa de borrador (por ejemplo, `applied`) | Nada: los documentos guardados no se modifican |
| Ya hay una generación en curso para la postulación #N. Esperá a que termine. | Pediste la misma postulación mientras se genera | Esperá el aviso final |
| La última generación de la postulación #N falló. Volvé a intentarlo en N min. | Cooldown activo después de un fallo | Esperá los minutos indicados y repetí |
| No se generaron el CV y la carta de la postulación #N: la cuota gratuita de Gemini está agotada. Probá de nuevo más tarde. | Se agotó la cuota de todos los modelos de Gemini | Esperá a que se renueve la cuota y reintentá |
| No se generaron el CV y la carta de la postulación #N: el texto generado fue rechazado por contener frases vetadas: (lista) | El texto generado incluye frases vetadas | Reintentá después del cooldown. Si se repite, armá los documentos a mano |
| No se generaron el CV y la carta de la postulación #N. Motivo: (detalle) | Ningún modelo devolvió un resultado válido | Leé el motivo y reintentá después del cooldown |
| No se generaron el CV y la carta de la postulación #N: ocurrió un error interno. Revisá los logs del daemon. | Error inesperado | Revisá `daemon.log` o `journalctl -u jobnews-daemon` ([7. Problemas frecuentes](#7-problemas-frecuentes)) |
| La generación de documentos no está disponible en este proceso. | El proceso del bot no tiene conectado a Tailor | Usá el daemon completo (`--mode daemon`) |
| El CV #N todavía no fue generado. | El PDF del CV no existe todavía | Pedí la generación con `/reintentar N` |

### 5.5 Qué pasa si la Mac está apagada (Híbrido)

Aplica solo al escenario Híbrido. En Local, todo corre en la Mac: si está apagada, no corre nada.

| Paso | Dónde corre | Mac apagada |
|---|---|---|
| Scout, Tailor, Inbox, Prep, Status y el bot de Telegram | VM | Siguen funcionando |
| `/revisar`, aprobar, `/manual`, `/entrevistas`, `/agregar` | VM | Siguen funcionando |
| Enriquecimiento de ofertas (datos extra de la oferta) | Mac (Worker) | Se detiene |
| Apply (completar el formulario) | Mac (Worker) | Se detiene: las ofertas quedan en `approved` |
| Login de LinkedIn | Mac | No se puede renovar |

Qué esperar:

1. Una oferta con enriquecimiento `pending` espera al Worker. Cuando pasan las horas de `enrichment_timeout_hours` de `config.yaml` (24 por defecto), Tailor la procesa igual, sin los datos extra.
2. Las ofertas `approved` esperan en la cola. Cuando la Mac vuelve a encender, el Worker retoma en la próxima vuelta (hasta 60 segundos) y Apply las procesa en su siguiente pasada.
3. Si pasan más de 48 horas sin que el Worker sincronice y hay ofertas `approved` esperando, `/status` muestra un aviso de ATENCIÓN. Encendé la Mac y revisá el Worker.

### 5.6 Cómo comprobar que el sistema funciona

Hacé estas comprobaciones en orden. Si una falla, andá a [7. Problemas frecuentes](#7-problemas-frecuentes).

1. Enviá `/status` al bot. Tiene que responder con el reporte de estado. En Híbrido, el reporte incluye la última sincronización del Worker. Si el bot no responde, el daemon no está corriendo.
2. Mirá el log.

   | Escenario | Comando |
   |---|---|
   | Local | `tail -n 100 daemon.log` en la raíz del repo |
   | Híbrido `[VM]` | `journalctl -u jobnews-daemon -n 100 --no-pager` |
   | Híbrido `[Mac]` Worker | `tail -n 100 /tmp/jobnews-worker.log` |

3. Comprobá que el proceso corre.

   | Escenario | Comando | Resultado esperado |
   |---|---|---|
   | Local | Mirá la terminal donde corre `--mode daemon` | El proceso sigue activo y sin errores |
   | Híbrido `[VM]` | `systemctl status jobnews-daemon` | `active (running)` |
   | Híbrido `[Mac]` | `launchctl list \| grep jobnews` | Aparece `com.jobnews.worker` |

> **Atención:** los avisos del log y de `/status` nunca deberían mostrar claves. Si ves una, rotala con la [guía de configuración](GUIA_CONFIGURACION.md).

## 6. Mantenimiento

Esta sección reúne lo que hacés de vez en cuando: backups y restauración, volver a Google, volver de Híbrido a Local, y controlar límites y costos. Las actualizaciones de código están en [4. Actualización](#4-actualización).

> **Atención:** restaurar una base y cerrar la nube reemplazan o borran datos. Antes de cada paso destructivo de esta sección hay un paso de backup. No lo saltees.

### 6.1 Backups

Qué se respalda y qué no:

| Qué | Se respalda con `--mode backup` | Cómo protegerlo |
|---|---|---|
| `tracker.db` (ofertas, estados, historial) | Sí. Copia consistente, comprimida como `tracker-AAAAMMDDTHHMMSSZ.db.gz` | Backup diario (Híbrido) o a mano (Local) |
| `output_applications/` (CV, cartas, dossiers, capturas) | No | Copiar la carpeta aparte (ver [6.1.5](#615-copiar-output_applications)) |
| `config.yaml`, `cv_master.json` | No. Están en la raíz del repo (Local) o en `/opt/jobnews` (VM) | Copiarlos a un lugar seguro después de editarlos |
| Secretos (`token.json`, `credentials.json`, `jobnews.env`) | No | Gestor de contraseñas. Nunca en el repo ni en la nube sin cifrar |

#### 6.1.1 Backup diario en la nube (Híbrido)

El daemon de la VM hace un backup consistente de `tracker.db` todos los días a las 03:30, lo comprime, lo sube cifrado a un destino fuera de la VM y conserva los últimos `backup_keep` (14 por defecto, en [config.yaml](GUIA_CONFIGURACION.md#4-configyaml)). Si falla, lo registra en el log y te avisa por Telegram con un mensaje que empieza con `BACKUP FALLIDO:`.

Los backups contienen datos personales, así que se cifran con `rclone crypt` antes de subir. Un backup que queda solo en el disco de la VM no cuenta: sin el destino remoto, el backup local se crea, pero la tarea falla y avisa.

#### 6.1.2 Configurar `rclone` con cifrado (Híbrido, una sola vez)

La configuración de `rclone` la usa el usuario de sistema `jobnews`, así que todo se hace como ese usuario. La variable [JOBNEWS_BACKUP_REMOTE](GUIA_CONFIGURACION.md#jobnews_backup_remote) ya está en `jobnews.env` desde [2.2.3](#223-instalar-el-daemon-en-la-vm). Cuenta necesaria: Google Drive ([Cuentas necesarias](GUIA_CONFIGURACION.md#1-cuentas-necesarias)).

1. `[Mac]` Instalá `rclone`. Lo necesitás para autorizar Google Drive con navegador.

   Dónde: [Mac] cualquier carpeta

   ```bash
   brew install rclone
   ```

2. `[VM]` Abrí el asistente de configuración como el usuario `jobnews`.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo -u jobnews -H rclone config
   ```

3. `[VM]` Creá el primer remoto, el de Google Drive. En el asistente elegí `n` (nuevo), nombre `gdrive`, tipo `drive`. Dejá vacíos el Client ID y el Client Secret. Elegí el alcance `drive.file`, que da acceso solo a los archivos que crea `rclone`.

4. `[VM]` Cuando el asistente pregunte por la configuración automática, respondé `n` (la VM no tiene navegador). El asistente muestra un comando `rclone authorize "drive" ...`.

5. `[Mac]` Corré ese comando en tu Mac, autorizá en el navegador y copiá el resultado.

   Dónde: [Mac] cualquier carpeta

   ```bash
   rclone authorize "drive" "TOKEN_QUE_MUESTRA_EL_ASISTENTE"
   ```

6. `[VM]` Pegá el resultado en el asistente de la VM.

7. `[VM]` Creá el segundo remoto, el cifrado. Elegí `n`, nombre `gdrive-crypt`, tipo `crypt`, `remote` igual a `gdrive:jobnews-crypt`. Cifrá los nombres de archivo con `standard`. Dejá que el asistente genere la contraseña y la sal (`password2`).

8. Guardá la contraseña y la sal en tu gestor de contraseñas.

   > **Atención:** sin la contraseña y la sal no se pueden leer los backups. La salida de `rclone config show gdrive-crypt` también es un Secreto: no la pegues en chats ni capturas.

9. `[VM]` Verificá que el remoto cifrado responde.

   ```bash
   sudo -u jobnews -H rclone lsd gdrive-crypt:
   ```

   Verificación: el comando termina sin error. Si no hay carpetas todavía, no muestra nada.

Los backups quedan en `jobnews-backups/` dentro del remoto. Los nombres tienen la forma `tracker-AAAAMMDDTHHMMSSZ.db.gz`.

#### 6.1.3 Probar un backup a mano (Híbrido)

El usuario `jobnews` no puede leer `/etc/jobnews/jobnews.env` (solo systemd lo lee). Por eso las variables se pasan a mano.

1. `[VM]` Corré el backup.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt \
     /opt/jobnews/.venv/bin/python -m jobnews --mode backup
   ```

   ```text
   Backup written: /var/lib/jobnews/backups/tracker-AAAAMMDDTHHMMSSZ.db.gz
   ```

2. `[VM]` Verificá que subió.

   ```bash
   sudo -u jobnews -H rclone lsf gdrive-crypt:jobnews-backups/
   ```

   ```text
   tracker-AAAAMMDDTHHMMSSZ.db.gz
   ```

   Verificación: el archivo nuevo aparece en la lista.

#### 6.1.4 Restaurar un backup (Híbrido)

> **Atención:** restaurar reemplaza la base actual. Antes de empezar, hacé un backup fresco con [6.1.3](#613-probar-un-backup-a-mano-híbrido) para poder volver atrás. Si el backup elegido está dañado, la base actual queda intacta.

1. `[VM]` Hacé el backup fresco de [6.1.3](#613-probar-un-backup-a-mano-híbrido) si todavía no lo hiciste.

2. `[VM]` Elegí el backup y bajalo a la VM. Reemplazá `tracker-AAAAMMDDTHHMMSSZ.db.gz` por el nombre de la lista.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo -u jobnews -H rclone lsf gdrive-crypt:jobnews-backups/
   sudo -u jobnews -H rclone copyto gdrive-crypt:jobnews-backups/tracker-AAAAMMDDTHHMMSSZ.db.gz /var/lib/jobnews/backups/restore.db.gz
   ```

   Si te sirve el backup local más reciente, ya está en `/var/lib/jobnews/backups/` y podés usarlo directamente en el paso 4.

3. `[VM]` Frená el daemon. El restore se niega a correr mientras está activo.

   ```bash
   sudo systemctl stop jobnews-daemon
   ```

4. `[VM]` Restaurá.

   ```bash
   sudo -u jobnews env JOBNEWS_DATA_DIR=/var/lib/jobnews /opt/jobnews/.venv/bin/python -m jobnews --mode restore --file /var/lib/jobnews/backups/restore.db.gz
   ```

   El comando descomprime a un archivo temporal, corre una verificación de integridad y recién entonces reemplaza `tracker.db` de un solo paso. Descarta los archivos `-wal` y `-shm` viejos. En el log aparece `Restored ... into ...`.

5. `[VM]` Arrancá de nuevo el daemon.

   ```bash
   sudo systemctl start jobnews-daemon
   ```

6. Enviá `/status` al bot.

   Verificación: el reporte muestra los contadores de la base restaurada.

#### 6.1.5 Copiar `output_applications/`

La carpeta `output_applications/` no forma parte del backup de la base. Si perdés la VM, regenerá los CV o recuperalos de tu Mac (el Worker conserva una copia local de lo que descargó). Para más protección, copiala a tu Mac de vez en cuando.

1. `[Mac]` Copiá la carpeta de la VM. Reemplazá `USUARIO_VM` e `IP_TAILSCALE_DE_LA_VM`.

   Dónde: [Mac] raíz del repo

   ```bash
   scp -r USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/var/lib/jobnews/output_applications/. ./output_applications-copia/
   ```

   Si el usuario no puede leer `/var/lib/jobnews` (la carpeta es del usuario `jobnews`), copiá primero con `sudo` a `/tmp` como en [6.3](#63-volver-a-local-desde-híbrido).

#### 6.1.6 Backup y restauración en Local

En Local no hay backup diario automático. Hacelo a mano antes de cualquier cambio grande y copiá el resultado a otro disco o a un servicio cifrado.

1. Parar el daemon (Ctrl+C en su terminal). Así la copia queda consistente.

2. Corré el backup.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode backup
   ```

   Si no definiste `JOBNEWS_BACKUP_REMOTE` (en Local normalmente no), el comando crea el backup local en `backups/` y termina con código 1 y este mensaje: `Local backup created at ... but JOBNEWS_BACKUP_REMOTE is not set; nothing uploaded off-box`. El archivo `backups/tracker-AAAAMMDDTHHMMSSZ.db.gz` existe igual. Es el comportamiento esperado: avisa que la copia sigue en el mismo disco.

3. Copiá `backups/tracker-AAAAMMDDTHHMMSSZ.db.gz` fuera de la Mac (disco externo o carpeta cifrada). La carpeta `backups/` está en `.gitignore`: nunca la commitees.

4. Para restaurar, parar el daemon y corré el restore con el archivo elegido. Antes, copiá la base actual por si querés volver atrás.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   cp tracker.db "tracker.db.pre-restore-$(date +%Y%m%d%H%M%S)"
   python -m jobnews --mode restore --file backups/tracker-AAAAMMDDTHHMMSSZ.db.gz
   ```

   Verificación: el comando termina con código 0 (`echo $?` muestra `0`). Arrancá el daemon y enviá `/status`.

### 6.2 Re-autorizar Google (`token.json`)

Si Google revoca el acceso, el daemon avisa por Telegram: `Autorización de Google vencida o revocada: Gmail y Calendar quedan pausados. Re-autorizá en la Mac y copiá el nuevo token.json al servidor.` Mientras el token es válido, el daemon lo renueva solo.

1. `[Mac]` Borrá el `token.json` viejo y autorizá de nuevo ([token.json](GUIA_CONFIGURACION.md#tokenjson)). Se abre el navegador.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   rm token.json
   python -m jobnews --mode once
   ```

   Verificación: existe `token.json` en la raíz del repo.

2. Local: no hay más pasos. Reiniciá el daemon.

3. Híbrido: `[Mac]` copiá el archivo a la VM. Reemplazá `USUARIO_VM` e `IP_TAILSCALE_DE_LA_VM`.

   ```bash
   scp token.json USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/token.json
   ssh -t USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo install -o jobnews -g jobnews -m 600 /tmp/token.json /etc/jobnews/token.json && rm /tmp/token.json"
   ```

   No hace falta reiniciar: el daemon retoma Gmail y Calendar cuando cambia la fecha de modificación de `token.json`.

### 6.3 Volver a Local desde Híbrido

Podés dejar la nube cuando quieras. El rol `standalone` es el comportamiento de siempre.

> **Atención:** este procedimiento apaga la VM y, al final, borra datos en la nube. Hacé el backup del paso 2 y verificá que la base llegó a tu Mac (paso 4) antes de borrar nada (paso 10). Si querés conservar los backups cifrados, guardá antes la contraseña y la sal de `rclone crypt`.

1. `[Mac]` Frená el Worker y quitá el launch agent.

   Dónde: [Mac] cualquier carpeta

   ```bash
   launchctl bootout gui/$(id -u)/com.jobnews.worker
   rm ~/Library/LaunchAgents/com.jobnews.worker.plist
   ```

2. `[VM]` Hacé un backup fresco y frená el daemon.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt \
     /opt/jobnews/.venv/bin/python -m jobnews --mode backup
   sudo systemctl stop jobnews-daemon
   sudo systemctl disable jobnews-daemon
   ```

3. `[Mac]` Copiá la `tracker.db` vieja de tu Mac por si querés comparar.

   Dónde: [Mac] raíz del repo

   ```bash
   cp tracker.db "tracker.db.pre-vuelta-$(date +%Y%m%d%H%M%S)"
   ```

   Si dice `No such file or directory`, no tenés una base local y no hay nada que copiar.

4. `[Mac]` Traé los datos de la VM. Reemplazá `USUARIO_VM` e `IP_TAILSCALE_DE_LA_VM`.

   ```bash
   ssh -t USUARIO_VM@IP_TAILSCALE_DE_LA_VM "sudo cp /var/lib/jobnews/tracker.db /tmp/tracker.db && sudo cp /etc/jobnews/token.json /tmp/token.json && sudo chmod 644 /tmp/tracker.db /tmp/token.json"
   scp USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/tracker.db ./tracker.db
   scp USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/tmp/token.json ./token.json
   scp -r USUARIO_VM@IP_TAILSCALE_DE_LA_VM:/var/lib/jobnews/output_applications/. ./output_applications/
   ssh USUARIO_VM@IP_TAILSCALE_DE_LA_VM "rm /tmp/tracker.db /tmp/token.json"
   chmod 600 token.json
   ```

   Alternativa: bajá el `.db.gz` del backup cifrado como en [6.1.4](#614-restaurar-un-backup-híbrido) y usá `python -m jobnews --mode restore --file ARCHIVO.db.gz` en la Mac.

5. `[Mac]` Verificá que la base llegó.

   ```bash
   ls -l tracker.db token.json
   ```

   ```text
   -rw-r--r--  1 usuario  staff  ...  tracker.db
   -rw-------  1 usuario  staff  ...  token.json
   ```

6. `[Mac]` Sacá la configuración de la nube. Borrá la línea `sync_url` de `config.yaml` ([sync_url](GUIA_CONFIGURACION.md#sync_url)). Asegurate de que [JOBNEWS_ROLE](GUIA_CONFIGURACION.md#jobnews_role), [JOBNEWS_DATA_DIR](GUIA_CONFIGURACION.md#jobnews_data_dir) y [JOBNEWS_SECRETS_DIR](GUIA_CONFIGURACION.md#jobnews_secrets_dir) no estén definidas, ni en la terminal ni en `~/.zshrc`.

   ```bash
   env | grep -E '^JOBNEWS_' || echo "ninguna definida"
   ```

   ```text
   ninguna definida
   ```

   Sin rol configurado, el sistema corre como `standalone`.

7. `[Mac]` Confirmá que la VM está frenada, para no tener dos consumidores del bot de Telegram. Si seguiste el paso 2, el servicio ya está parado y deshabilitado.

8. `[Mac]` Arrancá como siempre, desde la raíz del repo con el venv activo.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode daemon
   ```

   Con esto, Scout enriquece y puntúa en la misma corrida y Apply corre local. Enviá `/status` al bot.

   Las ofertas que quedaron `pending` esperan `enrichment_timeout_hours` (24 h por defecto) y después Tailor las procesa. Si no querés esperar, bajá ese valor en `config.yaml`.

9. Rotá los secretos que estuvieron en la VM ([TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#rotar-telegram_bot_token) y [GEMINI_API_KEY](GUIA_CONFIGURACION.md#rotar-gemini_api_key)). Si vas a generar un `token.json` nuevo, revocá antes el acceso de la app en <https://myaccount.google.com/permissions>.

10. Cerrá la nube para no dejar nada corriendo. Hacelo solo cuando la Mac ya corre bien con los datos traídos.

    * En la consola del proveedor, borrá la instancia y sus volúmenes.
    * En el panel de administración de Tailscale, quitá la VM con **Remove**.
    * Revocá o borrá la carpeta `jobnews-backups/` de Google Drive cuando ya no la necesites.

### 6.4 Límites gratuitos y costos (Híbrido)

> **Atención:** los límites gratuitos cambian. Verificalos antes de crear la VM y cada tanto después:
>
> * Oracle: <https://www.oracle.com/cloud/free/> y su FAQ de Always Free.
> * Google Cloud: <https://cloud.google.com/free/docs/free-cloud-features>.
> * Tailscale: <https://tailscale.com/pricing>.
> * Google Drive: <https://one.google.com/about/plans> (15 GB compartidos con Gmail y Fotos).
> * Gemini: <https://ai.google.dev/pricing>.

| Recurso | Límite gratuito de referencia | Cómo no excederlo |
|---|---|---|
| Oracle Always Free, cómputo | Instancias AMD micro (1 GB de RAM) y un cupo de núcleos y RAM Arm que según fuentes públicas se redujo en 2026 a 2 OCPU y 12 GB (verificalo) | Creá una sola instancia con una forma marcada *Always Free eligible*. No cambies a formas que no lo sean |
| Oracle, almacenamiento | Cupo total de volúmenes de bloque y de arranque, del orden de 200 GB | Dejá el disco de arranque por defecto. No crees volúmenes extra |
| Oracle, cuenta inactiva | Oracle puede considerar abandonadas las cuentas sin uso por 30 días o más, y puede reclamar instancias muy ociosas | Un daemon que corre a diario cuenta como uso. Revisá la política vigente. Pasar la cuenta a pago por uso (*Pay As You Go*) mantiene gratis los recursos Always Free y sigue protegida por la alerta de gasto |
| Google Cloud `e2-micro` | Una instancia por mes en regiones elegibles de EE. UU., 30 GB de disco estándar y unos pocos GB de tráfico saliente | Una sola instancia, región elegible, disco estándar (no SSD ni balanceado), sin IP estática sobrante y sin *snapshots* que excedan el cupo |
| Tailscale Personal | Gratis para uso personal, con tope de dispositivos y usuarios | Solo tu Mac, la VM y, opcionalmente, tu celular |
| Google Drive (backups) | 15 GB compartidos entre Drive, Gmail y Fotos | Cada backup pesa pocos MB comprimido y `backup_keep: 14` lo mantiene chico. Revisá el espacio cada tanto |
| Gemini, nivel gratuito | Cuota diaria y por minuto que varía según el modelo | Ante un error de cuota el sistema salta el trabajo afectado, lo registra y reintenta en la próxima corrida. Después de 3 corridas programadas seguidas con error de cuota, te avisa por Telegram. Si pasa seguido, espaciá los horarios o bajá `max_daily_drafts` en `config.yaml` ([claves de cada agente](GUIA_CONFIGURACION.md#4-configyaml)) |
| Swap y disco de la VM | Parte del disco gratuito | El swap de 1 GB del instalador sale del mismo disco. `daemon.log` rota con un máximo de 10 MB por archivo y 4 archivos |

Hábitos para mantenerte en 0 USD:

1. Revisá la consola de facturación del proveedor la primera semana y después una vez al mes.
2. No crees recursos de prueba que después olvides (instancias extra, IPs reservadas, volúmenes, *snapshots*).
3. Si el proveedor da créditos de prueba que caducan, anotá cuándo terminan.
4. Mantené `cost_ceiling_usd: 0` en `config.yaml` mientras uses solo lo gratuito.
5. Dejá activa la alerta de facturación que creaste en [2.2.2](#222-crear-la-vm). Las alertas avisan, no frenan el gasto.

Costo mensual esperado:

| Recurso | Costo mensual |
|---|---|
| VM Oracle Always Free (o Google Cloud `e2-micro`) | 0 USD, sujeto a los términos vigentes del proveedor |
| Tailscale Personal | 0 USD |
| `rclone` hacia Google Drive (cupo gratuito) | 0 USD |
| Gemini, nivel gratuito | 0 USD dentro de la cuota |
| Total | 0 USD |

En Local solo usás Gemini y Google (Gmail, Calendar): el costo es 0 USD dentro del nivel gratuito.

### 6.5 Referencia rápida

| Tarea | Comando | Dónde |
|---|---|---|
| Estado del daemon | `systemctl status jobnews-daemon` | `[VM]` |
| Logs en vivo | `journalctl -u jobnews-daemon -f` | `[VM]` |
| Reiniciar | `sudo systemctl restart jobnews-daemon` | `[VM]` |
| Actualizar código | `cd ~/jobnews && git pull && sudo deploy/update_cloud.sh` | `[VM]` |
| Worker en vivo | `tail -f /tmp/jobnews-worker.log` | `[Mac]` |
| Frenar el Worker | `launchctl bootout gui/$(id -u)/com.jobnews.worker` | `[Mac]` |
| Iniciar el Worker | `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist` | `[Mac]` |
| Login de LinkedIn | `python -m jobnews --mode login` | `[Mac]`, raíz del repo, venv activo |
| Backup a mano | [6.1.3](#613-probar-un-backup-a-mano-híbrido) (Híbrido) o [6.1.6](#616-backup-y-restauración-en-local) (Local) | |
| Restaurar | [6.1.4](#614-restaurar-un-backup-híbrido) (Híbrido) o [6.1.6](#616-backup-y-restauración-en-local) (Local) | |
| Reiniciar desde cero (base limpia) | [6.7](#67-reiniciar-desde-cero-base-limpia) | |

> **Atención:** estos archivos dan acceso a tus cuentas y datos. No los compartas ni los subas a ningún repositorio: `credentials.json`, `token.json`, `jobnews.env`, el plist del Worker con `SYNC_TOKEN`, `playwright_profile/` y la configuración de `rclone`. La lista completa está en [archivos que nunca se commitean](GUIA_CONFIGURACION.md#5-archivos-que-nunca-se-commitean).

### 6.6 Referencia de modos y flags

Dónde: raíz del repo, venv activo. El punto de entrada es `python -m jobnews`.

| Modo (`--mode`) | Qué hace |
|---|---|
| `once` | Corre todos los agentes una vez, en orden: Scout, Tailor, Apply, Inbox, Prep y Status. Imprime el reporte de estado al final |
| `daemon` | Queda corriendo con el scheduler y el bot de Telegram |
| `demo` | Corre el pipeline completo una vez con 2 ofertas de ejemplo. Es el modo por defecto si no pasás `--mode` |
| `backtest` | Lee alertas históricas de Gmail, las puntúa y muestra una tabla (empresa, puesto, score, decisión). Es de solo lectura sobre `tracker.db`. Requiere `backtest_gmail_query` bajo `agents.scout` en `config.yaml`. Guarda un reporte Markdown en `output_applications/`, salvo con `--dry-run` |
| `login` | Abre el navegador para iniciar sesión en LinkedIn ([3.1, paso 3](#paso-3-sesión-de-linkedin)) |
| `add` | Carga a mano una oferta en estado `found` ([5.3](#53-agregar-una-oferta-a-mano)) |
| `worker` | Híbrido, en la Mac: enriquecimiento, Apply y latido hacia la VM ([2.2.5](#225-instalar-el-worker-en-la-mac)) |
| `backup` | Híbrido, en la VM: genera un backup cifrado ([6.1.3](#613-probar-un-backup-a-mano-híbrido)) |
| `restore` | Restaura un backup con `--file` ([6.1.4](#614-restaurar-un-backup-híbrido)) |

| Flag | Qué hace |
|---|---|
| `--dry-run` | Corre la lógica sin escribir en la base, Gmail ni el disco |
| `--simulate` | Usa el cerebro de prueba en lugar de llamar a Gemini. No hace falta `GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY` |
| `--reset-db` | Borra y recrea el esquema de `tracker.db`. Pide confirmación (`y` o `yes`). Con otra respuesta aborta sin tocar nada. **Borra todos los datos.** Si confirmás, sigue con el modo elegido |
| `--config RUTA` | Usa otro `config.yaml` |
| `--role {standalone,cloud,worker}` | Fija el rol. Tiene prioridad sobre `JOBNEWS_ROLE` y sobre la clave `role` de `config.yaml` |
| `--file RUTA` | Solo `restore`: archivo `.db.gz` a restaurar |
| `--max-emails N` | Solo `backtest`: máximo de mails de alertas a leer (por defecto 25) |
| `--enrich-top N` | Solo `backtest`: lee con Playwright la descripción web completa de las N mejores ofertas y las vuelve a puntuar (por defecto 0, desactivado) |
| `--company`, `--title` | Solo `add`: empresa y puesto (obligatorios) |
| `--description TEXTO` o `--description-file RUTA` | Solo `add`: descripción en línea o desde un archivo (`-` lee la entrada estándar). Se exige exactamente uno de los dos |
| `--url URL` | Solo `add`: URL `http` o `https` (opcional) |
| `--brand-color HEX` | Solo `add`: color de marca, por ejemplo `#112233` (opcional) |
| `--tailor-now` | Solo `add`: corre Tailor apenas se crea la oferta |

Ejemplos:

```bash
python -m jobnews --mode backtest --max-emails 40 --enrich-top 5
python -m jobnews --mode demo --simulate
python -m jobnews --mode once --simulate --dry-run
```

Si corrés los comandos desde otra carpeta, `python -m jobnews` funciona, pero `daemon.log` queda en la carpeta actual y un `--config` relativo puede crear un `config.yaml` nuevo. Por eso conviene correr siempre desde la raíz del repo. El detalle está en la [Guía del desarrollador](GUIA_DESARROLLADOR.md#desde-qué-carpeta-se-ejecutan-los-comandos).

### 6.7 Reiniciar desde cero (base limpia)

Usalo cuando querés que Scout vuelva a empezar sin ofertas, historial ni memoria de correos leídos: pruebas que quedaron en la base, cambio de roles objetivo, o un `config.yaml` nuevo.

> **Atención:** este procedimiento descarta todas las ofertas, el historial de estados y la lista de correos ya procesados. No toca `config.yaml`, `cv_master.json`, `token.json`, `credentials.json` ni `playwright_profile/`, así que no tenés que volver a autorizar Google ni a iniciar sesión en LinkedIn. Los pasos de backup van primero y son obligatorios.

#### Qué se borra y qué se conserva

| Dato | Dónde vive | Qué hace el reinicio |
|---|---|---|
| `applications` y `status_history` | `tracker.db` | Se vacían. Sin ofertas, Scout vuelve a puntuar todo lo que encuentre |
| `processed_emails` | `tracker.db` | Se vacía. Scout vuelve a leer los correos de alerta que ya había leído |
| `agent_state` (`last_scout_gmail_epoch`, últimas corridas OK, racha de cuota) | `tracker.db` | Se vacía. Scout deja de filtrar por `after:` y usa la consulta completa de `gmail_alerts_query` |
| `output_applications/` (CV, cartas, dossiers) | Local: raíz del repo. VM: `/var/lib/jobnews`. Mac Worker: copia propia | Se mueve aparte. Si la dejás, quedan archivos huérfanos sin oferta asociada |
| `config.yaml`, `cv_master.json` | Raíz del repo (en la VM, `/opt/jobnews`) | Se conservan |
| `token.json`, `credentials.json`, `playwright_profile/` | Ver [archivos que nunca se commitean](GUIA_CONFIGURACION.md#5-archivos-que-nunca-se-commitean) | Se conservan |

> **Atención:** Scout lee solo los correos que cumplen `gmail_alerts_query`. Por defecto termina en `newer_than:2d`, es decir, los últimos 2 días. Un reinicio no trae correos más viejos. Si querés reprocesar más historia, cambiá `2d` por `7d` (por ejemplo) en `config.yaml` antes de arrancar, y devolvelo a `2d` cuando termine la primera corrida. Cada pasada lee como máximo 25 correos.

#### 6.7.1 Local

Escenario Local. Hay un solo proceso que usa `tracker.db`: el daemon.

1. Frená el daemon (Ctrl+C en su terminal). Confirmá que no queda ninguno corriendo.

   Dónde: [Mac] cualquier carpeta

   ```bash
   pgrep -fl "jobnews" || echo "ninguno corriendo"
   ```

   ```text
   ninguno corriendo
   ```

2. Hacé un backup de la base, por si querés volver atrás.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode backup
   ```

   Sin `JOBNEWS_BACKUP_REMOTE` el comando termina con código 1 y el aviso `nothing uploaded off-box` ([6.1.6](#616-backup-y-restauración-en-local)). Es normal: el archivo `backups/tracker-AAAAMMDDTHHMMSSZ.db.gz` existe igual.

3. Movés la base y las salidas a una carpeta con fecha. No se borra nada: si te arrepentís, las devolvés a su lugar.

   Dónde: [Mac] raíz del repo

   ```bash
   RESET_DIR="reset-$(date +%Y%m%d%H%M%S)"
   mkdir "$RESET_DIR"
   mv tracker.db tracker.db-wal tracker.db-shm "$RESET_DIR"/ 2>/dev/null
   mv output_applications "$RESET_DIR"/ 2>/dev/null
   ls "$RESET_DIR"
   ```

   ```text
   output_applications	tracker.db
   ```

   Los archivos `tracker.db-wal` y `tracker.db-shm` pueden no existir. Eso no es un error. La carpeta `reset-*` está dentro del repo: no la commitees (`tracker.db*` ya está en `.gitignore`, pero revisá `git status`).

   Alternativa sin mover la base: `python -m jobnews --reset-db --mode once`. Pide `y` o `yes`, vacía las tablas y sigue con una corrida completa de `once`. Con esta opción, `output_applications/` se mueve igual con el comando de arriba.

4. Arrancá el daemon. Al no encontrar `tracker.db`, crea una base vacía con el esquema completo.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   python -m jobnews --mode daemon
   ```

5. Verificá la base vacía y el primer Scout.

   Dónde: [Mac] raíz del repo

   ```bash
   sqlite3 tracker.db "SELECT (SELECT COUNT(*) FROM applications), (SELECT COUNT(*) FROM processed_emails), (SELECT COUNT(*) FROM agent_state);"
   ```

   ```text
   0|0|0
   ```

   Verificación: antes de la primera corrida de Scout los tres números son `0`. Enviá `/status` al bot: muestra 0 ofertas. Después de la hora de Scout en `config.yaml` (o si querés no esperar, con `python -m jobnews --mode once` con el daemon parado), `applications` empieza a llenarse.

6. Cuando estés conforme, borrá la carpeta `reset-*`. Hasta entonces, no.

#### 6.7.2 Híbrido

Escenario Híbrido. La base `tracker.db` vive solo en la VM. La Mac no tiene base: el Worker habla con la VM por la API de sincronización. Por eso la limpieza se hace en la VM, con el daemon y el Worker parados.

> **Atención:** no uses `--reset-db` en la Mac con el rol `worker`. El flag opera sobre un `tracker.db` local y dejaría una base vacía suelta en la Mac sin tocar la de la VM.

1. `[Mac]` Frená el Worker para que no escriba en la VM durante la limpieza.

   Dónde: [Mac] cualquier carpeta

   ```bash
   launchctl bootout gui/$(id -u)/com.jobnews.worker
   launchctl list | grep jobnews || echo "worker detenido"
   ```

   ```text
   worker detenido
   ```

2. `[VM]` Frená el daemon.

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo systemctl stop jobnews-daemon
   systemctl is-active jobnews-daemon
   ```

   ```text
   inactive
   ```

3. `[VM]` Hacé un backup fresco de la base ([6.1.3](#613-probar-un-backup-a-mano-híbrido)).

   ```bash
   sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt \
     /opt/jobnews/.venv/bin/python -m jobnews --mode backup
   ```

   Verificación: el comando termina sin error y el backup aparece en `gdrive-crypt:jobnews-backups`. Si falla, no sigas.

4. `[VM]` Movés la base y las salidas a una carpeta con fecha. No se borra nada.

   Dónde: [VM] cualquier carpeta

   ```bash
   RESET_DIR="/var/lib/jobnews/reset-$(date +%Y%m%d%H%M%S)"
   sudo -u jobnews mkdir "$RESET_DIR"
   sudo -u jobnews sh -c "cd /var/lib/jobnews && mv tracker.db tracker.db-wal tracker.db-shm output_applications '$RESET_DIR'/ 2>/dev/null; ls '$RESET_DIR'"
   ```

   ```text
   output_applications
   tracker.db
   ```

5. `[VM]` Arrancá el daemon. Crea la base vacía. El directorio `output_applications/` se crea solo cuando se genera el primer CV (en versiones anteriores había que crearlo a mano con `sudo install -d -o jobnews -g jobnews -m 750 /var/lib/jobnews/output_applications`).

   ```bash
   sudo systemctl start jobnews-daemon
   journalctl -u jobnews-daemon -n 30 --no-pager
   ```

   Verificación: no hay `Traceback` ni `Running daemon without Telegram`, y llega a Telegram "Cloud daemon started (role=cloud)".

6. `[VM]` Verificá la base vacía.

   ```bash
   sudo -u jobnews sqlite3 /var/lib/jobnews/tracker.db "SELECT (SELECT COUNT(*) FROM applications), (SELECT COUNT(*) FROM processed_emails);"
   ```

   ```text
   0|0
   ```

   Si `sqlite3` no está instalado en la VM, instalalo con `sudo apt install sqlite3` o verificá con `/status` en Telegram.

7. `[Mac]` Limpiá la copia local de lo que descargó el Worker. En Híbrido la Mac conserva una copia de las salidas ([6.1.5](#615-copiar-output_applications)). Si la dejás, quedan archivos de ofertas que ya no existen.

   Dónde: [Mac] raíz del repo

   ```bash
   RESET_DIR="reset-$(date +%Y%m%d%H%M%S)"
   mkdir "$RESET_DIR"
   mv output_applications "$RESET_DIR"/ 2>/dev/null
   ls "$RESET_DIR"
   ```

   Si no existe `output_applications/` en la Mac, la carpeta queda vacía. Es normal.

8. `[Mac]` Volvé a cargar el Worker.

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist
   launchctl list | grep jobnews
   ```

   ```text
   -	0	com.jobnews.worker
   ```

9. `[Mac]` Enviá `/status` al bot. Verificación: 0 ofertas y la hora de la última sincronización del Worker (si está vacía, esperá un minuto).

10. Cuando estés conforme, borrá las carpetas `reset-*` de la VM y la Mac.

#### Si te arrepentís

Mientras no hayas borrado la carpeta `reset-*`: frená el daemon (y el Worker en Híbrido), devolvé `tracker.db` y `output_applications/` a su lugar con `mv` y arrancá de nuevo. Si ya la borraste, restaurá el backup del paso 2 (Local) o 3 (Híbrido) con [6.1.4](#614-restaurar-un-backup-híbrido) o [6.1.6](#616-backup-y-restauración-en-local).

## 7. Problemas frecuentes

Buscá el mensaje exacto o el síntoma en la primera columna. Los mensajes de la tabla son los que escribe el programa o el sistema. Antes de cambiar nada que borre datos, hacé un backup ([6.1](#61-backups)).

### 7.1 Instalación y entorno

| Síntoma | Causa | Solución |
|---|---|---|
| `cannot load library 'libgobject-2.0-0'` (Mac) | Las librerías de PDF están en Homebrew, pero Python no las encuentra | Corré `brew install pango` y agregá `DYLD_FALLBACK_LIBRARY_PATH` a `~/.zshrc` como en [2.1.1](#211-instalar-el-programa). Abrí una terminal nueva. Si el error sale en `/tmp/jobnews-worker.log` (Worker), el launch agent no lee `~/.zshrc`: agregá `DYLD_FALLBACK_LIBRARY_PATH` (`/opt/homebrew/lib`, o `/usr/local/lib` en Mac Intel) en `EnvironmentVariables` de `~/Library/LaunchAgents/com.jobnews.worker.plist`, y recargalo con `launchctl bootout gui/$(id -u)/com.jobnews.worker` y `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobnews.worker.plist` |
| `No module named jobnews` o `ModuleNotFoundError: No module named 'pydantic'` | El entorno virtual no está activo | Andá a la raíz del repo y corré `source .venv/bin/activate`. El prompt tiene que empezar con `(.venv)` |
| `can't open file '.../job_agents_phase2.py': [Errno 2] No such file or directory` | Corriste el atajo con ruta relativa desde una carpeta que no es la raíz del repo | Usá `python -m jobnews` desde cualquier carpeta, o andá a la raíz del repo |
| `Error: GEMINI_API_KEY environment variable is not set (required for --mode once). Export it, or use --simulate to run with the stub brain.` (el modo puede ser `once`, `daemon` o `worker`) | Falta exportar la clave en esta terminal | Exportala como en [2.1.3](#213-variables-de-entorno) ([GEMINI_API_KEY](GUIA_CONFIGURACION.md#gemini_api_key)), o agregá `--simulate` para probar sin Gemini |
| `GEMINI_API_KEY environment variable is not set. Set it before instantiating GeminiBrain or use make_gemini_brain(simulate=True).` | Mismo problema, detectado al crear el cliente de Gemini | Igual que la fila anterior |
| `E: Unable to locate package software-properties-common` al instalar en la VM | Debian no trae ese paquete | Usá la versión actual de `deploy/install_cloud.sh`, que no lo necesita |
| `Permission denied (publickey)` al migrar o al conectar por SSH | Usuario equivocado (en Google Cloud no es `ubuntu`) o tu clave no está en el `~/.ssh/authorized_keys` de ese usuario | Repetí los pasos 6 a 8 de [2.2.2](#222-crear-la-vm) |
| El script `deploy/migrate_to_cloud.sh` se queda en `[sudo] password for ...` | El usuario de la VM no tiene `sudo` sin contraseña | Ctrl+C, seguí el paso 9 de [2.2.2](#222-crear-la-vm) y corré el script otra vez. Los archivos ya copiados quedan en `/tmp/jobnews-migrate` y el script se puede repetir |

### 7.2 Primera ejecución y Google

| Síntoma | Causa | Solución |
|---|---|---|
| `DRY-RUN: no valid Google token; interactive auth skipped` o `No valid Google token and interactive authorization is disabled` | Todavía no autorizaste Google, o `token.json` no existe o no es válido | En el primer dry run es normal. Autorizá con `python -m jobnews --mode once` ([token.json](GUIA_CONFIGURACION.md#tokenjson)). En el daemon, seguí [6.2](#62-re-autorizar-google-tokenjson) |
| `Autorización de Google vencida o revocada: Gmail y Calendar quedan pausados. Re-autorizá en la Mac y copiá el nuevo token.json al servidor.` (aviso por Telegram) | Google revocó o venció el acceso | Seguí [6.2](#62-re-autorizar-google-tokenjson) |
| Scout no encuentra ofertas | No hay alertas de empleo en Gmail o la consulta de Scout no coincide con ellas | Creá las alertas como en [alertas de empleo en Gmail](#alertas-de-empleo-en-gmail) y revisá `gmail_alerts_query` en `config.yaml` |

### 7.3 Telegram

| Síntoma | Causa | Solución |
|---|---|---|
| `Running daemon without Telegram: TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID not set` | Falta una de las dos variables en el entorno del daemon | Definilas ([2.1.3](#213-variables-de-entorno) en Local, `jobnews.env` en la VM) y reiniciá. Valores: [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token), [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id) |
| `Running daemon without Telegram: python-telegram-bot is not installed` | El paquete de Telegram no está instalado en el entorno | Local: con el venv activo, corré `pip install -e .`. En la VM, corré el instalador o `sudo deploy/update_cloud.sh` |
| `Telegram bot failed to start (BadRequest); continuing without it` | `TELEGRAM_CHAT_ID` mal escrito (con comillas, espacios o letras) o el bot nunca recibió `/start` | Dejá `TELEGRAM_CHAT_ID` solo con el número, sin comillas ni espacios, y enviá `/start` al bot desde Telegram. Reiniciá el daemon |
| El bot no responde a ningún comando | `TELEGRAM_CHAT_ID` vacío o de otro chat: el bot ignora los demás chats | Revisá [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id). Confirmá que el daemon corre ([5.6](#56-cómo-comprobar-que-el-sistema-funciona)) |
| El bot responde duplicado o a veces no responde (Híbrido) | Hay un daemon local en la Mac además del de la VM: los dos consumen el bot | Parar el daemon de la Mac. Comprobalo con `pgrep -fl 'jobnews.*--mode[ =]daemon'` |
| Un botón responde que la transición no se pudo aplicar | El estado de la postulación ya cambió | No hace falta hacer nada. Enviá `/status` para ver el estado actual |

#### Mensajes de log de la generación de documentos a pedido

Cada pedido de documentos (botón **Ver CV y Carta** o `/reintentar <id>`, ver [5.4.1](#541-generar-el-cv-y-la-carta-a-pedido)) deja líneas en el log del daemon. Para verlas en la VM: `journalctl -u jobnews-daemon -n 200 --no-pager | grep "Documentos #"`. En Local usá `grep "Documentos #" daemon.log`. En los ejemplos, `#42` es el número de la postulación. Los logs nunca incluyen el texto del CV ni de la carta, ni claves de API.

| Mensaje en el log | Nivel | Qué significa | Qué hacer |
|---|---|---|---|
| `Solicitud de documentos #42 (origen: viewdocs, chat: 123456789, estado: found)` o `(origen: reintentar, ...)` | INFO | Llegó un pedido. El origen indica si vino del botón o del comando, `chat` es el chat de Telegram que lo envió y `estado` es el estado actual de la postulación (`no_encontrada` si no existe) | Nada. Es el inicio de cada pedido |
| `Documentos #42: decisión no_encontrada` | INFO | No existe una postulación con ese número | Revisá el número (el `#N` de la tarjeta) |
| `Documentos #42: decisión enviar_existentes` | INFO | El CV y la carta ya existían y se envían | Nada |
| `Documentos #42: decisión generación_no_disponible` | INFO | El proceso del bot no tiene conectado a Tailor | Usá el daemon completo (`--mode daemon`) |
| `Documentos #42: decisión estado_no_permitido (applied)` | INFO | La postulación no está en `found` ni `needs_human` (aquí, el estado era `applied`), por eso no se genera nada | Nada. Los documentos guardados no se tocan |
| `Documentos #42: decisión en_progreso` | INFO | Ya hay una generación en curso para esa postulación | Esperá el aviso del bot |
| `Documentos #42: decisión cooldown (480s restantes)` | INFO | La última generación falló y todavía no pasó el tiempo de espera | Esperá o reducí `generation_cooldown_seconds` ([config](GUIA_CONFIGURACION.md#claves-de-nivel-superior)) |
| `Documentos #42: decisión iniciar_generación` | INFO | Se lanzó la generación en segundo plano | Esperá. Puede tardar varios minutos |
| `Documentos #42: generación exitosa (95.3 s)` | INFO | Se guardaron el CV y la carta. El número entre paréntesis es el tiempo total | Nada |
| `Documentos #42: generación fallida (<tipo>): <motivo> (12.0 s)` | INFO | La generación terminó sin documentos. El tipo y el motivo explican por qué. Activa el cooldown | Leé el motivo y reintentá cuando termine la espera |
| `Documentos #42: transición de estado rechazada: <motivo>` | ERROR | La máquina de estados no aceptó el cambio a `drafted`. El bot avisa de un error interno | Revisá el estado con `/status` y reportá el motivo |
| `Documentos #42: error inesperado en la generación (3.2 s)` seguido del traceback | ERROR | Una excepción cortó la generación. Aparece junto con `generación fallida (exception)` | Leé el traceback. Si se repite, ver [7.7](#77-si-el-problema-no-está-en-las-tablas) |
| `Documentos #42: fallo al reportar el resultado` seguido del traceback | ERROR | La generación terminó, pero el bot no pudo enviar el resultado por Telegram | Revisá la conexión y enviá `/reintentar 42` para recibir los documentos |
| `Documentos #42: documento enviado (cv)` o `(carta)` | INFO | Se envió el archivo por Telegram | Nada |
| `Fallo al subir el CV #42: <ExcepciónTipo>` o `Fallo al subir la carta #42: <ExcepciónTipo>` | WARNING | Telegram rechazó la subida del archivo. El bot responde "No pude enviar el CV #42." (o la carta) | Reintentá con `/reintentar 42` |
| `Fallo enviando documentos #42: <ExcepciónTipo>` | WARNING | Falló uno de los pasos de envío. El bot responde "No pude enviar uno de los archivos." | Reintentá con `/reintentar 42` |
| `El mensaje original ya no existe; se envía sin responder a él` | WARNING | Borraste el mensaje al que el bot respondía. Envía el contenido igual, sin vincularlo | Nada |
| `No se pudo enviar el aviso: <ExcepciónTipo>` | WARNING | No se pudo enviar un aviso de progreso o de resultado | Revisá la conexión y el estado del bot |

El `<tipo>` de `generación fallida` es una etiqueta interna (por ejemplo `quota`, `veto`, `cascade_exhausted` o `exception`). El mensaje que recibís en Telegram para cada caso está en la tabla de [5.4.1](#541-generar-el-cv-y-la-carta-a-pedido). Una línea `decisión ...` aparece siempre justo después de `Solicitud de documentos`. Si un pedido no deja ninguna de las dos, el comando o el botón no llegó al bot ([7.3](#73-telegram)).

### 7.4 Gemini y cuotas

| Síntoma | Causa | Solución |
|---|---|---|
| `HTTP 402 ... prepayment credits are depleted` en el log | Se acabaron los créditos prepagos de Gemini | Recargá en <https://aistudio.google.com/projects>. El daemon salta el trabajo y reintenta en la próxima corrida. No se pierde nada |
| `[Gemini-Quota] Free-tier quota exhausted on all cascade models (...); work skipped until the next run` en el log | Se agotó la cuota gratuita de todos los modelos de la cascada | Esperá a que se renueve. El trabajo se reintenta en la próxima corrida. Si pasa seguido, ver [6.4](#64-límites-gratuitos-y-costos-híbrido) y [Cascada de modelos](GUIA_CONFIGURACION.md#cascada-de-modelos) |
| `[Gemini-Cascade] Cambiando de '...' a '...' (...).` en el log | Un modelo falló (cuota 429, servidor ocupado 503 o modelo no encontrado 404) y el cliente pasa al siguiente de la cascada | Es automático. No hace falta hacer nada. Los paréntesis indican el motivo (`quota`, `unavailable` o `not_found`) |
| `[Gemini-Cascade] Respondió '...' (solicitado: '...').` en el log | Respondió un modelo distinto del solicitado porque los anteriores fallaron | Es informativo. La respuesta es válida. Si pasa seguido, revisá la cuota de los primeros modelos de la cascada |
| `[Gemini-Cascade] Modelo '...' no encontrado (404).` en el log | El nombre del modelo no existe o ya no está disponible | El cliente pasa al siguiente modelo. Corregí el nombre en `models.cascade`, `models.fallback` o el modelo configurado en `config.yaml` ([Cascada de modelos](GUIA_CONFIGURACION.md#cascada-de-modelos)) |
| `CUOTA DE GEMINI AGOTADA: 3 corridas programadas seguidas fallaron por cuota. Revisá el plan gratuito o esperá a que se renueve.` (aviso por Telegram) | Tres corridas programadas seguidas con error de cuota | Revisá el plan en AI Studio. Espaciá los horarios de `config.yaml` o bajá `max_daily_drafts` |
| `[Gemini-RateLimit] Cuota 429 en '...' (intento n/m). Esperando ...s...` o `Servidor ocupado 503` | Límite por minuto o servidor ocupado | Es un reintento automático. No hace falta hacer nada salvo que falle todos los intentos |

### 7.5 Híbrido: VM, Worker y actualización

| Síntoma | Causa | Solución |
|---|---|---|
| `worker mode requires sync_url in config.yaml` o `worker mode requires the SYNC_TOKEN environment variable` | Falta `sync_url` en el `config.yaml` de la Mac o falta `SYNC_TOKEN` en el entorno | Agregá la línea `sync_url` ([sync_url](GUIA_CONFIGURACION.md#sync_url)) y exportá `SYNC_TOKEN` ([SYNC_TOKEN](GUIA_CONFIGURACION.md#sync_token)) o completalo en el plist |
| `Error: worker role requires sync_url in config.yaml and SYNC_TOKEN` al usar `--mode add` con rol `worker` | Mismo problema, detectado al agregar una oferta | Igual que la fila anterior |
| `curl` a la API devuelve `401 Unauthorized` | Falta el encabezado `Authorization` o el `SYNC_TOKEN` es distinto en la VM y en la Mac | Usá el encabezado `Authorization: Bearer <SYNC_TOKEN>` y confirmá que el valor es el mismo en `jobnews.env` y en el Worker |
| `Sync API disabled: SYNC_TOKEN not set` en el log de la VM | Falta `SYNC_TOKEN` (o `SYNC_BIND`) en `/etc/jobnews/jobnews.env` | Completalos como en el paso 6 de [2.2.3](#223-instalar-el-daemon-en-la-vm) y reiniciá el servicio |
| `Secret file ... has mode ...; expected 0600 or stricter (chmod 600 ...)` en el log de la VM | Un archivo secreto tiene permisos demasiado abiertos | Corregí los permisos con el paso 7 de [2.2.3](#223-instalar-el-daemon-en-la-vm) |
| Actualicé con `git pull` y el servicio sigue igual | El servicio corre el código de `/opt/jobnews`, no el de tu clone | En la VM, corré `sudo deploy/update_cloud.sh` ([4.2](#42-híbrido-vm-y-mac)) |
| `Run this from your git clone, not from /opt/jobnews` | Corriste `update_cloud.sh` desde `/opt/jobnews` | Corré el script desde `~/jobnews` |
| `git pull` falla en `/opt/jobnews` con `Permission denied (publickey)` | `/opt/jobnews` es una copia sin credenciales de Git | Hacé el `git pull` en `~/jobnews` y corré `sudo deploy/update_cloud.sh` |
| `/status` muestra ATENCIÓN: el worker no sincroniza hace más de 48 h y hay postulaciones en `approved` | La Mac estuvo apagada o el Worker no corre | Encendé la Mac, revisá `launchctl list \| grep jobnews` y el log del Worker ([5.5](#55-qué-pasa-si-la-mac-está-apagada-híbrido)) |
| Una oferta queda `pending` y llega aviso de sesión de LinkedIn vencida | La sesión de LinkedIn del Worker expiró | Parar el Worker con `launchctl bootout gui/$(id -u)/com.jobnews.worker`, corré `python -m jobnews --mode login`, y cargá el launch agent de nuevo con `launchctl bootstrap` ([2.2.5](#225-instalar-el-worker-en-la-mac)) |
| `[Worker] Enrichment already running; skipped` en el log del Worker | Hay otro enriquecimiento en curso (`worker.lock`) | Es normal. Esperá a que termine. No lances dos Workers |

### 7.6 Backups y restauración

| Síntoma | Causa | Solución |
|---|---|---|
| `BACKUP FALLIDO: BackupError: Local backup created at ... but JOBNEWS_BACKUP_REMOTE is not set; nothing uploaded off-box` (Telegram) | Falta `JOBNEWS_BACKUP_REMOTE` en `jobnews.env` | Configuralo como en [6.1.2](#612-configurar-rclone-con-cifrado-híbrido-una-sola-vez) y reiniciá el servicio. [JOBNEWS_BACKUP_REMOTE](GUIA_CONFIGURACION.md#jobnews_backup_remote) |
| `BACKUP FALLIDO: BackupError: rclone ... failed (exit ...)` (Telegram) | El remoto de `rclone` no existe, perdió la autorización o no hay conexión | Verificá con `sudo -u jobnews -H rclone lsd gdrive-crypt:`. Si falla, repetí [6.1.2](#612-configurar-rclone-con-cifrado-híbrido-una-sola-vez) |
| `Daemon is active; stop it first (systemctl stop jobnews-daemon) and retry` | Intentaste restaurar con el daemon corriendo | Parar el daemon y repetí el restore ([6.1.4](#614-restaurar-un-backup-híbrido)) |
| `--mode restore requires --file <backup .db.gz>` | Falta el argumento `--file` | Agregá `--file` con la ruta del `.db.gz` |
| `Restore failed: Integrity check failed for backup ...; DB left untouched` | El backup elegido está dañado | La base actual no cambió. Probá con otro backup de la lista |
| `Restore failed: Backup file not found: ...` | La ruta de `--file` no existe | Revisá la ruta y repetí |
| `Backup failed: Database not found: ...` | `JOBNEWS_DATA_DIR` apunta a otra carpeta o todavía no hay `tracker.db` | Revisá la variable ([JOBNEWS_DATA_DIR](GUIA_CONFIGURACION.md#jobnews_data_dir)). En Local, corré desde la raíz del repo |

### 7.7 Si el problema no está en las tablas

1. Leé el log de tu escenario ([4.3](#43-si-la-actualización-falla) tiene los comandos para cada caso).
2. Buscá el primer `ERROR` o `Traceback` del log: es la causa. Los mensajes posteriores suelen ser consecuencia.
3. Si no encontrás la causa, no borres datos. Hacé un backup ([6.1](#61-backups)) y pedí ayuda sin pegar claves ni tokens: mostrá solo las líneas del error, revisadas.
