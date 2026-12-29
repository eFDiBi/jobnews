
# Guía del desarrollador

Esta guía es para quien modifica el código de jobnews. Si solo querés usar el sistema, abrí la [Guía del usuario](GUIA_USUARIO.md). Para saber de dónde sale cada clave, token o cuenta, usá la [Guía de configuración](GUIA_CONFIGURACION.md).

Convenciones de esta guía:

* Cada comando va precedido de una línea `Dónde:` con la máquina, la carpeta y el entorno.
* En los pasos de la VM, `[Mac]` y `[VM]` indican en qué máquina se ejecuta cada uno.
* Los valores de ejemplo (`AIza...`, `123456789:AAA...`, `<SYNC_TOKEN>`) son marcadores. Nunca pegues una clave real en esta guía.

## 0. Elegí tu situación

| Quiero... | Dónde lo pruebo | Sección |
|---|---|---|
| Preparar mi máquina por primera vez | Mac, local | [1. Primera vez](#1-primera-vez-de-clone-a-tests-en-verde) |
| Entender dónde está cada cosa | Mac, local | [2. Mapa del repo](#2-mapa-del-repo-y-del-flujo-de-estados) |
| Modificar una funcionalidad existente | Mac, local | [3. Modificar](#3-modificar-una-funcionalidad-existente) |
| Agregar una funcionalidad nueva | Mac, local | [4. Agregar](#4-agregar-una-funcionalidad-nueva) |
| Probar un cambio sin tocar mis datos reales | Mac, local | [5. Probar en local](#5-probar-en-local) |
| Ver qué mensajes manda el bot, sin Telegram | Mac, local | [5.6 Harness de Telegram](#56-probar-el-bot-sin-telegram-harness-de-testssupport) |
| Probar una rama en el escenario Híbrido | VM de prueba y Mac | [6. Probar en la VM](#6-probar-en-la-vm-rama-de-feature) |
| Cerrar el trabajo y hacer merge | Mac, local | [7. Antes de hacer merge](#7-antes-de-hacer-merge) |
| Resolver un error | Cualquiera | [8. Problemas frecuentes](#8-problemas-frecuentes) |

## 1. Primera vez: de clone a tests en verde

Requisitos: macOS, Python 3.12 o superior y Git. Para instalar el sistema completo para uso diario (Chromium, Google, Telegram), seguí la [Guía del usuario](GUIA_USUARIO.md). Esta sección solo prepara el entorno de desarrollo.

1. Cloná el repositorio.

   Dónde: [Mac] la carpeta donde guardás tus proyectos.

   ```bash
   git clone git@github.com:eFDiBi/jobnews.git
   cd jobnews
   ```

2. Creá el entorno virtual.

   Dónde: [Mac] raíz del repo.

   ```bash
   python3 -m venv .venv
   ```

3. Activá el entorno virtual.

   Dónde: [Mac] raíz del repo.

   ```bash
   source .venv/bin/activate
   ```

   El prompt debe empezar con `(.venv)`. Si no ves ese prefijo, los pasos siguientes fallan con `No module named jobnews`.

4. Instalá el paquete en modo editable con las dependencias de desarrollo (`pytest`, `pytest-cov`, `hypothesis`).

   Dónde: [Mac] raíz del repo, venv activo.

   ```bash
   pip install -e ".[dev]"
   ```

5. Corré toda la suite de tests.

   Dónde: [Mac] raíz del repo, venv activo.

   ```bash
   python -m pytest tests -q
   ```

   Salida esperada: una línea final con todos los tests en verde y sin errores. Al escribir esta guía fueron 350 tests en unos 16 segundos. El número cambia a medida que se agregan tests.

   ```text
   350 passed in 15.80s
   ```

6. Preparate para la corrida simulada: necesitás `cv_master.json` en la raíz del repo. El archivo no está en Git (lo excluye `.gitignore`, porque contiene datos personales). En un clon nuevo hay que crearlo.

   > **Atención:** si ya trabajás con tu instalación real, ese archivo existe y contiene tus datos. Para desarrollo usá una copia de prueba con datos ficticios, no el archivo real. Ver [la advertencia sobre datos reales](#advertencia-datos-reales-en-la-raíz-del-repo).

7. Corré el pipeline completo una vez con el cerebro simulado y sin escribir nada.

   Dónde: [Mac] raíz del repo, venv activo.

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

   Qué hace: `--simulate` reemplaza a Gemini por un cerebro de prueba, y `--dry-run` trabaja sobre una copia temporal de `tracker.db`, sin escribir en la base, en Gmail ni en disco, y sin enviar mensajes de Telegram. Las partes que necesitan Google avisan que no hay un token válido, y eso es normal en un clon nuevo.

### Qué Secrets necesitás para desarrollar

| Tipo de corrida | `GEMINI_API_KEY` | `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` | `credentials.json` y `token.json` |
|---|---|---|---|
| `python -m pytest tests -q` | No | No | No |
| `--mode once --simulate --dry-run` | No | No | No (las partes de Google avisan y siguen) |
| `--mode once --simulate` | No | No | Sí, para leer Gmail y Calendar |
| `--mode once` (sin `--simulate`) | Sí | No | Sí |
| `--mode daemon` | Sí (o `--simulate`) | Sí, para el bot | Sí |
| `--mode worker --role worker` | Sí (o `--simulate`) | No (el Worker no usa Telegram) | No |

Reglas que aplica el código (`src/jobnews/cli.py`): los modos `once`, `daemon` y `worker` salen con error si `GEMINI_API_KEY` no está definida y no pasaste `--simulate`. Sin las dos variables de Telegram, el daemon arranca con el mensaje `Running daemon without Telegram`.

Para obtener cada valor, seguí su fila en la [Guía de configuración](GUIA_CONFIGURACION.md#gemini_api_key). Para el bot de pruebas, ver [5. Probar en local](#5-probar-en-local).

## 2. Mapa del repo y del flujo de estados

### Carpetas del repo

| Ruta | Para qué sirve |
|---|---|
| `src/jobnews/` | Código del paquete: `cli.py` (modos y flags), `telegram_bot.py` (comandos y botones), `db.py` (base SQLite y `TRANSITION_GRAPH`), `config.py` (rutas y claves de `config.yaml`), `llm_client.py` (Gemini y cerebro simulado), `worker.py` y `sync_api.py` (escenario Híbrido) |
| `src/jobnews/agents/` | Un módulo por agente: Scout, Tailor, Apply, Inbox, Prep y Status |
| `tests/unit/` | Tests de ejemplo: un caso concreto por test |
| `tests/property/` | Tests de propiedades con Hypothesis: reglas que valen para cualquier entrada |
| `tests/integration/` | Tests que combinan varios componentes |
| `tests/support/` | Herramientas para tests, no tests: `fake_telegram.py` corre el bot real contra una Bot API falsa. Ver [5.6](#56-probar-el-bot-sin-telegram-harness-de-testssupport) |
| `deploy/` | Scripts y archivos para la VM y el Worker: `install_cloud.sh`, `update_cloud.sh`, `migrate_to_cloud.sh`, `jobnews-daemon.service`, `com.jobnews.worker.plist`, `jobnews.env.example` |
| `docs/` | Esta guía y las demás guías |
| `.kiro/specs/` | Especificaciones de cada funcionalidad: `requirements.md`, `design.md` y `tasks.md` |
| `.github/workflows/` | Flujos de GitHub (análisis CodeQL) |
| `fonts/` | Fuentes usadas al generar los PDF |

Archivos de la raíz que importan:

| Archivo | Para qué sirve | ¿En Git? |
|---|---|---|
| `pyproject.toml` | Dependencias, extras `cloud` y `dev`, configuración de pytest y de cobertura | Sí |
| `config.yaml` | Horarios, umbrales y límites. Ver la [Guía de configuración](GUIA_CONFIGURACION.md) | Sí |
| `job_agents_phase2.py` | Atajo de compatibilidad que reenvía a `jobnews.cli` | Sí |
| `cv_master.json` | Tu CV maestro, datos personales | No |
| `credentials.json`, `token.json` | Acceso a Google | No |
| `tracker.db` | Base de datos con tus ofertas | No |
| `playwright_profile/` | Sesión de LinkedIn del navegador | No |
| `output_applications/`, `daemon.log`, `backups/` | Salida generada | No |

### Desde qué carpeta se ejecutan los comandos

Corré siempre desde la raíz del repo (la carpeta con `pyproject.toml`), con el venv activo. Nunca desde `src/jobnews/`. Para comprobarlo, `pwd` debe terminar en `.../jobnews` y `which python` debe terminar en `jobnews/.venv/bin/python`.

| Carpeta desde la que ejecutás | `python -m jobnews ...` | `python job_agents_phase2.py ...` (ruta relativa) | `daemon.log` queda en |
|---|---|---|---|
| Raíz del repo | Funciona | Funciona | La raíz |
| `src/` o `src/jobnews/` | Funciona | Falla con `can't open file '.../job_agents_phase2.py': [Errno 2] No such file or directory` | Esa carpeta, dentro del código fuente |
| Otra carpeta (por ejemplo el Escritorio) | Funciona | Mismo error | Esa carpeta |

* `python -m jobnews` funciona desde cualquier carpeta porque `pip install -e .` deja el paquete disponible en todo el venv. Además, `tracker.db`, `config.yaml`, `cv_master.json`, `credentials.json`, `token.json`, `playwright_profile/`, `output_applications/` y `fonts/` se buscan siempre en la raíz del repo.
* Dos cosas siguen a la carpeta actual: `daemon.log`, que se crea y rota donde ejecutás, y un `--config` con ruta relativa. Si ese archivo no existe en la carpeta actual, el sistema crea un `config.yaml` por defecto ahí y usa ese en lugar del tuyo.
* No ejecutes `python cli.py` ni `python __main__.py` desde `src/jobnews/`. Python pone esa carpeta primero en la ruta de búsqueda y `config.py`, `models.py`, `db.py`, `security.py` y `browser.py` pasan a tapar módulos con el mismo nombre. Usá `python -m jobnews`.
* El atajo `job_agents_phase2.py` reenvía los argumentos a `jobnews.cli`. Con ruta relativa solo existe en la raíz. Con ruta absoluta (`python /ruta/a/jobnews/job_agents_phase2.py ...`) funciona desde cualquier carpeta. El script original de un solo archivo se conserva en `job_agents_phase2.py.bak`.
* Sin el venv activo, el `python3` del sistema no tiene las dependencias. `python3 -m jobnews` da `No module named jobnews` y el atajo da `ModuleNotFoundError: No module named 'pydantic'`. Activá el venv con `source .venv/bin/activate`.

### Advertencia: datos reales en la raíz del repo

> **Atención:** si usás jobnews en tu Mac desde este mismo clon, la raíz del repo contiene tus datos reales: `tracker.db`, `token.json`, `credentials.json`, `cv_master.json` y `playwright_profile/` (con tu sesión de LinkedIn). Cualquier corrida de desarrollo que no use `--dry-run` los lee y puede modificarlos.

Cómo evitar usar datos reales al desarrollar:

1. Usá `--dry-run` siempre que no necesites escribir. Trabaja sobre una copia temporal de `tracker.db`.
2. Para escribir, definí `JOBNEWS_DATA_DIR` con una carpeta de pruebas. Mueve `tracker.db` y `output_applications/` fuera del repo. Ver [5. Probar en local](#5-probar-en-local).
3. Definí `JOBNEWS_SECRETS_DIR` con una carpeta de pruebas para que el código no lea tu `token.json` ni tu `credentials.json`.
4. `JOBNEWS_DATA_DIR` y `JOBNEWS_SECRETS_DIR` no mueven `config.yaml`, `cv_master.json` ni `playwright_profile/`. Esos tres siguen leyéndose de la raíz del repo.
5. Para trabajar con aislamiento total, cloná el repo en una segunda carpeta (por ejemplo `~/dev/jobnews-dev`). Esa copia no tiene tus archivos personales.
6. Antes de cada `git add`, revisá `git status`. Los archivos de arriba están en `.gitignore`, pero confirmá que ninguno aparezca staged. Ver [7. Antes de hacer merge](#7-antes-de-hacer-merge).

### Cobertura de tests

La cobertura es opcional y no corre con `python -m pytest tests -q`. Mide solo `src/jobnews/db.py` y `src/jobnews/llm_client.py`, y el umbral de 80 por ciento aplica al total combinado de los dos.

Dónde: [Mac] raíz del repo, venv activo.

```bash
python -m pytest tests --cov=jobnews --cov-report=term-missing
```

Si el total combinado queda por debajo de 80 por ciento, el comando termina con error de cobertura. Los valores salen de la sección `[tool.coverage]` de `pyproject.toml` (`fail_under = 80`).

### Flujo de estados

El grafo de estados de las postulaciones vive en `TRANSITION_GRAPH` en `src/jobnews/db.py`. Cualquier cambio de estados o transiciones se hace ahí. El detalle de cómo agregar un estado está en [4.4](#44-nuevo-estado-o-transición).

## 3. Modificar una funcionalidad existente

Usá esta lista cuando cambiás algo que ya existe: un bug, un umbral, un texto, el comportamiento de un agente. Todos los comandos se corren desde la raíz del repo con el venv activo.

1. **Crear una rama.** Nunca trabajes sobre `main`.

   ```bash
   git switch main
   git pull
   git switch -c fix/nombre-corto
   ```

2. **Ubicar el código y sus tests.** Buscá el nombre de la función, del comando o de la clave en `src/` y en `tests/`.

   ```bash
   grep -rn "nombre_de_la_funcion" src tests
   ```

   Los tests de cada tipo viven en `tests/unit/`, `tests/property/` y `tests/integration/`. Ver el [mapa del repo](#2-mapa-del-repo-y-del-flujo-de-estados).
3. **Escribir o cambiar un test primero.** Que el test describa el comportamiento nuevo y fallar antes del cambio. Si ya existe un test del comportamiento viejo, actualizalo. Si el cambio es una regla que vale para cualquier entrada, agregá o ajustá un test de propiedades en `tests/property/`.
4. **Cambiar el código.** Hacé el cambio mínimo que deja el test en verde. No mezcles refactors sin relación.
5. **Correr los tests.**

   ```bash
   python -m pytest tests -q
   ```

   Qué hace: corre toda la suite, incluido `tests/unit/test_docs.py`, que revisa que las guías sigan coincidiendo con el código.
6. **Probar a mano**, sin tocar tus datos reales. Usá `--dry-run` y `--simulate`, como se explica en [5. Probar en local](#5-probar-en-local).

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

7. **Actualizar las guías si el cambio se ve desde afuera.** Ver la [regla de documentación en el mismo commit](#regla-la-documentación-va-en-el-mismo-commit).
8. **Commit y push.** Ver [Commit y push](#commit-y-push).

## 4. Agregar una funcionalidad nueva

Usá esta lista cuando creás algo que no existe: un agente, un modo, un comando, una clave de configuración. Si solo cambia algo existente, usá la [sección 3](#3-modificar-una-funcionalidad-existente).

1. **Crear una rama.**

   ```bash
   git switch main
   git pull
   git switch -c feat/nombre-corto
   ```

2. **Escribir o actualizar la especificación** en `.kiro/specs/<nombre-de-la-funcionalidad>/`. Una especificación tiene `requirements.md`, `design.md` y `tasks.md`. Si la funcionalidad amplía una existente, actualizá la especificación que ya hay en lugar de crear otra.
3. **Agregar el módulo de código.** Los agentes van en `src/jobnews/agents/`. La lógica que no es un agente va en un módulo propio de `src/jobnews/`, como `manual_entry.py` o `backup.py`. Seguí el estilo de los módulos vecinos.
4. **Agregar tests.**
   * Tests de ejemplo en `tests/unit/test_<nombre>.py`: un caso concreto por test, con los bordes importantes (entrada vacía, valor límite, error).
   * Tests de propiedades con Hypothesis en `tests/property/test_<nombre>.py`, solo cuando el comportamiento es una regla universal (por ejemplo, "para cualquier entrada válida, el resultado se puede leer de vuelta").
   * Tests de integración en `tests/integration/` si varios componentes trabajan juntos.
5. **Conectar la funcionalidad** donde corresponda. Cada punto de entrada tiene su propia lista:
   * CLI: [4.1 Nuevo modo de CLI](#41-nuevo-modo-de-cli).
   * Telegram: [4.2 Nuevo comando de Telegram](#42-nuevo-comando-de-telegram).
   * Configuración: [4.3 Nueva clave de config.yaml](#43-nueva-clave-de-configyaml).
   * Estados: [4.4 Nuevo estado o transición](#44-nuevo-estado-o-transición).
   * Worker o escenario Híbrido: `src/jobnews/worker.py` y `src/jobnews/sync_api.py`. Si el cambio afecta a la VM, probalo también con [6. Probar en la VM](#6-probar-en-la-vm-rama-de-feature).
6. **Actualizar las guías.** Ver la [regla de documentación en el mismo commit](#regla-la-documentación-va-en-el-mismo-commit).
7. **Correr los tests.**

   ```bash
   python -m pytest tests -q
   ```

8. **Commit y push.** Ver [Commit y push](#commit-y-push).

### 4.1 Nuevo modo de CLI

Archivos a tocar:

1. `src/jobnews/cli.py`: agregá el nombre del modo a la tupla `MODES`. Si el modo es solo del escenario Híbrido, agregalo también a `CLOUD_MODES`.
2. `src/jobnews/cli.py`: si el modo necesita flags propios, agregalos en `build_parser()`. Un flag nuevo también debe quedar documentado.
3. `src/jobnews/cli.py`: elegí dónde se despacha el modo.
   * Si no necesita agentes, base de datos ni Gmail, agregalo en `_dispatch()` antes de armar la aplicación, como hacen `login`, `backup`, `restore`, `worker` y `add`.
   * Si usa los agentes, agregalo en `_run_mode()`.
4. `src/jobnews/cli.py`: en `main()` revisá la condición que exige `GEMINI_API_KEY` (hoy aplica a `once`, `daemon` y `worker`). Decidí si el modo nuevo la necesita.
5. `tests/unit/test_cli.py` (o un archivo `tests/unit/test_cli_<modo>.py`): un test que corra el modo y otro que cubra el error más probable.
6. `docs/GUIA_USUARIO.md`: agregá el modo y sus flags a la tabla de modos.
7. Este archivo, si el modo es una herramienta de desarrollo.

Verificación: `tests/unit/test_docs.py` rechaza un `--mode` o un flag escrito en una guía que `cli.py` no acepte. Probalo a mano con:

```bash
python -m jobnews --mode <modo> --dry-run
```

### 4.2 Nuevo comando de Telegram

Archivos a tocar:

1. `src/jobnews/telegram_bot.py`: escribí el método `cmd_<nombre>` en la clase del plano de control. Primero verificá que el chat sea el de `TELEGRAM_CHAT_ID`, como hacen los comandos vecinos. Todo cambio de estado debe pasar por `TrackerDB.update_status`, nunca por SQL directo.
2. `src/jobnews/telegram_bot.py`: registrá el comando con `app.add_handler(CommandHandler("nombre", self.cmd_<nombre>))`, junto a los otros `CommandHandler`.
3. Si el comando usa botones, agregá su caso en `handle_callback`.
4. `tests/unit/test_telegram_bot.py`: un test que invoque el comando con el chat autorizado y otro con un chat ajeno, que debe ser ignorado.
5. Si el comando manda mensajes o archivos, sobre todo desde una tarea en segundo plano, agregá un test en `tests/integration/` con el harness de [5.6](#56-probar-el-bot-sin-telegram-harness-de-testssupport). Corre la librería real de Telegram y detecta errores que los bots falsos de `tests/unit/` no ven.
6. `docs/GUIA_USUARIO.md`: agregá el comando a la tabla de comandos de Telegram.

Verificación: `tests/unit/test_docs.py` toma los comandos registrados con `CommandHandler(` y falla si una guía menciona un comando que no está registrado.

> **Atención:** en el escenario Híbrido solo la VM atiende al bot. Probá el comando nuevo con un bot de prueba, no con el bot real. Ver [5. Probar en local](#5-probar-en-local).

### 4.3 Nueva clave de config.yaml

Archivos a tocar:

1. `src/jobnews/config.py`: agregá el campo a `AppConfig` (o a `AgentSchedule` si es de un agente) con tipo y valor por defecto. Si necesita validación, agregá un `field_validator`. Un campo con valor por defecto mantiene funcionando los `config.yaml` que no tienen la clave.
2. Usá el valor donde corresponda (`src/jobnews/cli.py`, un agente o `src/jobnews/worker.py`), siempre leyéndolo de `AppConfig`.
3. `config.yaml`: agregá la clave con un valor de ejemplo si conviene que el usuario la vea. Es un archivo versionado, no pongas datos personales.
4. `tests/unit/test_config.py`: un test del valor por defecto, uno de un valor válido y uno de un valor inválido.
5. `docs/GUIA_CONFIGURACION.md`: agregá la clave a la sección de `config.yaml`, con su significado y su valor por defecto.

> **Atención:** un secreto nunca va en `config.yaml`, porque el archivo se versiona. Los secretos se leen de variables de entorno. Si la clave nueva es una variable de entorno, agregala también a `deploy/jobnews.env.example` y a la tabla de la [Guía de configuración](GUIA_CONFIGURACION.md). `tests/unit/test_docs.py` falla si una variable del ejemplo no tiene fila en esa tabla.

### 4.4 Nuevo estado o transición

El grafo de estados de las postulaciones está en `TRANSITION_GRAPH` en `src/jobnews/db.py`. Cada clave es un estado y su valor es el conjunto de estados a los que puede pasar. Hoy los estados son `found`, `ignored`, `drafted`, `discarded`, `approved`, `ready_to_submit`, `needs_human`, `applied`, `replied`, `interview`, `prep_ready`, `offer` y `closed_rejected`. Los estados terminales tienen un conjunto vacío.

Para agregar solo una transición entre estados que ya existen:

1. `src/jobnews/db.py`: agregá el estado destino al conjunto del estado origen en `TRANSITION_GRAPH`.
2. `tests/unit/test_db.py`: un test que confirme que la transición nueva se aplica y que una transición no permitida sigue bloqueada.
3. Revisá el código que recorre el grafo, como `_transition_path` en `src/jobnews/agents/inbox.py`, por si el camino más corto cambia.
4. Actualizá la tabla de estados de `docs/GUIA_USUARIO.md`.

Para agregar un estado nuevo:

1. `src/jobnews/db.py`: agregalo a `TrackerDB.VALID_STATES`. Si falta ahí, `update_status` lo rechaza con "Estado inválido" y la Sync API responde 422.
2. `src/jobnews/db.py`: agregalo como clave de `TRANSITION_GRAPH` (con un conjunto vacío si es terminal) y como destino de los estados que pueden llegar a él.
3. Buscá dónde se usan los estados vecinos para ver qué archivos tratan cada uno, por ejemplo con `grep -rn "ready_to_submit" src`. Agregá el manejo del estado nuevo donde haga falta (agente que lo produce, agente que lo consume, `src/jobnews/telegram_bot.py` si hay botón o comando).
4. `tests/unit/test_db.py` y los tests de los agentes tocados.
5. `docs/GUIA_USUARIO.md`: agregá el estado al mapa de estados y a la descripción del flujo.

> **Atención:** toda transición de estado pasa por `TrackerDB.update_status`. Una transición que no está en `TRANSITION_GRAPH` se bloquea y se registra una advertencia. No escribas la columna `status` por fuera de ese método.

### Regla: la documentación va en el mismo commit

Si un cambio modifica algo que ve o configura el usuario, la guía se actualiza en el mismo commit que el código. Así la guía nunca describe una versión que ya no existe.

| Si el cambio... | Actualizá |
|---|---|
| Agrega o cambia un modo o un flag de la CLI | [Guía del usuario](GUIA_USUARIO.md) |
| Agrega o cambia un comando o un botón de Telegram | [Guía del usuario](GUIA_USUARIO.md) |
| Agrega o cambia un estado o una transición | [Guía del usuario](GUIA_USUARIO.md) |
| Agrega o cambia una clave de `config.yaml` | [Guía de configuración](GUIA_CONFIGURACION.md) |
| Agrega o cambia una variable de entorno, un token o un archivo de acceso | [Guía de configuración](GUIA_CONFIGURACION.md) y `deploy/jobnews.env.example` |
| Cambia cómo se instala, se actualiza o se prueba el sistema | La guía del usuario o esta guía, según quién lo hace |

Después de editar las guías, corré `python -m pytest tests/unit/test_docs.py -q`. Ese test revisa los enlaces, las rutas, los modos, los flags y los comandos de Telegram que mencionan las guías, y que no haya claves reales pegadas.

### Commit y push

1. Revisá qué cambió.

   ```bash
   git status
   git diff
   ```

2. **Confirmá que no haya secretos ni datos personales en el área de preparación (staged).** Nunca deben aparecer `tracker.db`, `token.json`, `credentials.json`, `cv_master.json`, `playwright_profile/`, `jobnews.env`, `daemon.log`, `output_applications/` ni `backups/`. Tampoco un plist de Worker con `SYNC_TOKEN` completo ni una clave pegada en un archivo.
3. Agregá los archivos por nombre. Evitá `git add .` y `git add -A`, porque pueden arrastrar un archivo que no querías.

   ```bash
   git add src/jobnews/archivo.py tests/unit/test_archivo.py docs/GUIA_USUARIO.md
   ```

4. Revisá lo que quedó preparado. Si aparece un archivo de la lista del paso 2, sacalo con `git restore --staged <archivo>`.

   ```bash
   git diff --staged --stat
   ```

5. Corré la suite completa antes de confirmar: `python -m pytest tests -q`.
6. Hacé el commit con un mensaje que diga qué cambió y por qué, con el código y las guías juntos.

   ```bash
   git commit -m "Describe el cambio en una frase"
   ```

7. Subí la rama.

   ```bash
   git push -u origin nombre-de-tu-rama
   ```

   Después del primer push, alcanza con `git push`.
8. Para probar la rama en la VM o para el merge, seguí [6. Probar en la VM](#6-probar-en-la-vm-rama-de-feature) y [7. Antes de hacer merge](#7-antes-de-hacer-merge).

> **Atención:** si un secreto llegó a un commit, aunque no lo hayas subido, no lo borres con un commit nuevo: el valor sigue en el historial. Rotalo siguiendo la sección de rotación de la [Guía de configuración](GUIA_CONFIGURACION.md).

## 5. Probar en local

Esta sección es para el escenario Local, en tu Mac. Todos los comandos se corren desde la raíz del repo con el venv activo, salvo que se indique otra cosa. Para probar en la VM, ver [6. Probar en la VM](#6-probar-en-la-vm-rama-de-feature).

### 5.1 Qué protege cada opción

Cada opción protege una cosa distinta. Ninguna protege todo.

| Opción | Qué protege | Qué NO protege |
|---|---|---|
| `--dry-run` | `tracker.db` (trabaja sobre una copia temporal que se borra al terminar), Gmail (no crea borradores), `token.json` (no se reescribe) y la carpeta de salida (usa una temporal). No envía mensajes de Telegram, no levanta el bot y no levanta la Sync API | Las llamadas a Gemini (consumen cuota y pueden costar) y las lecturas de Gmail. Si no hay un token de Google válido, falla con `DRY-RUN: no valid Google token; interactive auth skipped` y no abre el navegador para autorizar |
| `--simulate` | Gemini: usa el cerebro de prueba en lugar de llamar a la API. No necesitás `GEMINI_API_KEY` | `tracker.db`, Gmail, la carpeta de salida y Telegram: sin `--dry-run` se escriben y se envían de verdad |
| `--dry-run --simulate` | Todo lo anterior a la vez. Es la combinación segura por defecto para probar | Las lecturas de Gmail con tu `token.json` real, si existe |
| `JOBNEWS_DATA_DIR` | `tracker.db`, `output_applications/` y `backups/`: pasan a vivir en la carpeta que indiques, y tu base real no se toca aunque la corrida escriba | `config.yaml`, `cv_master.json`, `fonts/` y `playwright_profile/` (siguen en la raíz del repo), `token.json` y `credentials.json` (los mueve `JOBNEWS_SECRETS_DIR`), `daemon.log` (se escribe en la carpeta desde donde lanzás el comando) y el bot de Telegram |

Para el detalle de la variable, ver [JOBNEWS_DATA_DIR en la Guía de configuración](GUIA_CONFIGURACION.md#jobnews_data_dir).

1. Para una prueba que no escribe nada, usá las dos opciones juntas.

   Dónde: [Mac] raíz del repo, venv activo.

   ```bash
   python -m jobnews --mode once --simulate --dry-run
   ```

2. Para una prueba que sí escribe, pero sin tocar tu base real, usá una carpeta de datos aparte y `--simulate`. Primero creá la carpeta y exportá la variable en la terminal. La variable se lee al importar el paquete, así que tiene que estar definida antes de lanzar el comando.

   Dónde: [Mac] cualquier carpeta, venv activo.

   ```bash
   mkdir -p ~/jobnews-test-data
   export JOBNEWS_DATA_DIR=~/jobnews-test-data
   ```

3. Corré el modo que quieras probar, desde la raíz del repo.

   Dónde: [Mac] raíz del repo, venv activo, con `JOBNEWS_DATA_DIR` exportada en esa misma terminal.

   ```bash
   python -m jobnews --mode once --simulate
   ```

4. Verificá que la base de prueba se creó en la carpeta aparte y que `tracker.db` de la raíz del repo no cambió.

   ```bash
   ls -l ~/jobnews-test-data
   ls -l tracker.db
   ```

   Salida esperada: `tracker.db` y `output_applications/` dentro de `~/jobnews-test-data`, y la fecha de modificación de `tracker.db` de la raíz igual a la de antes de la corrida.
5. Cuando termines, volvé a tus datos reales cerrando la terminal o con `unset JOBNEWS_DATA_DIR`. Podés borrar `~/jobnews-test-data` cuando quieras: no contiene nada tuyo.

> **Atención:** `JOBNEWS_DATA_DIR` solo aísla la base y las salidas. Si corrés sin `--dry-run`, con `JOBNEWS_SECRETS_DIR` sin definir, el código lee y puede reescribir tu `token.json` real. Para aislarlo también, apuntá `JOBNEWS_SECRETS_DIR` a otra carpeta (la corrida pedirá autorizar Google de nuevo ahí). Ver [JOBNEWS_SECRETS_DIR](GUIA_CONFIGURACION.md#jobnews_secrets_dir).

> **Atención:** `--simulate` sin `--dry-run` y sin `JOBNEWS_DATA_DIR` escribe en tu `tracker.db` real. Si no estás seguro, agregá `--dry-run`.

### 5.2 Probar un comando de Telegram con un bot de prueba

Para probar `telegram_bot.py` hace falta un bot real de Telegram, porque el daemon se conecta a la API. Usá un bot propio de pruebas y nunca el bot de producción: dos procesos que atienden el mismo token se pisan y Telegram responde con un error de conflicto.

1. Creá un segundo bot con `@BotFather` (`/newbot`) y un nombre que diga que es de prueba, por ejemplo `jobnews_test_bot`. Los pasos están en [TELEGRAM_BOT_TOKEN](GUIA_CONFIGURACION.md#telegram_bot_token). Guardá el token nuevo: es un Secret.
2. Abrí una conversación con el bot de pruebas y mandale `/start`. Obtené tu `TELEGRAM_CHAT_ID` como se explica en [TELEGRAM_CHAT_ID](GUIA_CONFIGURACION.md#telegram_chat_id). El valor es el mismo que el de tu bot real, porque es tu chat.
3. Exportá las variables de prueba, junto con una carpeta de datos aparte. Si usás `--simulate`, no hace falta `GEMINI_API_KEY`.

   Dónde: [Mac] terminal nueva, venv activo.

   ```bash
   export TELEGRAM_BOT_TOKEN="123456789:AAA...token-del-bot-de-prueba"
   export TELEGRAM_CHAT_ID="123456789"
   export JOBNEWS_DATA_DIR=~/jobnews-test-data
   ```

   Estas variables solo valen en esa terminal. No las agregues a `~/.zshrc`, para no mezclarlas con las del bot real.
4. Asegurate de que el daemon real no esté corriendo con el bot de producción en esta máquina (ver [5.4](#54-correr-el-daemon-local-y-leer-daemonlog)). Si usás el mismo token en dos procesos, uno de los dos deja de recibir mensajes.
5. Levantá el daemon con el cerebro simulado.

   Dónde: [Mac] raíz del repo, venv activo, con las tres variables exportadas.

   ```bash
   python -m jobnews --mode daemon --simulate
   ```

6. Abrí el chat del bot de prueba y mandá el comando que desarrollaste, por ejemplo `/status`. Mientras tanto, mirá la terminal: los errores del comando aparecen ahí y en `daemon.log`.
7. Para poblar la base de prueba con una oferta sin esperar a Scout, agregala a mano en otra terminal con las mismas variables exportadas.

   ```bash
   python -m jobnews --mode add --company "Empresa de prueba" --title "Puesto de prueba"
   ```

8. Cortá el daemon con `Ctrl+C` al terminar y cerrá la terminal para limpiar las variables.

Verificación: el bot de prueba contesta el comando y el bot real no recibe nada.

> **Atención:** el daemon con `--dry-run` no levanta el bot (el log dice `DRY-RUN: Telegram bot disabled; no messages will be sent`). Para probar un comando de Telegram no uses `--dry-run`. Aislá con `JOBNEWS_DATA_DIR` y un bot de prueba.

Los tests automáticos de `tests/unit/test_telegram_bot.py` no necesitan un bot real. La prueba con un bot de prueba sirve para ver el comando de punta a punta antes de hacer el commit. Antes de llegar a este paso, probá el comando con el harness de [5.6](#56-probar-el-bot-sin-telegram-harness-de-testssupport): no necesita token ni red y detecta los errores que solo aparecen con la librería real.

### 5.3 Correr tests: un archivo, un test, las propiedades

Todos estos comandos son locales, no usan Secrets y no tocan `tracker.db`. Corren desde la raíz del repo con el venv activo.

1. Un archivo de tests.

   ```bash
   python -m pytest tests/unit/test_db.py -q
   ```

2. Un solo test, con la sintaxis `archivo::nombre_del_test`.

   ```bash
   python -m pytest tests/property/test_dedup_hash.py::test_property_1_hash_is_idempotent -q
   ```

3. Todos los tests cuyo nombre contiene una palabra, con `-k`.

   ```bash
   python -m pytest tests -q -k "dedup"
   ```

4. Solo los tests de propiedades (Hypothesis).

   ```bash
   python -m pytest tests/property -q
   ```

   Estos tests generan muchas entradas por test (200 o 500 ejemplos en `test_dedup_hash.py`) y tardan más que los de ejemplo. Hypothesis crea la carpeta `.hypothesis/` en la raíz del repo para recordar los casos que falló. Está en `.gitignore`: no la commitees.
5. Solo los tests de ejemplo.

   ```bash
   python -m pytest tests/unit -q
   ```

6. Para ver por qué falla un test, quitá `-q` y agregá `-x` para parar en el primero que falla.

   ```bash
   python -m pytest tests/unit/test_db.py -x
   ```

Si un test de propiedades falla, Hypothesis imprime el ejemplo mínimo que encontró (`Falsifying example`). Copialo a un test de ejemplo para reproducir el error sin depender del azar.

Los tests no usan tu base real: crean bases temporales. Si sospechás que un test escribió en `tracker.db`, ver [5.5](#55-restaurar-trackerdb-desde-backups).

### 5.4 Correr el daemon local y leer `daemon.log`

Usá el daemon local para ver el sistema trabajar de punta a punta antes de probar en la VM. Lo seguro es correrlo con `--simulate` y una carpeta de datos aparte, como en [5.1](#51-qué-protege-cada-opción).

1. Exportá la carpeta de datos de prueba (y el bot de prueba si querés Telegram).

   Dónde: [Mac] terminal nueva, venv activo.

   ```bash
   export JOBNEWS_DATA_DIR=~/jobnews-test-data
   ```

2. Levantá el daemon en primer plano, desde la raíz del repo.

   ```bash
   python -m jobnews --mode daemon --simulate
   ```

   Si `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` no están definidas, el daemon arranca igual y avisa `Running daemon without Telegram`. Eso es normal para pruebas que no usan el bot.
3. Cortalo con `Ctrl+C`. Si lo lanzaste en segundo plano o en otra terminal, buscalo y cortalo.

   ```bash
   pgrep -f "jobnews.*--mode daemon"
   pkill -f "jobnews.*--mode daemon"
   ```

4. Leé el log. `daemon.log` se escribe en la carpeta desde donde lanzaste el comando (la raíz del repo, si seguiste los pasos). Rota al llegar a 10 MB y conserva 3 copias (`daemon.log.1` a `daemon.log.3`). No cambia con `JOBNEWS_DATA_DIR`.

   Dónde: [Mac] raíz del repo.

   ```bash
   tail -n 50 daemon.log
   tail -f daemon.log
   grep -n "ERROR\|WARNING" daemon.log | tail -n 20
   ```

   `tail -f` sigue el log en vivo (cortalo con `Ctrl+C`). El `grep` muestra los últimos errores y advertencias.

> **Atención:** `daemon.log` está en `.gitignore`, pero puede contener nombres de empresas y de puestos. No lo pegues completo en un issue ni en un chat. Los valores de las variables de entorno no se registran.

### 5.5 Restaurar `tracker.db` desde `backups/`

Si una prueba escribió en tu `tracker.db` real, o si querés volver a un estado anterior, restaurá una copia. Los backups viven en `backups/` dentro de la carpeta de datos (la raíz del repo si no definiste `JOBNEWS_DATA_DIR`) y se llaman `tracker-AAAAMMDDTHHMMSSZ.db.gz` (hora UTC).

Antes de probar algo riesgoso con tus datos reales, sacá una copia.

Dónde: [Mac] raíz del repo, venv activo.

```bash
python -m jobnews --mode backup
```

Sin `JOBNEWS_BACKUP_REMOTE` el comando termina con error `nothing uploaded off-box`, pero la copia local en `backups/` igual queda escrita. Es lo esperado en el escenario Local.

Para restaurar:

1. Cortá el daemon si está corriendo (ver [5.4](#54-correr-el-daemon-local-y-leer-daemonlog)). El restore se niega a correr mientras el daemon está activo y registra `Daemon is active; stop it first`.
2. Elegí la copia más reciente anterior al problema.

   ```bash
   ls -lt backups/
   ```

3. Restaurá la copia indicada con `--file`.

   ```bash
   python -m jobnews --mode restore --file backups/tracker-20250101T030000Z.db.gz
   ```

   Reemplazá el nombre por el de tu copia. Primero se descomprime la copia y se verifica su integridad; si no pasa la verificación, tu `tracker.db` queda intacto (`Integrity check failed ... DB left untouched`). Si pasa, reemplaza `tracker.db` y borra los archivos `-wal` y `-shm` viejos.
4. Verificá el resultado: la última línea del log dice `Restored ... into ...`. Para ver las ofertas, corré el daemon y mandá `/status` por Telegram, o abrí la base con `sqlite3 tracker.db "select status, count(*) from applications group by status;"`.

Si no hay copias en `backups/`, buscá la copia automática que hace el código al migrar el hash de deduplicación: un archivo `tracker.db.bak-v<N>-<fecha>` junto a `tracker.db`. Para usarlo, cortá el daemon y copialo encima de `tracker.db`:

```bash
cp tracker.db.bak-v1-20250101T030000000000Z tracker.db
```

> **Atención:** `--mode restore` y `cp` reemplazan `tracker.db` sin pedir confirmación. Si dudás, guardá antes una copia: `cp tracker.db tracker.db.antes-del-restore`. Si usabas `JOBNEWS_DATA_DIR`, restaurá en esa carpeta (con la variable exportada), no en la raíz del repo.

### 5.6 Probar el bot sin Telegram: harness de `tests/support`

`tests/support/fake_telegram.py` corre el bot con la librería real de python-telegram-bot (`Application`, `ExtBot`, handlers, `CallbackContext`), pero reemplaza la conexión HTTP con Telegram por `FakeTelegramAPI`, que registra cada llamada a la Bot API y responde como Telegram. Cada corrida usa una base y una carpeta de salida temporales, y un Tailor falso.

Qué protege: no usa red, token, `tracker.db`, `output_applications/` ni Gemini. No necesita Secrets.

Qué NO prueba: la calidad de los documentos (el Tailor es falso), el polling (no detecta dos procesos con el mismo token) ni el formato con que Telegram muestra el mensaje.

Usalo cuando cambies algo en `telegram_bot.py` y quieras ver qué mensajes manda el bot. Los tests de `tests/unit/` usan bots falsos escritos a mano y no detectan errores que solo aparecen con la librería real. Por ejemplo, `/regenerar` llegó a producción sin mandar los documentos: el bot usaba `Bot.bot` (el `User` del bot) en lugar del `Bot`, y cada envío fallaba con `TypeError`. Los tests unitarios pasaban; el harness lo muestra en la primera corrida.

#### Desde la terminal

Cada corrida crea una postulación de prueba. En los comandos y botones, `{id}` se reemplaza por su número.

Dónde: [Mac] raíz del repo, venv activo.

```bash
python -m tests.support.fake_telegram "/regenerar {id}"
```

Las advertencias del bot (por ejemplo `Fallo al subir el CV`) y los logs de WeasyPrint salen por stderr. Para ver solo los mensajes del bot, agregá `2>/dev/null` al final del comando. Salida esperada:

```text
>>> command: /regenerar 1
sendMessage (reply to #1): Generando el CV y la carta de la postulación #1. Puede tardar varios minutos; te aviso acá cuando estén listos.
sendDocument (reply to #1) [files: document]: CV #1 - EM - Acme
sendDocument (reply to #1) [files: document]: Carta de presentación #1 - EM - Acme
--- application #1 status: drafted
```

Cada línea es una llamada del bot a Telegram: el método, a qué mensaje responde, si adjunta un archivo y el texto o el caption. La última línea muestra el estado final de la postulación. Si el bot no mandó nada, la salida dice `(the bot sent nothing)`.

Opciones:

| Opción | Qué hace | Valor por defecto |
|---|---|---|
| Argumentos sueltos | Mensajes a mandar, en orden. Ejemplo: `"/reintentar {id}"` | Ninguno |
| `--press DATOS` | Toca un botón con ese `callback_data`. Ejemplo: `viewdocs:{id}` (Ver CV y Carta). Se puede repetir | Ninguno |
| `--status ESTADO` | Estado inicial de la postulación de prueba | `drafted` |
| `--no-documents` | La postulación arranca sin CV ni carta | Con documentos |
| `--tailor RESULTADO` | Resultado del Tailor falso: `ok`, `fail`, `quota`, `veto` o `none` (generación no disponible en el proceso) | `ok` |
| `--fail METODO` | Hace fallar siempre ese método de la Bot API, por ejemplo `sendDocument`. Se puede repetir | Ninguno |

Ejemplos:

```bash
# Generar documentos que faltan
python -m tests.support.fake_telegram --status needs_human --no-documents "/reintentar {id}"
# Comentarios para el Tailor
python -m tests.support.fake_telegram "/regenerar {id} Destacá más liderazgo"
# Cuota de Gemini agotada
python -m tests.support.fake_telegram --tailor quota "/regenerar {id}"
# Botón Ver CV y Carta con la subida de archivos rota
python -m tests.support.fake_telegram --press "viewdocs:{id}" --fail sendDocument
# Estado que no permite generar
python -m tests.support.fake_telegram --status applied "/regenerar {id}"
```

#### En un test

Para dejar el comportamiento cubierto, escribí el test en `tests/integration/`. El ejemplo de referencia es `tests/integration/test_telegram_end_to_end.py`. El proyecto no usa pytest-asyncio: envolvé el escenario en una función `async` y corrélo con `asyncio.run`.

```python
import asyncio

import pytest

pytest.importorskip("telegram")

from tests.support.fake_telegram import TelegramHarness, failing_tailor  # noqa: E402


def test_regenerar_envia_los_documentos(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path) as h:
            app_id = h.add_application("drafted")
            request_id = await h.command(f"/regenerar {app_id}")
            return h, request_id

    h, request_id = asyncio.run(go())
    assert [c.method for c in h.sent] == ["sendMessage", "sendDocument", "sendDocument"]
    assert all(c.reply_to == request_id for c in h.sent)
```

Qué ofrece `TelegramHarness`:

| Elemento | Para qué sirve |
|---|---|
| `TelegramHarness(tmp_path, tailor=...)` | Crea el bot. `tailor` es el `run_one_tailor` falso: por defecto uno que genera CV y carta y pasa la postulación a `drafted`. Usá `failing_tailor(kind, reason)` para un fallo, o `None` para un proceso sin generación |
| `add_application(status, with_documents=True)` | Inserta una postulación en ese estado y devuelve su número. Con documentos, escribe un PDF falso en la carpeta temporal |
| `await command(texto, chat_id=None)` | Manda un mensaje como el usuario y devuelve su `message_id`. Espera a que terminen las generaciones en segundo plano. Con `chat_id` distinto del autorizado prueba un chat ajeno |
| `await press(datos, chat_id=None)` | Toca un botón de una tarjeta y devuelve el `message_id` de la tarjeta |
| `sent` | Lista de `ApiCall` visibles para el usuario (mensajes, documentos, fotos y ediciones). Cada una tiene `method`, `params`, `text` (texto o caption), `reply_to` y `files` |
| `texts()` | Solo los textos de `sent` |
| `status_of(app_id)` | Estado actual de la postulación en la base temporal |
| `transcript()` | La misma salida que imprime la terminal; útil en un `print` cuando un test falla |
| `api.fail(metodo, descripcion, times=1)` | Las próximas `times` llamadas a ese método fallan como un error de Telegram |
| `db`, `plane` | La `TrackerDB` temporal y el `TelegramControlPlane`, para casos que el harness no cubre |

Comprobá que el test detecta el error: rompé a propósito el código que cubre, corré el test y verificá que falla. Después restaurá el código.

```bash
python -m pytest tests/integration/test_telegram_end_to_end.py -q
```

> **Atención:** el harness reemplaza `OUTPUT_DIR` mientras dura el bloque `async with`. No lo uses fuera de ese bloque, ni corras código que escriba en `output_applications/` dentro de él esperando la carpeta real.

## 6. Probar en la VM (rama de feature)

Esta sección es para el escenario Híbrido: probás una rama en la VM y el Worker de tu Mac contra esa VM. Se asume que la VM ya está instalada con la [Guía del usuario](GUIA_USUARIO.md) y que tenés su clone en `~/jobnews`.

> **Atención:** este flujo se escribió a partir de `deploy/update_cloud.sh` y de la guía de instalación. Todavía no se verificó de punta a punta en una VM real (tarea 8.3 de la especificación). Si un paso no coincide con lo que ves, confiá en el script y avisá para corregir la guía.

### 6.1 Usá una VM de prueba, no la de producción

El servicio de la VM escribe en `/var/lib/jobnews/tracker.db` y manda mensajes por Telegram. Una rama con un bug puede dejar estados incorrectos en tus postulaciones reales. Para evitarlo:

* Lo recomendado es una VM de prueba aparte, instalada con `deploy/install_cloud.sh`. Su `/etc/jobnews/jobnews.env` es independiente.
* Si no tenés una segunda VM, usá en la VM de producción un bot de Telegram de prueba (otro `TELEGRAM_BOT_TOKEN`, ver [5.2](#52-probar-un-comando-de-telegram-con-un-bot-de-prueba)) y un `SYNC_TOKEN` distinto, y hacé una copia de `tracker.db` antes de empezar. Esa opción protege menos: la base real sigue siendo la misma.
* Con una VM de prueba, el Worker de tu Mac también tiene que apuntar a ella: `sync_url` en `config.yaml` y el `SYNC_TOKEN` de esa VM. Al terminar, volvé a los valores de producción.

Una copia de la base antes de empezar (en la VM de producción):

Dónde: [VM] cualquier carpeta

```bash
sudo cp /var/lib/jobnews/tracker.db /var/lib/jobnews/tracker.db.antes-de-la-prueba
```

### 6.2 Dónde vive el código en la VM

| Ruta | Qué es | ¿La corre el servicio? |
|---|---|---|
| `~/jobnews` | Tu clone de git. Acá hacés `git checkout` y `git pull` | No |
| `/opt/jobnews` | Copia instalada del código, con `.venv`, `config.yaml` y `cv_master.json` | Sí. La unidad `jobnews-daemon.service` usa `/opt/jobnews` como carpeta de trabajo y ejecuta `/opt/jobnews/.venv/bin/python` |
| `/var/lib/jobnews` | Datos: `tracker.db`, `output_applications/`, `backups/` | Solo datos, no código |

Cambiar de rama en `~/jobnews` no cambia lo que corre el servicio. El código llega a `/opt/jobnews` cuando ejecutás `deploy/update_cloud.sh`.

### 6.3 Desplegar una rama

1. `[Mac]` Subí la rama.

   Dónde: [Mac] raíz del repo

   ```bash
   git push -u origin mi-rama
   ```

2. `[VM]` Traé la rama y cambiate a ella en el clone.

   Dónde: [VM] `~/jobnews`

   ```bash
   cd ~/jobnews
   git fetch origin
   git checkout mi-rama
   ```

   Verificación: `git status -sb` muestra `## mi-rama...origin/mi-rama`. El script hace `git pull --ff-only`, y eso necesita que la rama tenga su rama remota asociada.

3. `[VM]` Ejecutá el script de actualización.

   Dónde: [VM] `~/jobnews`

   ```bash
   sudo deploy/update_cloud.sh
   ```

   El script, en orden: hace `git pull --ff-only` en tu clone, copia `src/`, `pyproject.toml` y `deploy/` a `/opt/jobnews`, reinstala las dependencias con `pip install -e ".[cloud]"`, actualiza la unidad de systemd si cambió y reinicia `jobnews-daemon`. No toca `config.yaml`, `cv_master.json`, `tracker.db`, los secretos ni `/etc/jobnews/jobnews.env`. Se niega a correr desde `/opt/jobnews` y sin `sudo`.

   > **Atención:** si tu rama cambió `config.yaml` o `cv_master.json`, el script no los copia. Aplicá ese cambio a mano en `/opt/jobnews`.

4. `[VM]` Verificá que el servicio arrancó.

   Dónde: [VM] cualquier carpeta

   ```bash
   journalctl -u jobnews-daemon -n 50 --no-pager
   ```

   Salida esperada: el script ya muestra las últimas 15 líneas de `systemctl status`, con `active (running)`. En el log no debe haber `Traceback` después del último arranque. Para seguirlo en vivo: `journalctl -u jobnews-daemon -f`.

### 6.4 Probar el Worker de la Mac contra la VM

1. `[Mac]` Confirmá que `config.yaml` tiene `sync_url` apuntando a la VM (ver [sync_url](GUIA_CONFIGURACION.md#sync_url)).
2. `[Mac]` Corré una sola pasada sin escribir nada.

   Dónde: [Mac] raíz del repo, venv activo

   ```bash
   export SYNC_TOKEN="<SYNC_TOKEN>"
   export GEMINI_API_KEY="AIza..."
   python -m jobnews --mode worker --role worker --dry-run
   ```

   Salida esperada: el comando termina sin `Traceback`. Si falta `sync_url` o `SYNC_TOKEN`, termina con `worker mode requires sync_url in config.yaml` o `worker mode requires the SYNC_TOKEN environment variable`.

### 6.5 Probar la Sync API con curl

La API escucha en la IP de Tailscale de la VM y puerto `8765` (variable `SYNC_BIND`). Todas las rutas exigen el token en el encabezado `Authorization: Bearer`.

Dónde: [Mac] cualquier carpeta (con Tailscale conectado)

```bash
curl -s -H "Authorization: Bearer <SYNC_TOKEN>" \
  "http://100.x.y.z:8765/applications?status=drafted&limit=3"
```

Salida esperada: una lista JSON, vacía (`[]`) si no hay postulaciones en ese estado. Sin el encabezado, o con un token incorrecto, la API responde `{"detail":"unauthorized"}` con código 401. Un `status` que no existe da 422. Si no responde nada, ver [8. Problemas frecuentes](#8-problemas-frecuentes).

Reemplazá `<SYNC_TOKEN>` por el valor del `jobnews.env` de la VM de prueba y `100.x.y.z` por su IP (`tailscale ip -4`).

> **Atención:** el token queda en el historial del shell. Usá una VM de prueba con un token descartable, o borrá la línea del historial.

### 6.6 Volver a `main` después de la prueba

1. `[VM]` Volvé el clone a `main` y redesplegá.

   Dónde: [VM] `~/jobnews`

   ```bash
   cd ~/jobnews
   git checkout main
   sudo deploy/update_cloud.sh
   ```

   Verificación: `journalctl -u jobnews-daemon -n 20 --no-pager` sin `Traceback`, y `git branch --show-current` muestra `main`.

2. Si hiciste una copia de la base en 6.1 y la rama dejó datos incorrectos, restaurala con el servicio detenido (ver [5.5](#55-restaurar-trackerdb-desde-backups)):

   Dónde: [VM] cualquier carpeta

   ```bash
   sudo systemctl stop jobnews-daemon
   sudo cp /var/lib/jobnews/tracker.db.antes-de-la-prueba /var/lib/jobnews/tracker.db
   sudo chown jobnews:jobnews /var/lib/jobnews/tracker.db
   sudo systemctl start jobnews-daemon
   ```

3. `[Mac]` Si cambiaste `sync_url` o `SYNC_TOKEN` para la prueba, volvé a los valores de producción.

### 6.7 Si la prueba falla

Dónde: [VM] cualquier carpeta

```bash
journalctl -u jobnews-daemon -n 100 --no-pager   # últimas 100 líneas
journalctl -u jobnews-daemon -f                  # seguir en vivo (Ctrl+C para salir)
systemctl status jobnews-daemon --no-pager       # estado actual
sudo systemctl restart jobnews-daemon            # reiniciar
sudo systemctl stop jobnews-daemon               # detener mientras investigás
```

`Restart=always` en la unidad hace que systemd reinicie el servicio a los 10 segundos si se cae. Si querés que se quede detenido, usá `stop`. Para salir de una prueba fallida, volvé a `main` con [6.6](#66-volver-a-main-después-de-la-prueba).

## 7. Antes de hacer merge

Marcá cada punto antes de abrir el pull request.

- [ ] Los tests pasan: `python -m pytest tests -q` (ver [1](#1-primera-vez-de-clone-a-tests-en-verde)).
- [ ] La cobertura sigue sobre el umbral del 80 por ciento (ver [Cobertura de tests](#cobertura-de-tests)).
- [ ] Probaste el cambio con `--dry-run --simulate`, y con un bot de prueba si tocaste Telegram (ver [5](#5-probar-en-local)).
- [ ] Si el cambio afecta a la VM o al Worker, lo probaste en una VM de prueba ([6](#6-probar-en-la-vm-rama-de-feature)).
- [ ] La VM de prueba quedó de vuelta en `main`, y `sync_url` y `SYNC_TOKEN` de tu Mac son los de producción.
- [ ] La documentación afectada está en el mismo commit (ver [Regla: la documentación va en el mismo commit](#regla-la-documentación-va-en-el-mismo-commit)).
- [ ] `git diff main` no incluye `config.yaml`, `cv_master.json`, `tracker.db`, `token.json`, `credentials.json`, `.env` ni claves (ver [Commit y push](#commit-y-push)).
- [ ] Si agregaste un estado, cambiaste `TRANSITION_GRAPH` en `src/jobnews/db.py` y los tests que lo recorren.
- [ ] La rama está subida y el pull request describe qué se probó y dónde.

## 8. Problemas frecuentes

| Síntoma o texto del error | Causa probable | Qué hacer |
|---|---|---|
| `worker mode requires sync_url in config.yaml` | El Worker no tiene `sync_url` | Agregá `sync_url` a nivel superior de `config.yaml` ([sync_url](GUIA_CONFIGURACION.md#sync_url)) |
| `worker mode requires the SYNC_TOKEN environment variable` | `SYNC_TOKEN` no está exportado en esa terminal | `export SYNC_TOKEN="<SYNC_TOKEN>"` y repetí el comando |
| `{"detail":"unauthorized"}` o 401 con curl | Falta el encabezado `Authorization: Bearer` o el token no coincide con el de la VM | Compará con `SYNC_TOKEN` en `/etc/jobnews/jobnews.env` de esa VM. Tras cambiarlo, `sudo systemctl restart jobnews-daemon` |
| curl no responde o `Connection refused` | Tailscale desconectado, IP incorrecta, o `SYNC_BIND`/`SYNC_TOKEN` sin definir (la API queda desactivada) | `tailscale status` en ambas máquinas, `tailscale ip -4` en la VM y revisá `journalctl -u jobnews-daemon` por `Sync API disabled: SYNC_TOKEN not set` |
| Error 422 al pedir la lista de aplicaciones a la Sync API | `status` no es un estado válido | Usá un estado de `TRANSITION_GRAPH` (ver [Flujo de estados](#flujo-de-estados)) |
| `Run as root: sudo deploy/update_cloud.sh` | Corriste el script sin `sudo` | Repetilo con `sudo` |
| `Run this from your git clone, not from /opt/jobnews` | Lo ejecutaste desde `/opt/jobnews` | Ejecutalo desde `~/jobnews` |
| `git pull --ff-only` falla en el script | La rama no tiene remota asociada, o el historial divergió | `git status -sb` en `~/jobnews`. Hacé `git checkout mi-rama` desde `origin/mi-rama`, o resolvé la divergencia |
| La VM sigue con el código viejo | Hiciste `git pull` en `~/jobnews` pero no corriste el script | `sudo deploy/update_cloud.sh`: el servicio corre `/opt/jobnews` |
| El servicio se reinicia en bucle | Error al arrancar: dependencia, configuración o `jobnews.env` | `journalctl -u jobnews-daemon -n 100 --no-pager`, buscá el primer `Traceback` |
| Los tests no encuentran `jobnews` | Venv no activo o falta `pip install -e ".[dev]"` | Activá `.venv` e instalá de nuevo (ver [1](#1-primera-vez-de-clone-a-tests-en-verde)) |
| `--dry-run` falla por el token de Google | No hay `token.json` válido | Ver la tabla de [5.1](#51-qué-protege-cada-opción) y la [Guía de configuración](GUIA_CONFIGURACION.md) |
