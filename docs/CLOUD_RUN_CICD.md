# Repositorios independientes y despliegue en Cloud Run

## Destinos

La cuenta GitHub es `llalloman`. Los siete repositorios públicos ya tienen código publicado en `main` y cada carpeta local tiene un `origin` independiente.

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

## Estado de publicación

Los siete repositorios públicos de `llalloman` están publicados y cada carpeta local conserva su `origin` independiente. Los cinco repositorios que corresponden a Cloud Run ya están enlazados en la conexión de Cloud Build de segunda generación `facturaof1-github`, en `us-central1`. La conexión está en estado `COMPLETE`. Aún no se han creado triggers ni se ha cambiado el tráfico de Cloud Run.

El repositorio raíz `FacturaOf1` no contiene el código de las siete carpetas en su historial; un push de su rama no despliega los productos. Antes de promover revisiones, comparar el código local con los cambios que se hicieron directamente en Cloud Shell.

## Conectar GitHub con Cloud Build

Proyecto: `neon-cooler-492817-q6`. Región: `us-central1`.

1. Usar la conexión de segunda generación existente `facturaof1-github` y los cinco repositorios ya enlazados. No crear otra conexión.
2. Usar `facturaof1-ci-deployer@neon-cooler-492817-q6.iam.gserviceaccount.com` como cuenta de build. Tiene permisos de build y escritura sobre el repositorio de imágenes; el acceso de despliegue se limita a los cinco servicios existentes. Las revisiones activas conservan su identidad actual.
3. Crear **un trigger por repositorio** para un push a `^main$`, con archivo `cloudbuild.run.yaml`, región `us-central1` y la cuenta de servicio seleccionada. Ejemplo para el backend, después de conectar GitHub:

   ```bash
   gcloud builds triggers create github \
     --project=neon-cooler-492817-q6 \
     --region=us-central1 \
     --name=facturaof1-back-main \
     --repository=projects/neon-cooler-492817-q6/locations/us-central1/connections/facturaof1-github/repositories/facturaof1-back \
     --branch-pattern='^main$' \
     --build-config=cloudbuild.run.yaml \
     --service-account='projects/neon-cooler-492817-q6/serviceAccounts/facturaof1-ci-deployer@neon-cooler-492817-q6.iam.gserviceaccount.com'
   ```

   Repetir con los otros cuatro nombres y repositorios de la tabla.
4. Antes del primer build, consultar las URL efectivas de los cinco servicios y ajustar las sustituciones `_BACKEND_URL`, `_FACTURAOF1_URL`, `_OF1_ADMIN_URL`, `_FIRMADOR_URL` y `_FIRMAS_URL` en los cuatro pipelines UI. Están preparadas con las URL observadas previamente y pueden haber cambiado.
5. Confirmar que cada UI runtime puede invocar al backend privado mediante su identidad de servicio (`roles/run.invoker` sobre `facturaof1-back`) y que las variables/secrets del backend se preservan al desplegar la revisión candidata. Web usa `facturaof1-web-sa`; Firmador, Firmas y Admin usan respectivamente `facturaof1-firmador-sa`, `facturaof1-firmas-sa` y `of1-admin-web-sa` en sus revisiones candidatas. No conceder `run.invoker` a la cuenta Compute compartida para resolver este acceso.

## Verificación y promoción

Tras un push, revisar el resultado de Cloud Build, la revisión e imagen generadas y el tráfico actual. Probar la URL `ci-candidate---<servicio>...` con un token de identidad para acceder al Cloud Run privado. En las UI, comprobar `/`, `/api/auth/ping/` y un login vacío que devuelva JSON 400. En backend, comprobar `/api/auth/ping/`. Probar también el flujo de negocio pertinente y la compatibilidad de esquema de Neon mediante consultas de solo lectura.

La promoción al tráfico normal es una operación aparte. Antes de hacerlo, comparar la revisión candidata con la activa, planificar rollback y comprobar que la VM estable y Automation siguen operativos. La retirada de la VM es un corte posterior.

Referencias: [Triggers de Cloud Build](https://docs.cloud.google.com/build/docs/automating-builds/create-manage-triggers), [despliegue a Cloud Run](https://docs.cloud.google.com/build/docs/deploying-builds/deploy-cloud-run) y [gestión del tráfico](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration).
