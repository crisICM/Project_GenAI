"""Genera las respuestas de ubicación antes de iniciar las llamadas a Ollama."""

import argparse
import json
from pathlib import Path


def buscar_modelo_base(config):
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    repo, revision = config["base_model_name_or_path"], config["revision"]
    try:
        ruta = Path(snapshot_download(
            repo_id=repo, revision=revision, local_files_only=True,
            allow_patterns=[
                "config.json", "generation_config.json", "model*.safetensors*",
                "tokenizer.json", "tokenizer_config.json", "chat_template.jinja",
            ],
        ))
    except LocalEntryNotFoundError as exc:
        raise SystemExit(f"No se pudo usar la caché local para {repo} ({revision}): {exc}") from None
    requeridos = {
        "config.json", "tokenizer.json", "tokenizer_config.json",
        "chat_template.jinja", "model.safetensors.index.json",
    }
    indice = ruta / "model.safetensors.index.json"
    if indice.is_file():
        requeridos.update(json.loads(indice.read_text(encoding="utf-8"))["weight_map"].values())
    faltantes = sorted(nombre for nombre in requeridos if not (ruta / nombre).is_file())
    if faltantes:
        raise SystemExit("Faltan archivos necesarios en la caché de Ministral: " + ", ".join(faltantes))
    return str(ruta)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("solicitud", type=Path)
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    solicitud = json.loads(args.solicitud.read_text(encoding="utf-8"))
    adaptador = Path(solicitud["adaptador"])
    config = json.loads((adaptador / "adapter_config.json").read_text(encoding="utf-8"))
    prompt = (adaptador.parent / "prompt.txt").read_text(encoding="utf-8").strip()

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    if not torch.cuda.is_available():
        raise SystemExit("La inferencia A2 necesita el entorno de entrenamiento con CUDA.")
    if not config.get("revision") or not prompt:
        raise SystemExit("Faltan la revisión del modelo base o el prompt del entrenamiento.")
    ruta = buscar_modelo_base(config)
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(ruta, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        ruta, device_map={"": 0}, dtype=dtype, local_files_only=True,
        attn_implementation="sdpa",
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype,
        ),
    )
    if solicitud["variante"] == "ajustado":
        model = PeftModel.from_pretrained(model, str(adaptador), is_trainable=False)
    model.eval()
    resultados = {}
    with torch.inference_mode():
        for i, mensaje in enumerate(solicitud["mensajes"], 1):
            ids = tokenizer.apply_chat_template(
                [{"role": "user", "content": f"{prompt}\n\nMensaje:\n{mensaje}"}],
                tokenize=True, add_generation_prompt=True, return_dict=False,
            )
            entrada = torch.tensor([ids], device="cuda")
            salida = model.generate(
                input_ids=entrada, attention_mask=torch.ones_like(entrada),
                do_sample=False, max_new_tokens=192, pad_token_id=tokenizer.eos_token_id,
                use_cache=True,
            )
            resultados[mensaje] = tokenizer.decode(
                salida[0, entrada.shape[1]:], skip_special_tokens=True,
            ).strip()
            print(f"Ubicación A2 {i}/{len(solicitud['mensajes'])}", flush=True)
    args.salida.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
