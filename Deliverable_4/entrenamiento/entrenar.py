from datetime import datetime
import json
import os
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parent
KEYS = ('direccion_objetivo', 'referencias_acceso')
MODEL = 'Aratako/Ministral-3-3B-Instruct-2512-BF16-TextOnly'
REVISION = '66cf23c626a582dc6255df32a7636d8a5713b97d'
OUT = ROOT / 'resultados'


def training_rows():
    return json.loads((ROOT / 'data' / 'train.json').read_text(encoding='utf8'))


def check_data():
    messages = set()
    identifiers = set()
    for row in training_rows():
        words = ' '.join(re.findall(r'\w+', row['mensaje'].casefold()))
        if not words or words in messages or not row['id'] or row['id'] in identifiers:
            raise ValueError(f"Mensaje o identificador vacío o duplicado: {row['id']}")
        for key in KEYS:
            value = row[key]
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"Etiqueta inválida en {row['id']}: {key}")
        messages.add(words)
        identifiers.add(row['id'])
    if not messages:
        raise ValueError('El dataset está vacío.')
    print(f'Ejemplos para entrenamiento: {len(messages)}', flush=True)


def model_snapshot():
    os.environ['HF_HUB_DISABLE_IMPLICIT_TOKEN'] = '1'
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    options = {
        'repo_id': MODEL, 'revision': REVISION,
        'allow_patterns': [
            'config.json', 'generation_config.json', 'model*.safetensors*',
            'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja',
        ],
        'token': False,
    }
    try:
        path = Path(snapshot_download(**options, local_files_only=True))
    except LocalEntryNotFoundError:
        path = None
    required = ('config.json', 'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja',
                'model.safetensors.index.json')
    if path is not None and all((path / name).is_file() for name in required):
        index = json.loads((path / 'model.safetensors.index.json').read_text(encoding='utf8'))
        if all((path / name).is_file() for name in set(index['weight_map'].values())):
            print('Reutilizando los pesos descargados de Hugging Face.')
            return path
    print(f'\nDescarga de Hugging Face: {MODEL} (aprox. 6,9 GB).')
    print('El modelo se cargará en la GPU en 4 bits. Los mensajes se procesarán en tu equipo.')
    if input('¿Autorizar la descarga de los pesos? [s/N] ').strip().casefold() not in {'s', 'si', 'sí'}:
        return None
    return Path(snapshot_download(**options))


def train(model_path):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, set_seed
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

    set_seed(42)
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    prompt = (ROOT / 'prompt.txt').read_text(encoding='utf8').strip()
    tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        str(model_path), device_map={'': 0}, dtype=dtype, local_files_only=True,
        attn_implementation='sdpa',
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype,
        ),
    )
    model = prepare_model_for_kbit_training(
        model, use_gradient_checkpointing=True,
        gradient_checkpointing_kwargs={'use_reentrant': False},
    )
    model = get_peft_model(model, LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0.05,
        target_modules=['q_proj', 'v_proj'], task_type='CAUSAL_LM',
    ))
    model.print_trainable_parameters()

    def prefix(row):
        content = f"{prompt}\n\nMensaje:\n{row['mensaje']}"
        return tokenizer.apply_chat_template(
            [{'role': 'user', 'content': content}], tokenize=True,
            add_generation_prompt=True, return_dict=False,
        )

    def example(row):
        ids = prefix(row)
        answer = json.dumps({k: row[k] for k in KEYS}, ensure_ascii=False)
        tokens = tokenizer.encode(answer, add_special_tokens=False) + [tokenizer.eos_token_id]
        return ids + tokens, [-100] * len(ids) + tokens

    def loss(example):
        ids, labels = example
        return model(
            input_ids=torch.tensor([ids], device='cuda'),
            labels=torch.tensor([labels], device='cuda'), use_cache=False,
        ).loss

    fit = [example(r) for r in training_rows()]
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=1e-4)
    rng = random.Random(42)
    history = []
    for epoch in range(1, 4):
        model.train()
        losses = []
        rng.shuffle(fit)
        for start in range(0, len(fit), 4):
            batch = fit[start:start+4]
            optimizer.zero_grad(set_to_none=True)
            for sample in batch:
                value = loss(sample)
                if not torch.isfinite(value):
                    raise RuntimeError('Pérdida no finita durante el entrenamiento.')
                (value / len(batch)).backward()
                losses.append(value.item())
            torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
            optimizer.step()
            if epoch == 1 and start == 0:
                print(f'Primer paso de entrenamiento completado. Pérdida: {losses[-1]:.3f}', flush=True)

        entry = {'epoca': epoch, 'train_loss': sum(losses) / len(losses)}
        history.append(entry)
        print(f"Época {epoch}/3. Pérdida de entrenamiento {entry['train_loss']:.3f}", flush=True)

    run_path = OUT / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    adapter = run_path / 'adaptador'
    model.peft_config['default'].base_model_name_or_path = MODEL
    model.peft_config['default'].revision = REVISION
    model.save_pretrained(str(adapter))
    config = {
        'base_model': MODEL, 'revision': REVISION, 'ejemplos': len(fit),
        'semilla': 42, 'lora_r': 8, 'lora_alpha': 16, 'epochs': 3,
        'gpu': torch.cuda.get_device_name(0), 'torch': torch.__version__,
    }
    (run_path / 'entrenamiento.json').write_text(
        json.dumps({'configuracion': config, 'perdidas': history}, ensure_ascii=False, indent=2),
        encoding='utf8',
    )
    (run_path / 'prompt.txt').write_text(prompt, encoding='utf8')
    print(f'Adaptador guardado en {adapter}', flush=True)


if __name__ == '__main__':
    import torch
    import bitsandbytes
    if not torch.cuda.is_available():
        raise SystemExit('PyTorch no encontró CUDA. Revisa el controlador NVIDIA con nvidia-smi.')
    print(f'GPU: {torch.cuda.get_device_name(0)}. VRAM libre: {torch.cuda.mem_get_info()[0] / 1024**3:.1f} GiB.')
    check_data()
    path = model_snapshot()
    if path is not None:
        train(path)
