# Deliverable 4 · Solicitudes municipales de emergencia

Esta entrega procesa 21 mensajes en español y guarda las respuestas estructuradas y las trazas de cada caso. Ollama ejecuta los agentes del sistema y el especialista A2 usa Ministral con un adaptador QLoRA para separar el destino de las referencias de acceso.

## 1. Preparar Ollama y Python

En Windows necesitas Ollama, Python 3.14 y una GPU NVIDIA con un controlador compatible con CUDA. La corrida del informe usó una RTX 4060 Laptop de 8 GB. Abre Ollama y ejecuta desde PowerShell en la carpeta `Deliverable_4`:

```powershell
ollama pull ministral-3:3b

py -3.14 -m venv .venv
$pythonA2 = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $pythonA2 -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu126
& $pythonA2 -m pip install -r .\requirements.txt
& $pythonA2 -c "import torch; print('CUDA disponible:', torch.cuda.is_available())"
```

El último comando debe mostrar `True`. Si Ollama no está activo, ejecuta `ollama serve` en otra terminal y déjala abierta.

## 2. Descargar y colocar el adaptador

El [adaptador de A2 está publicado en Hugging Face](https://huggingface.co/CMM-VFN/ministral-a2-adapter/tree/main). Descarga `adapter_config.json` y `adapter_model.safetensors` en `entrenamiento/adaptador/`. Puedes hacerlo con este bloque de PowerShell desde `Deliverable_4`:

```powershell
& $pythonA2 -c "from huggingface_hub import snapshot_download; snapshot_download('CMM-VFN/ministral-a2-adapter', allow_patterns=['adapter_config.json', 'adapter_model.safetensors'], local_dir='entrenamiento/adaptador')"
```

En `entrenamiento/prompt.txt` debe estar el prompt original de la corrida que produjo el adaptador. El ejecutor lo busca junto a la carpeta `adaptador`.

```text
entrenamiento/
├── prompt.txt
└── adaptador/
    ├── adapter_config.json
    └── adapter_model.safetensors
```

## 3. Descargar la revisión exacta del modelo base

`inferir_a2.py` busca el modelo de Hugging Face en la caché local. El modelo descargado por Ollama se guarda aparte. Ejecuta este comando una vez con acceso a internet y con el mismo usuario y entorno que usarás para correr D4. Lee el repositorio y la revisión directamente de la configuración del adaptador.

```powershell
& $pythonA2 -c "import json; from pathlib import Path; from huggingface_hub import snapshot_download; c=json.loads(Path('entrenamiento/adaptador/adapter_config.json').read_text(encoding='utf-8')); print(snapshot_download(repo_id=c['base_model_name_or_path'], revision=c['revision'], allow_patterns=['config.json', 'generation_config.json', 'model*.safetensors*', 'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja']))"
```

## 4. Ejecutar los 21 casos

Ejecuta los comandos desde `Deliverable_4`. El primero debe listar los 21 mensajes. El segundo prueba toda la configuración con un caso. El tercero ejecuta el conjunto completo.

```powershell
$adaptador = (Resolve-Path .\entrenamiento\adaptador).Path
$pythonA2 = (Resolve-Path .\.venv\Scripts\python.exe).Path

& $pythonA2 .\Run_Prompts_D4.py --listar

& $pythonA2 .\Run_Prompts_D4.py --adaptador-a2 $adaptador --python-a2 $pythonA2 --variante-a2 ajustado --limite 1 --salidas Outputs_D4_Verificacion

& $pythonA2 .\Run_Prompts_D4.py --adaptador-a2 $adaptador --python-a2 $pythonA2 --variante-a2 ajustado --salidas Outputs_D4_Reproduccion
```

Cada corrida crea una subcarpeta `run_...`. Revisa `resumen.csv`, `salidas_4/` o `salidas_4_TUNNED/` y `traces/` dentro de esa carpeta. El estado `VALIDADA` indica que el sistema aceptó la respuesta. Los conteos E1–E4 del informe se obtienen evaluando las respuestas con la rúbrica.

`Prompts_Separados/` contiene las entradas de evaluación. `Outputs_D4_A2_Prueba/` conserva las corridas de referencia. Para una comparación con el especialista usando los pesos base, ejecuta el mismo comando completo con `--variante-a2 base --salidas Outputs_D4_Control`.
