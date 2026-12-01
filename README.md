# Deliverable 4 · Extracción de solicitudes municipales de emergencia

El sistema recibe mensajes de emergencia en español y extrae suministros, ubicación y urgencia. Ollama ejecuta los agentes de suministros (A1), contexto (A2) y auditoría (A3). En la variante ajustada, un especialista de ubicación genera primero sus predicciones para el lote con Ministral y un adaptador QLoRA. Al procesar cada caso, el coordinador puede incorporar la dirección y las referencias del especialista a la respuesta de A2 antes de la auditoría.

## 1. Obtener el código y preparar el entorno

Se requiere acceso a internet para instalar dependencias y descargar los modelos.

~~~powershell
git clone https://github.com/crisICM/Project_GenAI.git
Set-Location .\Project_GenAI\Deliverable_4
~~~

Si ya tienes el repositorio, abre PowerShell en su carpeta `Deliverable_4`. Ejecuta desde ahí los bloques restantes.

Abre Ollama y descarga el modelo de los tres agentes:

~~~powershell
ollama pull ministral-3:3b
~~~

Si Ollama informa que no puede conectarse al servidor, ejecuta `ollama serve` en otra terminal y déjala abierta.

Crea el entorno Python, instala PyTorch con CUDA y las dependencias del especialista:

~~~powershell
py -3.14 -m venv .venv
$pythonA2 = (Resolve-Path .\.venv\Scripts\python.exe -ErrorAction Stop).Path

& $pythonA2 -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu126
& $pythonA2 -m pip install -r .\requirements.txt
& $pythonA2 -c "import torch; print('CUDA disponible:', torch.cuda.is_available())"
~~~

La comprobación debe mostrar `CUDA disponible: True`. Si ya tienes un entorno compatible, puedes asignar a `$pythonA2` la ruta absoluta de su `python.exe` y usarlo en los pasos siguientes. Si abres otra terminal, vuelve a definir la variable.

## 2. Descargar el adaptador publicado

