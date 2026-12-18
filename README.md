# jobnews
Simplify job applications process

-

# Guías de jobnews

Elegí la guía que corresponde a lo que querés hacer. Todas están en español y explican cada paso, cada clave y cada cuenta.

## ¿Qué guía necesito?

| Quiero... | Abrí | Para quién es |
|---|---|---|
| Usar el sistema: instalarlo, actualizarlo y seguir mis postulaciones desde la alerta hasta la entrevista | [Guía del usuario](docs/GUIA_USUARIO.md) | Quien busca empleo y no modifica el código |
| Modificar o ampliar el código, y probar los cambios en local o en la VM | [Guía del desarrollador](docs/GUIA_DESARROLLADOR.md) | Quien cambia `src/jobnews/`, los tests o los scripts de `deploy/` |
| Saber de dónde sale una clave, un token o una cuenta, dónde se guarda y cómo se rota | [Guía de configuración](docs/GUIA_CONFIGURACION.md) | Cualquiera de los dos anteriores, cuando una guía lo remite |

## Local o Híbrido

| | Local | Híbrido |
|---|---|---|
| Qué es | Todo corre en tu Mac: agentes, bot de Telegram y navegador (rol `standalone`) | Una VM gratuita corre los agentes, el bot, la Sync API y los backups (rol `cloud`). La Mac corre solo el Worker (rol `worker`) |
| Costo | 0 USD dentro del nivel gratuito de Gemini y Google | 0 USD mientras uses recursos gratuitos de la VM, Tailscale Personal, Google Drive y Gemini (los límites cambian: verificalos con el proveedor) |
| Cuentas | Google (Gmail, Calendar, Google Cloud), Telegram, Gemini, LinkedIn | Las de Local, más un proveedor de VM, Tailscale y Google Drive (para backups) |
| Con la Mac apagada | El sistema se detiene | La VM sigue buscando y redactando. Enriquecimiento y Apply esperan a la Mac |
| Cuándo elegirlo | Querés empezar rápido y probar el sistema | Querés que siga funcionando con la Mac apagada |

