"""Hugging Face ``tokenizers`` adapter (pinned to the 0.23 training API)."""

from __future__ import annotations

import json
from typing import Any

from app.engine.tokenizers.base import (
    ImportedTokenizer,
    InspectionResult,
    TokenizerAdapter,
    TokenizerBatchEncoder,
    TokenizerConfigError,
    TokenizerFormatError,
    TrainedTokenizer,
)

NORMALIZER_OPTIONS = (
    "none",
    "nfc",
    "nfd",
    "nfkc",
    "nfkd",
    "lowercase",
    "nfc_lowercase",
    "nfkc_lowercase",
)
PRE_TOKENIZER_OPTIONS = ("byte_level", "whitespace", "bert", "metaspace")
DECODER_OPTIONS = ("none", "byte_level", "wordpiece", "metaspace", "bpe")

ALGORITHM_PRE_TOKENIZERS = {
    "bpe": ("byte_level", "whitespace"),
    "wordpiece": ("bert", "whitespace"),
    "unigram": ("metaspace", "whitespace"),
}
ALGORITHM_DECODERS = {
    "bpe": ("byte_level", "bpe", "none"),
    "wordpiece": ("wordpiece", "none"),
    "unigram": ("metaspace", "none"),
}
ALGORITHM_DEFAULTS = {
    "bpe": {"normalizer": "none", "pre_tokenizer": "byte_level", "decoder": "byte_level"},
    "wordpiece": {"normalizer": "nfkc_lowercase", "pre_tokenizer": "bert", "decoder": "wordpiece"},
    "unigram": {"normalizer": "nfkc_lowercase", "pre_tokenizer": "metaspace", "decoder": "metaspace"},
}
ALGORITHM_DEFAULT_SPECIAL_TOKENS = {
    "bpe": ["<unk>"],
    "wordpiece": ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"],
    "unigram": ["<unk>"],
}
HF_MODEL_TYPES = {"bpe": "bpe", "wordpiece": "wordpiece", "unigram": "unigram"}


def _engine():
    try:
        import tokenizers  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise TokenizerConfigError(
            "Tokenizer runtime is not installed. Install the worker extra to train, import, or inspect tokenizers."
        ) from exc
    return tokenizers


def _safe_message(exc: BaseException, limit: int = 240) -> str:
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return message[:limit]


def _build_normalizer(normalizers, name: str):
    mapping = {
        "nfc": lambda: normalizers.NFC(),
        "nfd": lambda: normalizers.NFD(),
        "nfkc": lambda: normalizers.NFKC(),
        "nfkd": lambda: normalizers.NFKD(),
        "lowercase": lambda: normalizers.Lowercase(),
        "nfc_lowercase": lambda: normalizers.Sequence([normalizers.NFC(), normalizers.Lowercase()]),
        "nfkc_lowercase": lambda: normalizers.Sequence([normalizers.NFKC(), normalizers.Lowercase()]),
    }
    if name == "none":
        return None
    if name not in mapping:
        raise TokenizerConfigError(f"Unsupported normalizer '{name}'. Use one of: {', '.join(NORMALIZER_OPTIONS)}.")
    return mapping[name]()


def _build_pre_tokenizer(pre_tokenizers, name: str):
    if name == "byte_level":
        return pre_tokenizers.ByteLevel(add_prefix_space=False, use_regex=True)
    if name == "whitespace":
        return pre_tokenizers.Whitespace()
    if name == "bert":
        return pre_tokenizers.BertPreTokenizer()
    if name == "metaspace":
        return pre_tokenizers.Metaspace()
    raise TokenizerConfigError(
        f"Unsupported pre-tokenizer '{name}'. Use one of: {', '.join(PRE_TOKENIZER_OPTIONS)}."
    )


def _build_decoder(decoders, name: str):
    if name == "none":
        return None
    if name == "byte_level":
        return decoders.ByteLevel()
    if name == "wordpiece":
        return decoders.WordPiece()
    if name == "metaspace":
        return decoders.Metaspace()
    if name == "bpe":
        return decoders.BPEDecoder()
    raise TokenizerConfigError(
        f"Unsupported decoder '{name}'. Use one of: {', '.join(DECODER_OPTIONS)}."
    )