Descarga los dos archivos del [adaptador de A2 en Hugging Face](https://huggingface.co/CMM-VFN/ministral-a2-adapter/tree/main). Este comando los coloca en `entrenamiento/adaptador/`:

~~~powershell
& $pythonA2 -c "from huggingface_hub import snapshot_download; snapshot_download('CMM-VFN/ministral-a2-adapter', allow_patterns=['adapter_config.json', 'adapter_model.safetensors'], local_dir='entrenamiento/adaptador')"
$adaptador = (Resolve-Path .\entrenamiento\adaptador -ErrorAction Stop).Path
~~~

También puedes descargar ambos archivos manualmente desde el enlace y colocarlos en esa misma carpeta. El proyecto ya incluye `entrenamiento/prompt.txt`. El ejecutor busca el prompt en el directorio padre del adaptador. La ubicación debe quedar así:

~~~text
entrenamiento/
├── prompt.txt
└── adaptador/
    ├── adapter_config.json
    └── adapter_model.safetensors
~~~

## 3. Preparar la caché del modelo base

El especialista usa el modelo base y la revisión indicados en `adapter_config.json`. `inferir_a2.py` los carga desde la caché de Hugging Face. La descarga con Ollama prepara un modelo para otro proceso. Ejecuta este bloque una vez con el mismo usuario y entorno que usarás para la inferencia:

~~~powershell
@'
import json
from pathlib import Path
from huggingface_hub import snapshot_download

config = json.loads(Path("entrenamiento/adaptador/adapter_config.json").read_text(encoding="utf-8"))
ruta = snapshot_download(
    repo_id=config["base_model_name_or_path"],
    revision=config["revision"],
    allow_patterns=[
        "config.json", "generation_config.json", "model*.safetensors*",
        "tokenizer.json", "tokenizer_config.json", "chat_template.jinja",
    ],
)
print(ruta)
'@ | & $pythonA2 -
~~~

Si el ejecutor informa que no encuentra el modelo en la caché, verifica que esta descarga terminó y que estás usando la misma configuración de caché al ejecutar D4.

## 4. Ejecutar una prueba y luego los 21 casos

Establece las rutas en la terminal actual y comprueba qué entradas encontró el ejecutor:

~~~powershell
$pythonA2 = (Resolve-Path .\.venv\Scripts\python.exe -ErrorAction Stop).Path
$adaptador = (Resolve-Path .\entrenamiento\adaptador -ErrorAction Stop).Path

& $pythonA2 .\Run_Prompts_D4.py --listar
~~~

Si reutilizaste otro entorno Python, usa su ruta en la primera línea. El listado debe indicar `TXT encontrados: 21. Seleccionados: 21.` y se puede generar sin iniciar la inferencia.

**Prueba con el primer mensaje.** El especialista debe imprimir `Ubicación A2 1/1` antes de que comiencen las llamadas a Ollama. Al final, el ejecutor informa la ruta de la nueva corrida.

~~~powershell
& $pythonA2 .\Run_Prompts_D4.py --adaptador-a2 $adaptador --python-a2 $pythonA2 --variante-a2 ajustado --limite 1 --salidas Outputs_D4_Verificacion
~~~

Abre `ejecucion.json` en la ruta que imprimió. El bloque `especialista_ubicacion_a2` debe indicar `"variante": "ajustado"`. En `traces/`, el evento con ese mismo nombre incluye la predicción, la ubicación antes y después de pasar por el especialista y el valor `aplicada`.

**Corrida completa.** Este comando ejecuta los 21 casos y guarda una corrida nueva en `Outputs_D4/`, la carpeta predeterminada:

~~~powershell
& $pythonA2 .\Run_Prompts_D4.py --adaptador-a2 $adaptador --python-a2 $pythonA2 --variante-a2 ajustado
~~~

Para ejecutar un mensaje específico, agrega `--caso` seguido del nombre exacto del TXT entre comillas, tal como aparece en `--listar`. Para comparar con el mismo especialista usando los pesos base, conserva las dos rutas y cambia la variante a `--variante-a2 base --salidas Outputs_D4_Control`. Una ejecución sin los argumentos del adaptador omite el especialista y usa el A2 regular.

## 5. Leer las salidas

Cada ejecución escribe en una subcarpeta `run_.../` propia. El directorio padre indica dónde se pidió guardar el lote. Consulta `ejecucion.json` para identificar la variante y los casos de una corrida concreta.

| Archivo o carpeta | Contenido |
| --- | --- |
| `ejecucion.json` | Configuración, variante del especialista cuando se usa, entradas seleccionadas y estado del lote. |
| `resumen.csv` y `resumen.json` | Estado por caso y conteos del lote, respectivamente. |
| `salidas_4/` | Vista compacta del resultado para cada caso con salida disponible. |
| `salidas_7/` | Vista ampliada de la extracción. |
| `resultados/` | Registro por caso con estado, salidas disponibles y observaciones pendientes. |
| `traces/` | Traza por caso con llamadas y respuestas de los agentes e integración del especialista cuando se usa. |
| `entradas/` y `fuentes/` | Copias de los mensajes y del código, prompts y otros insumos de la corrida. Con el especialista activo, `fuentes/predicciones_a2.json` reúne sus respuestas. |

`VALIDADA` significa que el sistema aceptó la extracción. `PARCIAL` indica que hay elementos pendientes y que la salida disponible es provisional. El proceso puede devolver código `2` aunque termine de recorrer el lote, si algún caso quedó en un estado distinto de `VALIDADA`. Para saber cuántos casos se registraron, abre `resumen.json`. Las métricas E1–E4 requieren contrastar las salidas con la rúbrica.

### Corridas incluidas en GitHub

- `Outputs_D4/run_20261201T002524_048484Z_56954d/` contiene la corrida ajustada de 21 casos usada como referencia. Su vista compacta se guardó bajo `salidas_4_TUNNED/`. El ejecutor actual usa `salidas_4/`.
- `Outputs_D4/` también contiene una prueba de un caso con A2 regular. `Outputs_D4_Verificacion/` contiene pruebas de un caso con el especialista ajustado.
- `caso_de_Fallo.json` conserva la traza del caso de Frutillares Bajo, donde el especialista propuso «Cabros Alhuien» como dirección.

### Archivos de entrenamiento

`entrenamiento/entrenar.py` lee `entrenamiento/data/train.json`, que contiene los 120 ejemplos de ajuste. `entrenamiento/entrenamiento.json` registra la configuración y las pérdidas por época. Para repetir el entrenamiento en el entorno preparado puedes ejecutar `& $pythonA2 .entrenamientoentrenar.py`. El script guarda un adaptador nuevo en `entrenamiento/resultados/`. Para repetir la inferencia publicada, usa el adaptador del paso 2 y los 21 TXT de `Prompts_Separados/`.