La lista completa de cuentas y su obligatoriedad por escenario está en [Cuentas necesarias](docs/GUIA_CONFIGURACION.md#1-cuentas-necesarias).

## Qué escenario cubre cada sección

### Guía del usuario

| Sección | Escenario |
|---|---|
| [0. Elegí tu escenario](docs/GUIA_USUARIO.md#0-elegí-tu-escenario) | Ambos |
| [1. Antes de empezar: requisitos y cuentas](docs/GUIA_USUARIO.md#1-antes-de-empezar-requisitos-y-cuentas) | Ambos |
| [2.1 Instalación Local](docs/GUIA_USUARIO.md#21-local) | Local |
| [2.2 Instalación Híbrido](docs/GUIA_USUARIO.md#22-híbrido) | Híbrido |
| [3. Primera ejecución](docs/GUIA_USUARIO.md#3-primera-ejecución) y [3.0 Antes de la primera corrida real](docs/GUIA_USUARIO.md#30-antes-de-la-primera-corrida-real) | Ambos |
| [3.1 Primera ejecución Local](docs/GUIA_USUARIO.md#31-local) | Local |
| [3.2 Primera ejecución Híbrido](docs/GUIA_USUARIO.md#32-híbrido) | Híbrido |
| [4. Actualización](docs/GUIA_USUARIO.md#4-actualización) | Ambos |
| [4.1 Actualización Local](docs/GUIA_USUARIO.md#41-local) | Local |
| [4.2 Actualización Híbrido (VM y Mac)](docs/GUIA_USUARIO.md#42-híbrido-vm-y-mac) | Híbrido |
| [4.3 Si la actualización falla](docs/GUIA_USUARIO.md#43-si-la-actualización-falla) | Ambos |
| [5. Cómo usarlo: de la alerta a la entrevista](docs/GUIA_USUARIO.md#5-cómo-usarlo-de-la-alerta-a-la-entrevista) (5.1 a 5.4 y 5.6) | Ambos |
| [5.5 Qué pasa si la Mac está apagada](docs/GUIA_USUARIO.md#55-qué-pasa-si-la-mac-está-apagada-híbrido) | Híbrido |
| [6.1 Backups](docs/GUIA_USUARIO.md#61-backups) y [6.2 Re-autorizar Google](docs/GUIA_USUARIO.md#62-re-autorizar-google-tokenjson) | Ambos (los backups con `rclone` aplican al Híbrido) |
| [6.3 Volver a Local desde Híbrido](docs/GUIA_USUARIO.md#63-volver-a-local-desde-híbrido) y [6.4 Límites gratuitos y costos](docs/GUIA_USUARIO.md#64-límites-gratuitos-y-costos-híbrido) | Híbrido |
| [6.5 Referencia rápida](docs/GUIA_USUARIO.md#65-referencia-rápida) | Ambos |
| [7. Problemas frecuentes](docs/GUIA_USUARIO.md#7-problemas-frecuentes) (7.1 a 7.4, 7.6, 7.7) | Ambos |
| [7.5 Híbrido: VM, Worker y actualización](docs/GUIA_USUARIO.md#75-híbrido-vm-worker-y-actualización) | Híbrido |

### Guía del desarrollador

| Sección | Escenario |
|---|---|
| [0. Elegí tu situación](docs/GUIA_DESARROLLADOR.md#0-elegí-tu-situación) | Ambos |
| [1. Primera vez: de clone a tests en verde](docs/GUIA_DESARROLLADOR.md#1-primera-vez-de-clone-a-tests-en-verde) | Local |
| [2. Mapa del repo y del flujo de estados](docs/GUIA_DESARROLLADOR.md#2-mapa-del-repo-y-del-flujo-de-estados) | Ambos |
| [3. Modificar una funcionalidad existente](docs/GUIA_DESARROLLADOR.md#3-modificar-una-funcionalidad-existente) | Ambos |
| [4. Agregar una funcionalidad nueva](docs/GUIA_DESARROLLADOR.md#4-agregar-una-funcionalidad-nueva) (4.1 a 4.4) | Ambos |
| [5. Probar en local](docs/GUIA_DESARROLLADOR.md#5-probar-en-local) (5.1 a 5.5) | Local |
| [6. Probar en la VM (rama de feature)](docs/GUIA_DESARROLLADOR.md#6-probar-en-la-vm-rama-de-feature) (6.1 a 6.7) | Híbrido |
| [7. Antes de hacer merge](docs/GUIA_DESARROLLADOR.md#7-antes-de-hacer-merge) | Ambos |
| [8. Problemas frecuentes](docs/GUIA_DESARROLLADOR.md#8-problemas-frecuentes) | Ambos |

### Guía de configuración

| Sección | Escenario |
|---|---|
| [1. Cuentas necesarias](docs/GUIA_CONFIGURACION.md#1-cuentas-necesarias) | Ambos (indica cuál requiere cada cuenta) |
| [2. Claves, tokens y archivos](docs/GUIA_CONFIGURACION.md#2-claves-tokens-y-archivos) | Ambos (columnas separadas para Local, VM y Mac) |
| [3. Cómo obtener cada valor](docs/GUIA_CONFIGURACION.md#3-cómo-obtener-cada-valor) | Ambos. `SYNC_TOKEN`, `SYNC_BIND` y `sync_url` solo aplican al Híbrido |
| [4. `config.yaml`](docs/GUIA_CONFIGURACION.md#4-configyaml) | Ambos |
| [5. Archivos que nunca se commitean](docs/GUIA_CONFIGURACION.md#5-archivos-que-nunca-se-commitean) | Ambos |
| [6. Rotación de secretos](docs/GUIA_CONFIGURACION.md#6-rotación-de-secretos) | Ambos (variante Local y variante Híbrido en cada procedimiento) |