def _summarize_component(component: Any, depth: int = 0) -> dict[str, Any]:
    """Keep a small, safe configuration summary instead of echoing large artifacts."""

    if component is None:
        return {"type": "none"}
    if not isinstance(component, dict):
        return {"type": type(component).__name__}
    summary: dict[str, Any] = {"type": str(component.get("type") or "unknown")}
    for key, value in component.items():
        if key == "type":
            continue
        if key in {"normalizers", "pretokenizers", "decoders", "pre_tokenizers"} and isinstance(value, list):
            if depth < 2:
                summary[key] = [_summarize_component(item, depth + 1) for item in value[:12]]
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            summary[key] = value
        elif isinstance(value, dict) and depth < 2 and len(value) <= 8:
            summary[key] = _summarize_component(value, depth + 1)
        elif isinstance(value, list) and len(value) <= 12 and all(
            isinstance(item, (str, int, float, bool)) for item in value
        ):
            summary[key] = value
    return summary


class _HuggingFaceBatchEncoder(TokenizerBatchEncoder):
    def __init__(self, tokenizer: Any) -> None:
        self._tokenizer = tokenizer

    def token_to_id(self, token: str) -> int | None:
        value = self._tokenizer.token_to_id(token)
        return int(value) if value is not None else None

    def encode_batch_ids(self, texts: list[str]) -> list[list[int]]:
        if not texts:
            return []
        encodings = self._tokenizer.encode_batch(texts, add_special_tokens=False)
        return [[int(item) for item in encoding.ids] for encoding in encodings]


