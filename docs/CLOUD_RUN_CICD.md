# Repositorios independientes y despliegue en Cloud Run

## Destinos

La cuenta GitHub es `llalloman`. Los siete repositorios públicos ya existen y cada carpeta local es un repositorio Git independiente con `origin` apuntando al repositorio del mismo nombre. La rama de despliegue es `main`. Los repositorios remotos todavía no tienen el código publicado.

| Repositorio | Destino de un push a `main` |
|---|---|
| `facturaof1-back` | Revisión candidata de `facturaof1-back` en Cloud Run |
| `facturaof1-web` | Revisión candidata de `facturaof1-web` en Cloud Run |
| `facturaof1-firmador` | Revisión candidata de `facturaof1-firmador` en Cloud Run |
| `facturaof1-firmas` | Revisión candidata de `facturaof1-firmas` en Cloud Run |
| `of1-admin-web` | Revisión candidata de `of1-admin-web` en Cloud Run |
| `facturaof1-pos` | CI y artefacto Electron; sin Cloud Run |
| `of1-automation` | CI y despliegue propio en la VM; sin Cloud Run |

Los cinco servicios Cloud Run tienen `cloudbuild.run.yaml` en la raíz de su propio repositorio. El trigger de cada uno debe apuntar **solo** a su repositorio y a `^main$`. El build prueba el código, construye y publica una imagen etiquetada con el commit y despliega una revisión con `--no-traffic --tag=ci-candidate`. Un push no cambia el tráfico de producción. La promoción se decide tras probar la URL etiquetada. El pipeline no ejecuta migraciones de Neon ni modifica Automation o la VM.

## Antes del primer push

1. Comprobar que **esta terminal** tiene credenciales GitHub: `gh auth status`. La sesión del navegador o del conector GitHub no autentica automáticamente `git push`. Si `gh` indica que no hay sesión, iniciar sesión interactivamente con `gh auth login` y configurar Git con `gh auth setup-git`.
2. Revisar **el contenido y el historial completo** de cada repositorio antes de hacerlo público: credenciales, llaves, archivos `.env`, datos de clientes y archivos generados. Un `.gitignore` nuevo no retira secretos ya incluidos en commits anteriores.
3. Comparar el código local con el código efectivo de Cloud Shell y las imágenes actualmente desplegadas. Hay cambios hechos directamente en Cloud Shell que pueden no estar en este checkout. Integrar únicamente los cambios verificados.
4. Revisar las modificaciones locales de cada repositorio y crear commits separados por producto. Los cambios sin commit no se envían con `git push`.
5. Verificar con `git remote -v` que cada carpeta apunta a `https://github.com/llalloman/<nombre>.git`. Publicar `main` solo después de las cuatro comprobaciones anteriores.

El repositorio raíz `FacturaOf1` no contiene el código de las siete carpetas en su historial; un push de su rama no despliega los productos.

## Conectar GitHub con Cloud Build

Proyecto: `neon-cooler-492817-q6`. Región: `us-central1`.

1. En Cloud Build > Triggers, conectar la cuenta GitHub y seleccionar los cinco repositorios de Cloud Run. La conexión GitHub debe tener acceso administrativo a esos repositorios.
2. Seleccionar una cuenta de servicio de build con los permisos necesarios para escribir en Artifact Registry, desplegar la revisión de Cloud Run, usar la cuenta de servicio runtime y escribir logs. Inspeccionar las identidades y permisos actuales antes de otorgar otros.
3. Crear **un trigger por repositorio** para un push a `^main$`, con archivo `cloudbuild.run.yaml`, región `us-central1` y la cuenta de servicio seleccionada. Ejemplo para el backend, después de conectar GitHub:

   ```bash
   gcloud builds triggers create github \
     --project=neon-cooler-492817-q6 \
     --region=us-central1 \
     --name=facturaof1-back-main \
     --repo-owner=llalloman \
     --repo-name=facturaof1-back \
     --branch-pattern='^main$' \
     --build-config=cloudbuild.run.yaml \
     --service-account='projects/neon-cooler-492817-q6/serviceAccounts/BUILD_SA@neon-cooler-492817-q6.iam.gserviceaccount.com'
   ```

   Repetir con los otros cuatro nombres y repositorios de la tabla. Sustituir `BUILD_SA` por una cuenta existente y autorizada. No ejecutar el ejemplo con el marcador literal.
4. Antes del primer build, consultar las URL efectivas de los cinco servicios y ajustar las sustituciones `_BACKEND_URL`, `_FACTURAOF1_URL`, `_OF1_ADMIN_URL`, `_FIRMADOR_URL` y `_FIRMAS_URL` en los cuatro pipelines UI. Están preparadas con las URL observadas previamente y pueden haber cambiado.
5. Confirmar que cada UI runtime puede invocar al backend privado mediante su identidad de servicio (`roles/run.invoker` sobre `facturaof1-back`) y que las variables/secrets del backend se preservan al desplegar la revisión candidata.

## Verificación y promoción

Tras un push, revisar el resultado de Cloud Build, la revisión e imagen generadas y el tráfico actual. Probar la URL `ci-candidate---<servicio>...` con un token de identidad para acceder al Cloud Run privado. En las UI, comprobar `/`, `/api/auth/ping/` y un login vacío que devuelva JSON 400. En backend, comprobar `/api/auth/ping/`. Probar también el flujo de negocio pertinente y la compatibilidad de esquema de Neon mediante consultas de solo lectura.

La promoción al tráfico normal es una operación aparte. Antes de hacerlo, comparar la revisión candidata con la activa, planificar rollback y comprobar que la VM estable y Automation siguen operativos. La retirada de la VM es un corte posterior.

Referencias: [Triggers de Cloud Build](https://docs.cloud.google.com/build/docs/automating-builds/create-manage-triggers), [despliegue a Cloud Run](https://docs.cloud.google.com/build/docs/deploying-builds/deploy-cloud-run) y [gestión del tráfico](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration).
