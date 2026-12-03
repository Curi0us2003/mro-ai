"""
==============================================================
AI Maintenance Voice Assistant
Local Chat Completion
--------------------------------------------------------------

Purpose
-------
Runs the conversational model entirely on this machine, instead of
calling a paid hosted API. The weights are downloaded once from the
Hugging Face Hub (LOCAL_CHAT_MODEL) and cached locally by
transformers/huggingface_hub; every chat turn after that is a local
CPU forward pass, so there is no per-token cost and no network
dependency once the model is cached.

Why this exists
----------------
Hugging Face's hosted Inference Providers now require a paid balance
(pre-paid credits or a PRO subscription) for every model and every
provider - there is no free hosted chat completion left, confirmed
live against this project's own account (every call returned
402 Payment Required). Running the model locally is the only way to
keep this genuinely free.

Compatibility shim
-------------------
backend.agent._chat_completion() / _chat_completion_stream() are the
only callers, and the rest of the tool-calling loop (in agent.py and
backend.assistant) was written against an OpenAI-shaped response:
    response.choices[0].message.tool_calls[i].function.name
    response.choices[0].message.tool_calls[i].function.arguments
    chunk.choices[0].delta.content
    chunk.choices[0].delta.tool_calls[i].function.arguments (partial)
The dataclasses below reproduce just that attribute shape, so neither
agent.py's tool-calling loop nor assistant.py needed to change when
the model moved from a hosted API to a local one.

Tool calling
------------
Qwen2.5-Instruct (the default LOCAL_CHAT_MODEL) is trained to emit
    <tool_call>
    {"name": "...", "arguments": {...}}
    </tool_call>
blocks when its chat template is given `tools=`. _parse_tool_calls()
below extracts those blocks; everything outside them is the visible
reply.
==============================================================
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from dataclasses import dataclass
from typing import Iterator, Optional

from backend.config import LOCAL_CHAT_MODEL, LOCAL_CHAT_MAX_NEW_TOKENS, LOG_LEVEL

logger = logging.getLogger("mro_copilot.local_llm")
logger.setLevel(LOG_LEVEL)

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)

# Serialises every call into model.generate(). This is a single CPU box with
# one shared model instance - two concurrent generations do not run any
# faster (they fight over the same cores) and each one's activation/KV-cache
# memory is additive, which is exactly what pushed a live Cloud Foundry
# instance to ~7.2GB of its 8GB limit at idle and crashed the gunicorn
# worker under real traffic (see the dtype note in _get_model_and_tokenizer
# below). Serialising removes that multiplication at essentially no cost,
# since there was no real parallelism to lose.
_generate_lock = threading.Lock()


# ==========================================================
# Response shims
# ==========================================================

@dataclass
class _Function:
    name: Optional[str]
    arguments: str  # JSON string, matching the hosted-API shape


@dataclass
class _ToolCall:
    id: str
    function: _Function
    type: str = "function"


@dataclass
class _ToolCallDelta:
    index: int
    id: Optional[str]
    function: _Function


@dataclass
class _Message:
    content: Optional[str]
    tool_calls: Optional[list[_ToolCall]] = None


@dataclass
class _Delta:
    content: Optional[str] = None
    tool_calls: Optional[list[_ToolCallDelta]] = None


@dataclass
class _Choice:
    message: Optional[_Message] = None
    delta: Optional[_Delta] = None


@dataclass
class _ChatCompletion:
    choices: list[_Choice]


def _parse_tool_calls(text: str) -> tuple[Optional[str], Optional[list[_ToolCall]]]:
    """
    Split a model's raw reply into (visible_content, tool_calls).

    Zero tool_call blocks -> the whole text is the visible reply. One
    or more -> each is parsed as its own tool call (parallel calls are
    just multiple blocks), and whatever plain text sits outside them
    is the visible content - usually empty, matching a hosted
    provider's response having content=None alongside tool_calls.
    """
    matches = _TOOL_CALL_RE.findall(text)
    if not matches:
        return text.strip(), None

    tool_calls = []
    for raw in matches:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Could not parse a <tool_call> block: %r", raw)
            continue
        tool_calls.append(
            _ToolCall(
                id=f"call_{uuid.uuid4().hex[:24]}",
                function=_Function(
                    name=parsed.get("name"),
                    arguments=json.dumps(parsed.get("arguments", {})),
                ),
            )
        )

    visible = _TOOL_CALL_RE.sub("", text).strip()
    return (visible or None), (tool_calls or None)


# ==========================================================
# Model loading - a singleton, since the whole point is to pay the
# multi-second load cost once per process, not once per turn.
# ==========================================================

_model = None
_tokenizer = None
_load_lock = threading.Lock()


def _get_model_and_tokenizer():
    global _model, _tokenizer
    if _model is not None:
        return _model, _tokenizer

    with _load_lock:
        if _model is not None:
            return _model, _tokenizer

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        logger.info("Loading local chat model '%s' (first call only)...", LOCAL_CHAT_MODEL)
        tokenizer = AutoTokenizer.from_pretrained(LOCAL_CHAT_MODEL)
        # float32, not bf16: measured ~3.6 tok/s vs ~2.2 tok/s for bf16 on a
        # CPU without efficient native bf16 math - the smaller dtype ends up
        # slower here, not faster. sdpa attention is a further ~7% over the
        # eager default, measured the same way (fixed-length generation,
        # discarding the first warmup call's one-time JIT cost).
        #
        # bf16 and int8 dynamic quantization were both tried as a fix for a
        # real production memory problem (see the Cloud Foundry memory
        # allocation note in manifest.yml) and both rejected: bf16 measures
        # fine on a short, system-prompt-free benchmark prompt, but against
        # the agent's real prompt (full system prompt + tool schema, a few
        # hundred tokens of prefill reprocessed on every single turn) it took
        # 7-8 minutes per turn on this CPU - apparently no fast CPU GEMM path
        # for bf16 at this prompt length, vs float32's MKL-accelerated one.
        # int8 dynamic quantization was fast but produced incoherent,
        # off-topic replies once the real system prompt and tools were
        # involved (likely from quantizing the precision-sensitive LM head
        # along with everything else). float32 is the only configuration
        # that has been verified end-to-end, both for speed and for
        # correctness, against the agent's actual conversation shape - the
        # memory problem is handled by giving the container more headroom
        # instead of changing the model's precision.
        model = AutoModelForCausalLM.from_pretrained(
            LOCAL_CHAT_MODEL, dtype=torch.float32, attn_implementation="sdpa"
        )
        model.eval()
        _tokenizer, _model = tokenizer, model
        logger.info("Local chat model ready")

    return _model, _tokenizer


def warm_up() -> None:
    """Load (and cache) the chat model without generating anything."""
    _get_model_and_tokenizer()


# ==========================================================
# Public API - mirrors backend.agent._chat_completion(_stream)'s
# previous hosted-API call shape, so callers needed no changes.
# ==========================================================

def chat_completion(
    messages: list[dict],
    tools: Optional[list] = None,
    temperature: float = 0.2,
    max_new_tokens: Optional[int] = None,
) -> _ChatCompletion:
    model, tokenizer = _get_model_and_tokenizer()
    import torch

    prompt = tokenizer.apply_chat_template(
        messages, tools=tools, tokenize=False, add_generation_prompt=True
    )
    inputs = tokenizer(prompt, return_tensors="pt")

    with _generate_lock, torch.no_grad():
        output = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens or LOCAL_CHAT_MAX_NEW_TOKENS,
            do_sample=temperature > 0,
            temperature=max(temperature, 0.01),
            pad_token_id=tokenizer.eos_token_id,
        )

    raw = tokenizer.decode(output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    content, tool_calls = _parse_tool_calls(raw)
    return _ChatCompletion(choices=[_Choice(message=_Message(content=content, tool_calls=tool_calls))])


def chat_completion_stream(
    messages: list[dict],
    tools: Optional[list] = None,
    temperature: float = 0.2,
) -> Iterator[_ChatCompletion]:
    """
    Streams token-by-token while the reply is plain content. A tool
    call can only be recognised once its <tool_call> block has fully
    closed, so once one starts, further tokens are buffered silently
    and the parsed call is yielded as a single delta at the end -
    agent.py's accumulation logic handles one full delta exactly like
    a sequence of partial ones, so this needed no change there.
    """
    model, tokenizer = _get_model_and_tokenizer()
    from transformers import TextIteratorStreamer

    prompt = tokenizer.apply_chat_template(
        messages, tools=tools, tokenize=False, add_generation_prompt=True
    )
    inputs = tokenizer(prompt, return_tensors="pt")

    streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)
    generation_kwargs = dict(
        **inputs,
        max_new_tokens=LOCAL_CHAT_MAX_NEW_TOKENS,
        do_sample=temperature > 0,
        temperature=max(temperature, 0.01),
        pad_token_id=tokenizer.eos_token_id,
        streamer=streamer,
    )

    # Held for the whole generation, not just while starting it: the lock's
    # entire point is to keep a second generate() call from overlapping this
    # one in memory, and the background thread below is still running (and
    # still allocating) for as long as this generator is being iterated.
    with _generate_lock:
        thread = threading.Thread(target=model.generate, kwargs=generation_kwargs, daemon=True)
        thread.start()

        buffer = ""
        emitted_len = 0
        in_tool_call = False

        for piece in streamer:
            buffer += piece
            if in_tool_call:
                continue

            tag_pos = buffer.find("<tool_call>")
            if tag_pos == -1:
                new_text = buffer[emitted_len:]
                if new_text:
                    yield _ChatCompletion(choices=[_Choice(delta=_Delta(content=new_text))])
                    emitted_len = len(buffer)
            else:
                new_text = buffer[emitted_len:tag_pos]
                if new_text.strip():
                    yield _ChatCompletion(choices=[_Choice(delta=_Delta(content=new_text))])
                emitted_len = len(buffer)
                in_tool_call = True

        thread.join()

        _, tool_calls = _parse_tool_calls(buffer)
        if tool_calls:
            deltas = [
                _ToolCallDelta(index=i, id=tc.id, function=tc.function)
                for i, tc in enumerate(tool_calls)
            ]
            yield _ChatCompletion(choices=[_Choice(delta=_Delta(tool_calls=deltas))])


if __name__ == "__main__":
    logging.basicConfig(level=LOG_LEVEL)
    warm_up()
    resp = chat_completion([{"role": "user", "content": "Say hello in five words or fewer."}])
    print(resp.choices[0].message.content)