class HuggingFaceTokenizerAdapter(TokenizerAdapter):
    algorithm = "bpe"
    engine_name = "huggingface-tokenizers"

    def engine_version(self) -> str | None:
        try:
            return str(_engine().__version__)
        except TokenizerConfigError:
            return None

    def _require_runtime(self):
        tokenizers = _engine()
        if not hasattr(tokenizers, "trainers"):
            version = getattr(tokenizers, "__version__", "unknown")
            raise TokenizerConfigError(
                f"Installed tokenizers {version} has no Python training API. "
                "Install tokenizers>=0.20,<1.0 for training and inspection."
            )
        return tokenizers

    def train(self, config: dict[str, Any], texts: Any) -> TrainedTokenizer:
        tokenizers = self._require_runtime()
        from tokenizers import decoders, models, normalizers, pre_tokenizers, trainers

        algorithm = str(config["algorithm"])
        adapter_cls = ADAPTERS.get(algorithm)
        if adapter_cls is None:
            raise TokenizerConfigError(f"Unsupported tokenizer algorithm '{algorithm}'.")
        vocab_size = int(config["vocab_size"])
        min_frequency = config.get("min_frequency")
        special_tokens = list(config["special_tokens"])
        normalizer_name = str(config["normalizer"])
        pre_name = str(config["pre_tokenizer"])
        decoder_name = str(config["decoder"])

        if normalizer_name not in NORMALIZER_OPTIONS:
            raise TokenizerConfigError(f"Unsupported normalizer '{normalizer_name}'.")
        if pre_name not in ALGORITHM_PRE_TOKENIZERS[algorithm]:
            raise TokenizerConfigError(
                f"Pre-tokenizer '{pre_name}' is not compatible with {algorithm}. "
                f"Choose one of: {', '.join(ALGORITHM_PRE_TOKENIZERS[algorithm])}."
            )
        if decoder_name not in ALGORITHM_DECODERS[algorithm]:
            raise TokenizerConfigError(
                f"Decoder '{decoder_name}' is not compatible with {algorithm}. "
                f"Choose one of: {', '.join(ALGORITHM_DECODERS[algorithm])}."
            )
        if algorithm == "bpe":
            if (pre_name == "byte_level") != (decoder_name == "byte_level"):
                raise TokenizerConfigError(
                    "Byte-level pre-tokenization requires the byte-level decoder, and the byte-level "
                    "decoder requires byte-level pre-tokenization, so decoded text matches the input."
                )

        normalizer = _build_normalizer(normalizers, normalizer_name)
        pre_tokenizer = _build_pre_tokenizer(pre_tokenizers, pre_name)
        decoder = _build_decoder(decoders, decoder_name)

        if algorithm == "wordpiece" and "[UNK]" not in special_tokens:
            raise TokenizerConfigError("WordPiece requires the [UNK] special token.")
        if algorithm == "unigram" and "<unk>" not in special_tokens:
            raise TokenizerConfigError("Unigram requires the <unk> special token.")

        if algorithm == "bpe":
            unk_token = "<unk>" if "<unk>" in special_tokens else None
            tokenizer = tokenizers.Tokenizer(models.BPE(unk_token=unk_token))
            trainer_kwargs: dict[str, Any] = {
                "vocab_size": vocab_size,
                "min_frequency": int(min_frequency or 2),
                "special_tokens": special_tokens,
                "show_progress": False,
            }
            if pre_name == "byte_level":
                trainer_kwargs["initial_alphabet"] = pre_tokenizers.ByteLevel.alphabet()
            trainer = trainers.BpeTrainer(**trainer_kwargs)
        elif algorithm == "wordpiece":
            tokenizer = tokenizers.Tokenizer(models.WordPiece(unk_token="[UNK]"))
            trainer = trainers.WordPieceTrainer(
                vocab_size=vocab_size,
                min_frequency=int(min_frequency or 2),
                special_tokens=special_tokens,
                show_progress=False,
                continuing_subword_prefix="##",
            )
        else:
            tokenizer = tokenizers.Tokenizer(models.Unigram())
            trainer = trainers.UnigramTrainer(
                vocab_size=vocab_size,
                special_tokens=special_tokens,
                unk_token="<unk>",
                show_progress=False,
            )

        tokenizer.normalizer = normalizer
        tokenizer.pre_tokenizer = pre_tokenizer
        tokenizer.decoder = decoder
        try:
            tokenizer.train_from_iterator(texts, trainer=trainer)
            data = tokenizer.to_str().encode("utf-8")
            actual_vocab_size = int(tokenizer.get_vocab_size())
            # Validate the produced artifact before it is persisted.
            check = tokenizer.encode("Genesis tokenizer validation")
            tokenizer.decode(check.ids)
        except TokenizerConfigError:
            raise
        except Exception as exc:
            raise TokenizerConfigError(
                f"Tokenizer training failed: {_safe_message(exc)}"
            ) from exc

        return TrainedTokenizer(
            data=data,
            algorithm=algorithm,
            requested_vocab_size=vocab_size,
            actual_vocab_size=actual_vocab_size,
            special_tokens=special_tokens,
            normalization={"type": normalizer_name},
            pre_tokenization={"type": pre_name},
            decoder={"type": decoder_name},
            engine=self.engine_name,
            engine_version=str(tokenizers.__version__),
        )

    def validate_import(self, data: bytes, *, max_bytes: int) -> ImportedTokenizer:
        tokenizers = self._require_runtime()
        if not data:
            raise TokenizerFormatError("The file is empty.")
        if len(data) > max_bytes:
            raise TokenizerFormatError(
                f"The file exceeds the {max_bytes:,}-byte tokenizer limit."
            )
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise TokenizerFormatError("tokenizer.json must be UTF-8 encoded text.") from None
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise TokenizerFormatError(
                f"The file is not valid JSON (line {exc.lineno}, column {exc.colno})."
            ) from None
        if not isinstance(payload, dict):
            raise TokenizerFormatError(
                "Not a Hugging Face tokenizer.json: the top-level JSON value must be an object."
            )
        model = payload.get("model")
        if not isinstance(model, dict):
            raise TokenizerFormatError(
                "Not a Hugging Face tokenizer.json: missing the 'model' object."
            )
        raw_model_type = model.get("type")
        if not isinstance(raw_model_type, str) or not raw_model_type.strip():
            raise TokenizerFormatError(
                "Incomplete tokenizer.json: 'model.type' is missing."
            )
        model_type = raw_model_type.strip().lower()
        algorithm = HF_MODEL_TYPES.get(model_type)
        if algorithm is None:
            raise TokenizerFormatError(
                f"Unsupported tokenizer model type '{raw_model_type}'. This build supports BPE, WordPiece, and Unigram models."
            )
        vocab = model.get("vocab")
        if not isinstance(vocab, (dict, list)) or not vocab:
            raise TokenizerFormatError(
                f"Incomplete {raw_model_type} tokenizer.json: missing a non-empty 'model.vocab'."
            )
        if algorithm == "bpe" and not isinstance(model.get("merges"), list):
            raise TokenizerFormatError(
                "Incomplete BPE tokenizer.json: missing the 'model.merges' list."
            )

        try:
            tokenizer = tokenizers.Tokenizer.from_str(text)
            vocab_size = int(tokenizer.get_vocab_size())
            sample = tokenizer.encode("Genesis tokenizer validation")
            decoded = tokenizer.decode(sample.ids)
        except Exception as exc:
            raise TokenizerFormatError(
                f"The tokenizer artifact is corrupted or cannot be loaded: {_safe_message(exc)}"
            ) from None
        if vocab_size < 2:
            raise TokenizerFormatError("The tokenizer vocabulary is empty or too small.")
        if not sample.ids or not isinstance(decoded, str):
            raise TokenizerFormatError(
                "The tokenizer could not encode and decode a validation sample."
            )

        special_tokens: list[str] = []
        added = payload.get("added_tokens")
        if isinstance(added, list):
            for item in added:
                if isinstance(item, dict) and item.get("special") is True:
                    content = item.get("content")
                    if isinstance(content, str) and content not in special_tokens:
                        special_tokens.append(content)

        warnings: list[str] = []
        if not added:
            warnings.append(
                "The artifact has no 'added_tokens' list; special tokens are reported as an empty set."
            )
        if payload.get("post_processor") is not None:
            warnings.append(
                "The artifact includes a post-processor. Inspection uses it as stored; no post-processor is added or removed."
            )
        training_config = {
            "origin": "huggingface_tokenizer_json",
            "format_version": payload.get("version"),
            "model_type": raw_model_type,
        }
        if algorithm == "bpe":
            training_config["merges"] = len(model.get("merges") or [])
        return ImportedTokenizer(
            data=data,
            algorithm=algorithm,
            vocab_size=vocab_size,
            special_tokens=special_tokens,
            normalization=_summarize_component(payload.get("normalizer")),
            pre_tokenization=_summarize_component(payload.get("pre_tokenizer")),
            decoder=_summarize_component(payload.get("decoder")),
            training_config=training_config,
            engine=self.engine_name,
            engine_version=str(tokenizers.__version__),
            warnings=warnings,
        )

    def inspect(self, data: bytes, text: str) -> InspectionResult:
        tokenizers = self._require_runtime()
        try:
            tokenizer = tokenizers.Tokenizer.from_str(data.decode("utf-8"))
            encoding = tokenizer.encode(text)
            decoded = tokenizer.decode(encoding.ids, skip_special_tokens=False)
        except Exception as exc:
            raise TokenizerFormatError(
                f"The tokenizer artifact could not be executed: {_safe_message(exc)}"
            ) from exc
        ids = [int(item) for item in encoding.ids]
        pieces = [str(item) for item in encoding.tokens]
        return InspectionResult(
            token_ids=ids,
            pieces=pieces,
            token_count=len(ids),
            decoded=str(decoded),
        )

    def open_batch_encoder(self, data: bytes) -> TokenizerBatchEncoder:
        tokenizers = self._require_runtime()
        try:
            tokenizer = tokenizers.Tokenizer.from_str(data.decode("utf-8"))
        except Exception as exc:
            raise TokenizerFormatError(
                f"The tokenizer artifact could not be loaded: {_safe_message(exc)}"
            ) from exc
        return _HuggingFaceBatchEncoder(tokenizer)

    def encode_documents(self, data: bytes, texts: Any) -> tuple[int, int]:
        tokenizers = self._require_runtime()
        try:
            tokenizer = tokenizers.Tokenizer.from_str(data.decode("utf-8"))
        except Exception as exc:
            raise TokenizerFormatError(
                f"The tokenizer artifact could not be loaded: {_safe_message(exc)}"
            ) from exc
        total_tokens = 0
        failed = 0
        for text in texts:
            try:
                encoding = tokenizer.encode(text, add_special_tokens=False)
                total_tokens += len(encoding.ids)
            except Exception:
                failed += 1
        return total_tokens, failed


class BpeAdapter(HuggingFaceTokenizerAdapter):
    algorithm = "bpe"


class WordPieceAdapter(HuggingFaceTokenizerAdapter):
    algorithm = "wordpiece"


class UnigramAdapter(HuggingFaceTokenizerAdapter):
    algorithm = "unigram"


ADAPTERS = {
    "bpe": BpeAdapter,
    "wordpiece": WordPieceAdapter,
    "unigram": UnigramAdapter,
}
