from typing import Any

API = "/api/v1"


def make_model_config(**overrides: Any) -> dict:
    config: dict[str, Any] = {
        "architecture": "decoder_only_transformer",
        "hidden_size": 64,
        "num_layers": 2,
        "attention_heads": 4,
        "num_kv_heads": None,
        "feed_forward_size": 128,
        "context_length": 32,
        "vocab_size": 100,
        "positional_encoding": "rope",
        "norm": "rmsnorm",
        "activation": "swiglu",
        "tie_embeddings": True,
        "bias": False,
        "dropout": 0.0,
        "tokenizer": {"kind": "bpe", "vocab_size": 100},
    }
    for key, value in overrides.items():
        if key == "tokenizer" and isinstance(value, dict):
            config["tokenizer"] = {**config["tokenizer"], **value}
        else:
            config[key] = value
    return config


def create_project(client, headers, *, name="uNexus v0.1", identifier="unexus-v01", **overrides):
    payload = {
        "name": name,
        "identifier": identifier,
        "description": "Test project.",
        "objective": "pretraining",
        **overrides,
    }
    response = client.post(f"{API}/projects", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_model(
    client,
    headers,
    project_id: str,
    *,
    name="uNexus v0.1",
    identifier="unexus-model",
    series="U",
    description="",
):
    response = client.post(
        f"{API}/models",
        json={
            "project_id": project_id,
            "name": name,
            "identifier": identifier,
            "series": series,
            "description": description,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_model_version(client, headers, model_id: str, *, version="v0.1", config=None):
    response = client.post(
        f"{API}/models/{model_id}/versions",
        json={"version": version, "config": config or make_model_config()},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_dataset(
    client,
    headers,
    project_id: str,
    *,
    name="Corpus",
    identifier="corpus",
    description="",
):
    response = client.post(
        f"{API}/datasets",
        json={
            "project_id": project_id,
            "name": name,
            "identifier": identifier,
            "description": description,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload_version(
    client,
    headers,
    dataset_id: str,
    *,
    filename="data.txt",
    content: str | bytes = "alpha\nbeta\n",
    version="v0.1",
    text_field: str | None = None,
    notes: str | None = None,
):
    data: dict[str, str] = {"version": version}
    if text_field is not None:
        data["text_field"] = text_field
    if notes is not None:
        data["notes"] = notes
    return client.post(
        f"{API}/datasets/{dataset_id}/versions/import",
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
        headers=headers,
    )
